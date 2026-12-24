#!/usr/bin/env python3
"""Unified Anvesha index: classical and modern collections, one manifest, startup check.

One command builds both collections:

    python unified_index.py build --output-dir OUT \
        --classical-passages classical_output/classical_passages.jsonl \
        --modern-corpus ayurveda_index            # or --fetch-europe-pmc 500 / --modern-kaggle DIR

Each collection is hybrid and self-contained: SQLite FTS5 word search, FTS5 trigram
search over folded text (character n-grams for Sanskrit/IAST spelling variation), and an
optional dense FAISS index. Scores are fused per collection only and are never compared
across collections (MASTER_PLAN §2).

``open_unified_index()`` validates manifest.json against index_config.json and refuses to
load on any mismatch. The API calls it at startup.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Protocol, Sequence

import build_index
import classical_ingest
from retriever import make_fts_query, word_tokens

LOGGER = logging.getLogger("unified_index")

INDEX_FORMAT = "anvesha-unified-1"
MANIFEST_SCHEMA_VERSION = "1.0"
COLLECTION_NAMES = ("classical", "modern")
DEFAULT_CONFIG = Path(__file__).with_name("index_config.json")
KAGGLE_INDEX_SCHEMA = build_index.SCHEMA_VERSION
COLLECTION_FILES = ("chunks.jsonl", "lexical.sqlite3")
DENSE_FILES = ("dense.faiss", "dense_ids.npy")


class IndexStartupError(RuntimeError):
    """The index on disk does not match the configuration; the backend must not start."""

    def __init__(self, problems: Sequence[str]) -> None:
        self.problems = list(problems)
        super().__init__("Index does not match configuration:\n- " + "\n- ".join(self.problems))


class Embedder(Protocol):
    def describe(self) -> dict[str, Any]: ...

    def encode_passages(self, texts: Sequence[str]) -> Any: ...

    def encode_query(self, text: str) -> Any: ...


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def config_path() -> Path:
    """index_config.json, or the file named by ANVESHA_INDEX_CONFIG (for example index_config.bge-m3.json)."""
    named = os.environ.get("ANVESHA_INDEX_CONFIG", "").strip()
    if not named:
        return DEFAULT_CONFIG
    path = Path(named)
    return path if path.is_absolute() else DEFAULT_CONFIG.with_name(named)


def load_config(path: Path | None = None) -> dict[str, Any]:
    path = config_path() if path is None else path
    config = json.loads(path.read_text(encoding="utf-8"))
    for key in ("schema_version", "index_format", "required_collections", "embedding", "lexical", "modern_chunking"):
        if key not in config:
            raise ValueError(f"{path.name} is missing {key!r}")
    return config


def config_digest(config: Mapping[str, Any]) -> str:
    return hashlib.sha256(json.dumps(config, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def embedding_signature(embedding: Mapping[str, Any]) -> dict[str, Any]:
    """The fields that must agree between config and manifest for dense search to be valid."""
    return {
        key: embedding.get(key)
        for key in ("provider", "model_id", "dimension", "query_prefix", "passage_prefix", "normalize")
    }


class SentenceTransformerEmbedder:
    """CPU-capable embedder configured entirely from index_config.json."""

    def __init__(self, embedding: Mapping[str, Any]) -> None:
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:  # pragma: no cover - depends on the environment
            raise RuntimeError("Install sentence-transformers or set embedding.provider to 'none'") from exc
        self.config = dict(embedding)
        self.model = SentenceTransformer(str(embedding["model_id"]), device="cpu")
        if embedding.get("max_seq_length"):
            self.model.max_seq_length = int(embedding["max_seq_length"])   # BGE-M3 allows 8192; chunks are ~220 words
        get_dimension = getattr(self.model, "get_embedding_dimension", None) or self.model.get_sentence_embedding_dimension
        dimension = get_dimension()
        if dimension != embedding["dimension"]:
            raise RuntimeError(
                f"Model {embedding['model_id']} has dimension {dimension}, config says {embedding['dimension']}"
            )

    def describe(self) -> dict[str, Any]:
        return embedding_signature(self.config)

    def _encode(self, texts: Sequence[str]) -> Any:
        import numpy as np

        vectors = self.model.encode(
            list(texts),
            batch_size=int(self.config.get("batch_size", 64)),
            convert_to_numpy=True,
            normalize_embeddings=bool(self.config.get("normalize", True)),
            show_progress_bar=False,
        )
        return np.ascontiguousarray(vectors.astype(np.float32, copy=False))

    def encode_passages(self, texts: Sequence[str]) -> Any:
        return self._encode([f"{self.config['passage_prefix']}{text}" for text in texts])

    def encode_query(self, text: str) -> Any:
        return self._encode([f"{self.config['query_prefix']}{text}"])

    def encode_symmetric(self, texts: Sequence[str]) -> Any:
        """Same prefix on both sides, for claim-vs-sentence similarity (e5: 'query: ')."""
        return self._encode([f"{self.config['query_prefix']}{text}" for text in texts])


def make_embedder(embedding: Mapping[str, Any]) -> Embedder | None:
    provider = embedding.get("provider")
    if provider == "none":
        return None
    if provider == "sentence-transformers":
        return SentenceTransformerEmbedder(embedding)
    raise ValueError(f"Unknown embedding provider {provider!r}")


# --- Reranker ------------------------------------------------------------------------------
# A cross-encoder re-scores the top RRF candidates of one collection against the query. It does not
# change the index, so it needs no rebuild and is not part of the manifest check. Any failure (model
# missing, error, over the time budget) keeps the RRF order for that search.


class RerankUnavailable(RuntimeError):
    """The reranker could not score this search; the caller keeps the RRF order."""


class Reranker(Protocol):
    def describe(self) -> dict[str, Any]: ...

    def score(self, query: str, texts: Sequence[str]) -> list[float]: ...


class CrossEncoderReranker:
    """sentence-transformers CrossEncoder on CPU (default BAAI/bge-reranker-v2-m3, multilingual)."""

    def __init__(self, settings: Mapping[str, Any]) -> None:
        try:
            from sentence_transformers import CrossEncoder
        except ImportError as exc:  # pragma: no cover - depends on the environment
            raise RuntimeError("Install sentence-transformers or set reranker.provider to 'none'") from exc
        self.config = dict(settings)
        self.model = CrossEncoder(
            str(settings["model_id"]), device="cpu", max_length=int(settings.get("max_length", 384))
        )

    def describe(self) -> dict[str, Any]:
        return {key: self.config.get(key) for key in ("provider", "model_id", "max_length")}

    def score(self, query: str, texts: Sequence[str]) -> list[float]:
        return score_in_batches(
            lambda pairs: self.model.predict(pairs, batch_size=len(pairs), show_progress_bar=False),
            query, texts, self.config,
        )


def score_in_batches(predict: Any, query: str, texts: Sequence[str], settings: Mapping[str, Any]) -> list[float]:
    """Score (query, text) pairs batch by batch; give up once the time budget is spent."""
    batch = max(1, int(settings.get("batch_size", 8)))
    max_chars = int(settings.get("max_chars", 1500))
    budget = float(settings.get("budget_ms", 4000)) / 1000
    started = time.perf_counter()
    scores: list[float] = []
    for start in range(0, len(texts), batch):
        if scores and time.perf_counter() - started > budget:
            raise RerankUnavailable(f"over the {budget:.1f} s rerank budget after {len(scores)} of {len(texts)} pairs")
        pairs = [(query, str(text)[:max_chars]) for text in texts[start : start + batch]]
        scores.extend(float(value) for value in predict(pairs))
    return scores


def make_reranker(settings: Mapping[str, Any] | None) -> Reranker | None:
    provider = (settings or {}).get("provider") or "none"
    if provider == "none":
        return None
    if provider == "cross-encoder":
        return CrossEncoderReranker(settings or {})
    raise ValueError(f"Unknown reranker provider {provider!r}")


def safe_make_reranker(settings: Mapping[str, Any] | None) -> tuple[Reranker | None, str]:
    """(reranker, status) and never raises, so the API starts without it."""
    provider = (settings or {}).get("provider") or "none"
    if provider == "none":
        return None, "off (reranker.provider is none)"
    try:
        reranker = make_reranker(settings)
    except Exception as error:  # noqa: BLE001 - optional; searches keep the RRF order
        LOGGER.exception("reranker could not be loaded")
        return None, f"off: {type(error).__name__}: {error}"
    return reranker, f"on ({(settings or {}).get('model_id')})"


# --- text folding for character n-grams -------------------------------------------------


# Identifier of the folding below. It is written to index_config.json and into every index
# manifest (lexical.ngram_folding); validate_manifest() refuses an index whose value differs
# from the config. Change the rules => change this string (and the config) => rebuild the index.
NGRAM_FOLDING_ID = "latin-diacritics-removed-casefolded-romanised-v2"

_LATIN_RUN_RE = re.compile(r"[a-z]+")
# Combining marks that IAST puts under r/l for the vocalic vowels ṛ ṝ ḷ ḹ (dot below, or the
# ring-below variant r̥).
_VOCALIC_MARKS = {"\u0323", "\u0325"}

# Applied in this order, inside each run of Latin letters only, AFTER diacritics are gone.
# Both sides use it (index build and query), so an IAST spelling and a Hinglish/English
# spelling of the same word end up as the same trigrams.
ROMANISATION_RULES = (
    # "sh" is how Hinglish/English write ś and ṣ ("dosha", "ashwagandha"). The diacritic step
    # already turned ś and ṣ into plain "s", so "sh" must become "s" to meet them.
    ("sh", "s"),
    # "w" is the usual Hinglish spelling of the Sanskrit "v" ("ashwagandha" = "aśvagandhā").
    ("w", "v"),
    # Doubled vowels are how long ā ī ū are typed without diacritics ("vaata", "sheeta",
    # "moola"); the diacritic step turned ā ī ū into short a i u. "ee" = ī, "oo" = ū.
    ("aa", "a"),
    ("ii", "i"),
    ("ee", "i"),
    ("oo", "u"),
    ("uu", "u"),
)


def _romanise_run(match: re.Match[str]) -> str:
    value = match.group(0)
    for old, new in ROMANISATION_RULES:
        value = value.replace(old, new)
    return value


def fold_for_ngrams(text: str) -> str:
    """Fold Latin text so IAST and everyday romanisations meet (character n-gram channel).

    1. Casefold; drop diacritics on Latin letters only (IAST 'jīvitīya' → 'jivitiya').
       The vocalic ṛ ṝ ḷ ḹ become "ri"/"li" first, the way people type them ('prakṛti' →
       'prakriti'); a bare 'r' would not match the usual spelling.
    2. Apply ROMANISATION_RULES inside each run of Latin letters ('doṣa', 'dosa' and 'dosha'
       all become 'dosa'; 'aśvagandhā' and 'ashwagandha' both become 'asvagandha').

    Devanagari is left exactly as it is: its vowel signs and viramas are combining marks too,
    but removing them would destroy the word, so marks after non-Latin letters are kept, and
    the rules never touch non-Latin characters.
    """
    out: list[str] = []
    base_is_latin = False
    for character in unicodedata.normalize("NFKD", text.casefold()):
        if unicodedata.combining(character):
            if not base_is_latin:
                out.append(character)
            elif character in _VOCALIC_MARKS and out and out[-1] in ("r", "l"):
                out.append("i")
            continue
        base_is_latin = "LATIN" in unicodedata.name(character, "")
        out.append(character)
    return _LATIN_RUN_RE.sub(_romanise_run, unicodedata.normalize("NFC", "".join(out)))


def make_ngram_query(query: str) -> str | None:
    """Quoted OR query of folded words with at least three characters (trigram minimum)."""
    words = [word for word in dict.fromkeys(fold_for_ngrams(token) for token in word_tokens(query)) if len(word) >= 3]
    if not words:
        return None
    return " OR ".join('"' + word.replace('"', '""') + '"' for word in words[:32])


# --- chunk builders ---------------------------------------------------------------------

# Fields withheld from index chunks until the owner reviews their licence (same list as the
# classical public export).
WITHHELD_CLASSICAL_FIELDS = set(classical_ingest.PUBLIC_WITHHELD_FIELDS)


def classical_chunks(passages: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """One chunk per classical passage. Licence lane statuses pending/blocked are refused."""
    chunks: list[dict[str, Any]] = []
    for passage in passages:
        source = passage["source"]
        lane = source.get("licence_lane") or {}
        if lane.get("status") not in classical_ingest.INGESTABLE_STATUSES:
            raise ValueError(f"Passage {passage['passage_id']} has licence lane {lane.get('status')!r}")
        sthana = passage.get("sthana") or {}
        adhyaya = passage.get("adhyaya") or {}
        chunks.append(
            {
                "chunk_id": passage["passage_id"],
                "collection": "classical",
                "record_id": passage["passage_id"],
                "source_id": source["source_id"],
                "title": f"{passage['work']} {(passage.get('display_reference') or {}).get('label') or passage['internal_reference']}",
                "section": sthana.get("name"),
                "text": passage["text"],
                "language": passage.get("language"),
                "evidence_category": passage.get("evidence_category"),
                "licence": {
                    "status": lane.get("status"),
                    "redistribution_allowed": lane.get("redistribution_allowed"),
                    "license_id": (source.get("license") or {}).get("license_id"),
                    "attribution_statement": source.get("attribution_statement"),
                },
                "reference": {
                    "work": passage["work"],
                    "internal_reference": passage["internal_reference"],
                    "canonical_reference": passage.get("canonical_reference"),
                    "reference_kind": passage.get("reference_kind"),
                    "citable_as_verse": passage.get("citable_as_verse"),
                    "reference_uncertain": passage.get("reference_uncertain"),
                    "display_reference": passage.get("display_reference"),
                    "line_ids": passage.get("line_ids") or [],
                    "sthana": {"number": sthana.get("number"), "name": sthana.get("name")},
                    "adhyaya": {"number": adhyaya.get("number"), "name": adhyaya.get("name")},
                    "pada": passage.get("pada"),
                    "edition_status": passage.get("edition_status"),
                    "edition": source.get("edition"),
                    "text_is_edition_footnote": passage.get("text_is_edition_footnote"),
                },
                "provenance": {
                    "url": source.get("url"),
                    "sha256": source.get("sha256"),
                    "fetched_at": source.get("fetched_at"),
                },
            }
        )
    return chunks


def modern_licence(paper: build_index.Paper) -> dict[str, Any]:
    """Licence lane for a modern chunk. Abstract metadata is local-only ('review')."""
    if paper.reuse_license and paper.content_source in {"europe_pmc_oa_fulltext_xml", "arxiv_oa_html"}:
        return {"status": "cleared", "redistribution_allowed": True, "license_id": paper.reuse_license}
    return {
        "status": "review",
        "redistribution_allowed": False,
        "license_id": paper.reuse_license,
        "note": "abstract metadata; publisher copyright unknown; local index only",
    }


def paper_citation(paper: build_index.Paper) -> dict[str, Any]:
    return {
        "paper_id": paper.paper_id,
        "title": paper.title,
        "source_url": paper.source_url,
        "pmid": paper.pmid,
        "pmcid": paper.pmcid,
        "doi": paper.doi,
        "journal": paper.journal,
        "year": paper.year,
        "authors": paper.author_string,
        "publication_type": paper.publication_type,
        "is_open_access": paper.is_open_access,
        "content_source": paper.content_source,
        "license": paper.license,
        "is_pinned": paper.is_pinned,
        "source_version": paper.source_version,
        "retrieved_at": paper.retrieved_at,
    }


def modern_chunks(papers: Sequence[build_index.Paper], chunking: Mapping[str, Any]) -> list[dict[str, Any]]:
    by_id = {paper.paper_id: paper for paper in papers}
    raw = build_index.chunk_papers(
        papers,
        target_words=int(chunking["chunk_words"]),
        overlap_words=int(chunking["chunk_overlap"]),
        min_words=int(chunking["min_chunk_words"]),
    )
    chunks: list[dict[str, Any]] = []
    for chunk in raw:
        paper = by_id[chunk.paper_id]
        chunks.append(
            {
                "chunk_id": chunk.chunk_id,
                "collection": "modern",
                "record_id": paper.paper_id,
                "source_id": "arxiv_pinned" if paper.is_pinned else "europe_pmc",
                "title": paper.title,
                "section": chunk.section,
                "text": chunk.text,
                "language": None,
                "evidence_category": "modern_research",
                "licence": modern_licence(paper),
                "citation": paper_citation(paper),
                "also_in": [paper_citation(by_id[alias]) for alias in chunk.alias_paper_ids],
                "provenance": {"url": paper.source_url, "retrieved_at": paper.retrieved_at},
            }
        )
    return chunks


# --- collection writer -----------------------------------------------------------------


def write_collection(
    directory: Path,
    name: str,
    chunks: Sequence[Mapping[str, Any]],
    lexical: Mapping[str, Any],
    embedder: Embedder | None,
    vectors: Any | None = None,
) -> dict[str, Any]:
    """Write chunks, lexical indexes and optional dense vectors; return the collection manifest."""
    if not chunks:
        raise ValueError(f"Collection {name} has no chunks")
    ids = [str(chunk["chunk_id"]) for chunk in chunks]
    if len(set(ids)) != len(ids):
        raise ValueError(f"Collection {name} has duplicate chunk IDs")
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / "chunks.jsonl").open("w", encoding="utf-8") as handle:
        for chunk in chunks:
            handle.write(json.dumps(chunk, ensure_ascii=False) + "\n")

    connection = sqlite3.connect(directory / "lexical.sqlite3")
    try:
        connection.executescript(
            f"""
            CREATE TABLE chunks (row INTEGER PRIMARY KEY, chunk_id TEXT NOT NULL UNIQUE, record TEXT NOT NULL);
            CREATE VIRTUAL TABLE words USING fts5(chunk_id UNINDEXED, title, section, text,
                tokenize='{lexical["word_tokenizer"]}');
            CREATE VIRTUAL TABLE ngrams USING fts5(chunk_id UNINDEXED, folded, tokenize='{lexical["ngram_tokenizer"]}');
            """
        )
        connection.executemany(
            "INSERT INTO chunks VALUES (?, ?, ?)",
            [(row, chunk["chunk_id"], json.dumps(chunk, ensure_ascii=False)) for row, chunk in enumerate(chunks)],
        )
        connection.executemany(
            "INSERT INTO words VALUES (?, ?, ?, ?)",
            [(chunk["chunk_id"], chunk.get("title") or "", chunk.get("section") or "", chunk["text"]) for chunk in chunks],
        )
        connection.executemany(
            "INSERT INTO ngrams VALUES (?, ?)",
            [(chunk["chunk_id"], fold_for_ngrams(f"{chunk.get('title') or ''} {chunk['text']}")) for chunk in chunks],
        )
        connection.commit()
    finally:
        connection.close()

    dense = None
    if embedder is not None:
        import faiss
        import numpy as np

        if vectors is None:
            batch = 256
            parts = [embedder.encode_passages([chunk["text"] for chunk in chunks[i : i + batch]]) for i in range(0, len(chunks), batch)]
            vectors = np.vstack(parts)
        vectors = np.ascontiguousarray(np.asarray(vectors, dtype=np.float32))
        described = embedder.describe()
        if vectors.shape != (len(chunks), described["dimension"]):
            raise ValueError(f"{name}: vectors {vectors.shape} do not fit {len(chunks)} chunks × {described['dimension']}")
        index = faiss.IndexFlatIP(int(described["dimension"]))
        index.add(vectors)
        faiss.write_index(index, str(directory / "dense.faiss"))
        np.save(directory / "dense_ids.npy", np.asarray(ids, dtype=str))
        dense = {"index": "IndexFlatIP", "rows": int(index.ntotal), "dimension": int(index.d)}

    files = list(COLLECTION_FILES) + (list(DENSE_FILES) if dense else [])
    lanes: dict[str, int] = {}
    sources: dict[str, int] = {}
    for chunk in chunks:
        lanes[str(chunk["licence"]["status"])] = lanes.get(str(chunk["licence"]["status"]), 0) + 1
        sources[str(chunk["source_id"])] = sources.get(str(chunk["source_id"]), 0) + 1
    return {
        "name": name,
        "chunk_count": len(chunks),
        "record_count": len({chunk["record_id"] for chunk in chunks}),
        "sources": dict(sorted(sources.items())),
        "licence_lanes": dict(sorted(lanes.items())),
        "redistributable": all(chunk["licence"].get("redistribution_allowed") is True for chunk in chunks),
        "dense": dense,
        "files": {file: sha256_file(directory / file) for file in files},
    }


# --- inputs -----------------------------------------------------------------------------


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def load_build_index_papers(directory: Path) -> list[build_index.Paper]:
    """corpus.jsonl plus pinned_papers.jsonl, merged exactly as build_index.main() does."""
    papers = {paper.paper_id: paper for paper in build_index.load_corpus(directory / "corpus.jsonl")}
    pinned_path = directory / "pinned_papers.jsonl"
    if pinned_path.is_file():
        papers.update({paper.paper_id: paper for paper in build_index.load_corpus(pinned_path)})
    return sorted(papers.values(), key=lambda paper: paper.paper_id)


def kaggle_modern_vectors(
    kaggle_dir: Path, config: Mapping[str, Any]
) -> tuple[list[build_index.Paper], dict[str, Any], Any]:
    """Reuse a Kaggle-built modern index (build_index.py output) without re-embedding.

    The Kaggle manifest must use the configured embedding model and dimension, and its
    chunk IDs must be exactly the chunks this builder derives from its corpus.
    """
    import faiss
    import numpy as np

    manifest = json.loads((kaggle_dir / "manifest.json").read_text(encoding="utf-8"))
    problems = []
    if manifest.get("schema_version") != KAGGLE_INDEX_SCHEMA:
        problems.append(f"Kaggle index schema {manifest.get('schema_version')!r}, expected {KAGGLE_INDEX_SCHEMA}")
    if manifest.get("embedding_model") != config["embedding"]["model_id"]:
        problems.append(f"Kaggle model {manifest.get('embedding_model')!r} ≠ config {config['embedding']['model_id']!r}")
    if manifest.get("embedding_dimension") != config["embedding"]["dimension"]:
        problems.append(f"Kaggle dimension {manifest.get('embedding_dimension')} ≠ config {config['embedding']['dimension']}")
    chunking = {
        "chunk_words": manifest.get("chunk_words"),
        "chunk_overlap": manifest.get("chunk_overlap"),
        "min_chunk_words": manifest.get("min_chunk_words"),
    }
    if chunking != {key: config["modern_chunking"][key] for key in chunking}:
        problems.append(f"Kaggle chunking {chunking} ≠ config {config['modern_chunking']}")
    if problems:
        raise IndexStartupError(problems)
    papers = load_build_index_papers(kaggle_dir)
    pinned = [paper for paper in papers if paper.is_pinned]
    chunks = modern_chunks(papers, config["modern_chunking"])
    kaggle_ids = [str(item) for item in np.load(kaggle_dir / "chunk_ids.npy", allow_pickle=False)]
    index = faiss.read_index(str(kaggle_dir / "index.faiss"))
    if index.ntotal != len(kaggle_ids) or set(kaggle_ids) != {chunk["chunk_id"] for chunk in chunks}:
        raise IndexStartupError(
            [f"Kaggle chunk IDs ({len(kaggle_ids)}) do not match chunks rebuilt from its corpus ({len(chunks)})"]
        )
    stored = index.reconstruct_n(0, index.ntotal)
    row_of = {chunk_id: row for row, chunk_id in enumerate(kaggle_ids)}
    vectors = np.vstack([stored[row_of[chunk["chunk_id"]]] for chunk in chunks])
    info = {
        "kind": "kaggle_build_index",
        "directory": str(kaggle_dir),
        "manifest_sha256": sha256_file(kaggle_dir / "manifest.json"),
        "built_at": manifest.get("built_at"),
        "query": manifest.get("query"),
        "pinned_sources": len(pinned),
    }
    return papers, info, vectors


def vectors_with_reuse(
    previous_index: Path, name: str, chunks: Sequence[Mapping[str, Any]], config: Mapping[str, Any], embedder: Embedder
) -> tuple[Any, dict[str, Any]]:
    """Dense vectors for ``chunks``, copied from an earlier index where possible.

    A stored vector is reused only when the earlier index used the same embedding settings
    and holds a chunk with the same ID and the same text. Every other chunk is embedded.
    """
    import faiss
    import numpy as np

    manifest = json.loads((previous_index / "manifest.json").read_text(encoding="utf-8"))
    if embedding_signature(manifest.get("embedding") or {}) != embedding_signature(config["embedding"]):
        raise IndexStartupError([f"{previous_index}: embedding settings differ from config; cannot reuse vectors"])
    directory = previous_index / "collections" / name
    stored_text = {record["chunk_id"]: record["text"] for record in read_jsonl(directory / "chunks.jsonl")}
    stored_ids = [str(item) for item in np.load(directory / "dense_ids.npy", allow_pickle=False)]
    stored = faiss.read_index(str(directory / "dense.faiss")).reconstruct_n(0, len(stored_ids))
    row_of = {chunk_id: row for row, chunk_id in enumerate(stored_ids)}
    vectors = np.zeros((len(chunks), int(config["embedding"]["dimension"])), dtype=np.float32)
    missing = []
    for position, chunk in enumerate(chunks):
        row = row_of.get(chunk["chunk_id"])
        if row is not None and stored_text.get(chunk["chunk_id"]) == chunk["text"]:
            vectors[position] = stored[row]
        else:
            missing.append(position)
    for start in range(0, len(missing), 256):
        batch = missing[start : start + 256]
        vectors[batch] = embedder.encode_passages([chunks[position]["text"] for position in batch])
    info = {"reused_from": str(previous_index), "reused_from_manifest_sha256": sha256_file(previous_index / "manifest.json"),
            "reused": len(chunks) - len(missing), "embedded": len(missing)}
    return vectors, info


def git_commit() -> str | None:
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=Path(__file__).parent, capture_output=True, text=True, check=True
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


# --- build ------------------------------------------------------------------------------


def build_unified_index(
    output_dir: Path,
    config: Mapping[str, Any],
    classical_passages: Sequence[Mapping[str, Any]],
    modern_papers: Sequence[build_index.Paper] | None = None,
    modern_vectors: Any | None = None,
    inputs: Mapping[str, Any] | None = None,
    embedder: Embedder | None = None,
    replace: bool = False,
    classical_vectors: Any | None = None,
) -> dict[str, Any]:
    """Build into a temporary directory, then move it into place."""
    if output_dir.exists() and not replace:
        raise FileExistsError(f"{output_dir} exists; pass --replace to rebuild it")
    if embedder is None and config["embedding"]["provider"] != "none":
        embedder = make_embedder(config["embedding"])
    if embedder is not None and embedding_signature(embedder.describe()) != embedding_signature(config["embedding"]):
        raise IndexStartupError(["Embedder does not match config embedding settings"])

    staging = output_dir.with_name(output_dir.name + ".building")
    if staging.exists():
        shutil.rmtree(staging)
    collections: dict[str, Any] = {}
    collections["classical"] = write_collection(
        staging / "collections" / "classical", "classical", classical_chunks(classical_passages), config["lexical"], embedder,
        classical_vectors,
    )
    if modern_papers is not None:
        collections["modern"] = write_collection(
            staging / "collections" / "modern",
            "modern",
            modern_chunks(modern_papers, config["modern_chunking"]),
            config["lexical"],
            embedder,
            modern_vectors,
        )
    manifest = {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "index_format": INDEX_FORMAT,
        "built_at": utc_now(),
        "builder": {"git_commit": git_commit(), "python": sys.version.split()[0]},
        "config_sha256": config_digest(config),
        "embedding": embedding_signature(embedder.describe()) if embedder else embedding_signature({"provider": "none"}),
        "lexical": dict(config["lexical"]),
        "reranker": dict(config.get("reranker") or {}),
        "collections": collections,
        "inputs": dict(inputs or {}),
        "public_export_allowed": all(item["redistributable"] for item in collections.values()),
        "score_policy": "Scores are reciprocal-rank fusion within one collection and are not comparable across collections.",
    }
    (staging / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    if output_dir.exists():
        shutil.rmtree(output_dir)
    staging.rename(output_dir)
    return manifest


# --- startup validation and loading -----------------------------------------------------


def validate_manifest(index_dir: Path, config: Mapping[str, Any], verify_checksums: bool = True) -> list[str]:
    """Every reason the index must not be served with this config (empty list = OK)."""
    path = index_dir / "manifest.json"
    if not path.is_file():
        return [f"{path} not found"]
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [f"manifest.json is not valid JSON: {exc}"]
    problems: list[str] = []
    if manifest.get("index_format") != config["index_format"]:
        problems.append(f"index_format {manifest.get('index_format')!r} ≠ config {config['index_format']!r}")
    if str(manifest.get("schema_version", "")).split(".")[0] != MANIFEST_SCHEMA_VERSION.split(".")[0]:
        problems.append(f"manifest schema {manifest.get('schema_version')!r} not supported (expects {MANIFEST_SCHEMA_VERSION})")
    expected_embedding = embedding_signature(config["embedding"])
    actual_embedding = embedding_signature(manifest.get("embedding") or {})
    if config["embedding"]["provider"] == "none":
        expected_embedding = embedding_signature({"provider": "none"})
    for key, value in expected_embedding.items():
        if actual_embedding.get(key) != value:
            problems.append(f"embedding.{key}: index has {actual_embedding.get(key)!r}, config expects {value!r}")
    for key in ("word_tokenizer", "ngram_tokenizer", "ngram_folding"):
        if (manifest.get("lexical") or {}).get(key) != config["lexical"].get(key):
            problems.append(f"lexical.{key}: index has {(manifest.get('lexical') or {}).get(key)!r}, config expects {config['lexical'].get(key)!r}")
    collections = manifest.get("collections") or {}
    for name in config["required_collections"]:
        if name not in collections:
            problems.append(f"required collection {name!r} is missing")
    dense_expected = config["embedding"]["provider"] != "none"
    for name, info in collections.items():
        directory = index_dir / "collections" / name
        if not info.get("chunk_count"):
            problems.append(f"collection {name!r} is empty")
        if bool(info.get("dense")) != dense_expected:
            problems.append(f"collection {name!r} dense index present={bool(info.get('dense'))}, config expects {dense_expected}")
        for file, digest in (info.get("files") or {}).items():
            target = directory / file
            if not target.is_file():
                problems.append(f"{name}/{file} is missing")
            elif verify_checksums and sha256_file(target) != digest:
                problems.append(f"{name}/{file} checksum differs from manifest")
        if (directory / "lexical.sqlite3").is_file():
            connection = sqlite3.connect(directory / "lexical.sqlite3")
            try:
                rows = connection.execute("SELECT count(*) FROM chunks").fetchone()[0]
            except sqlite3.Error as exc:
                rows = None
                problems.append(f"{name}/lexical.sqlite3 unreadable: {exc}")
            finally:
                connection.close()
            if rows is not None and rows != info.get("chunk_count"):
                problems.append(f"{name}: {rows} lexical rows, manifest says {info.get('chunk_count')}")
        if info.get("dense") and (directory / "dense.faiss").is_file():
            import faiss
            import numpy as np

            index = faiss.read_index(str(directory / "dense.faiss"))
            ids = np.load(directory / "dense_ids.npy", allow_pickle=False)
            if index.d != config["embedding"]["dimension"]:
                problems.append(f"{name}: FAISS dimension {index.d} ≠ config {config['embedding']['dimension']}")
            if not (index.ntotal == len(ids) == info.get("chunk_count")):
                problems.append(f"{name}: FAISS rows {index.ntotal}, ids {len(ids)}, chunks {info.get('chunk_count')} disagree")
    return problems


@dataclass
class SearchHit:
    rank: int
    score: float
    score_scope: str
    chunk: dict[str, Any]
    matched_by: list[str]
    rrf_rank: int | None = None   # the position before reranking (None when not reranked)


class Collection:
    def __init__(self, directory: Path, info: Mapping[str, Any], embedder: Embedder | None) -> None:
        self.name = str(info["name"])
        self.connection = sqlite3.connect(directory / "lexical.sqlite3", check_same_thread=False)
        self.embedder = embedder
        self.last_rerank_error: str | None = None
        self.dense = None
        if info.get("dense"):
            import faiss
            import numpy as np

            self.dense = faiss.read_index(str(directory / "dense.faiss"))
            self.dense_ids = [str(item) for item in np.load(directory / "dense_ids.npy", allow_pickle=False)]

    def close(self) -> None:
        self.connection.close()

    def _fts(self, table: str, match: str | None, limit: int) -> list[str]:
        if not match:
            return []
        rows = self.connection.execute(
            f"SELECT chunk_id FROM {table} WHERE {table} MATCH ? ORDER BY bm25({table}) LIMIT ?", (match, limit)
        ).fetchall()
        return [str(row[0]) for row in rows]

    def search(
        self, query: str, top_k: int, candidates: int, rrf_k: int,
        reranker: Reranker | None = None, rerank_candidates: int = 0,
    ) -> list[SearchHit]:
        rankings = {
            "words": self._fts("words", make_fts_query(query), candidates),
            "ngrams": self._fts("ngrams", make_ngram_query(query), candidates),
        }
        if self.dense is not None and self.embedder is not None:
            vector = self.embedder.encode_query(query)
            _scores, rows = self.dense.search(vector, min(candidates, self.dense.ntotal))
            rankings["dense"] = [self.dense_ids[row] for row in rows[0] if row >= 0]
        fused: dict[str, float] = {}
        matched: dict[str, list[str]] = {}
        for method, ranking in rankings.items():
            for rank, chunk_id in enumerate(ranking, start=1):
                fused[chunk_id] = fused.get(chunk_id, 0.0) + 1.0 / (rrf_k + rank)
                matched.setdefault(chunk_id, []).append(method)
        pool_size = max(top_k, rerank_candidates) if reranker is not None else top_k
        ordered = sorted(fused, key=lambda chunk_id: (-fused[chunk_id], chunk_id))[:pool_size]
        records = {}
        if ordered:
            placeholders = ",".join("?" for _ in ordered)
            for chunk_id, record in self.connection.execute(
                f"SELECT chunk_id, record FROM chunks WHERE chunk_id IN ({placeholders})", ordered
            ):
                records[str(chunk_id)] = json.loads(record)
        if reranker is not None and len(ordered) > 1:
            try:
                scores = reranker.score(query, [str(records[chunk_id].get("text") or "") for chunk_id in ordered])
                if len(scores) != len(ordered):
                    raise RerankUnavailable(f"reranker returned {len(scores)} scores for {len(ordered)} candidates")
            except Exception as error:  # noqa: BLE001 - any failure keeps the RRF order
                self.last_rerank_error = f"{type(error).__name__}: {error}"
                LOGGER.warning("%s: rerank skipped, keeping RRF order (%s)", self.name, self.last_rerank_error)
            else:
                self.last_rerank_error = None
                rrf_rank = {chunk_id: position for position, chunk_id in enumerate(ordered, start=1)}
                by_score = dict(zip(ordered, scores, strict=True))
                reranked = sorted(ordered, key=lambda chunk_id: (-by_score[chunk_id], rrf_rank[chunk_id]))[:top_k]
                return [
                    SearchHit(rank, by_score[chunk_id], f"{self.name}-rerank", records[chunk_id], matched[chunk_id],
                              rrf_rank[chunk_id])
                    for rank, chunk_id in enumerate(reranked, start=1)
                ]
        return [
            SearchHit(rank, fused[chunk_id], f"{self.name}-rrf", records[chunk_id], matched[chunk_id])
            for rank, chunk_id in enumerate(ordered[:top_k], start=1)
        ]


class UnifiedIndex:
    """A validated, loaded index. Search one collection at a time; never merge scores."""

    def __init__(
        self, index_dir: Path, config: Mapping[str, Any], manifest: Mapping[str, Any], embedder: Embedder | None,
        reranker: Reranker | None = None, reranker_status: str = "off (not loaded)",
    ):
        self.index_dir = index_dir
        self.config = config
        self.manifest = manifest
        self.reranker = reranker
        self.reranker_status = reranker_status
        self.collections = {
            name: Collection(index_dir / "collections" / name, info, embedder)
            for name, info in manifest["collections"].items()
        }

    @property
    def embedder(self) -> Embedder | None:
        return next((c.embedder for c in self.collections.values() if c.embedder is not None), None)

    def search(self, collection: str, query: str, top_k: int = 10) -> list[SearchHit]:
        if collection not in self.collections:
            raise KeyError(f"Unknown collection {collection!r}")
        if not query.strip():
            raise ValueError("query must not be empty")
        retrieval = self.config.get("retrieval") or {}
        rerank_candidates = int((self.config.get("reranker") or {}).get("candidates", 20))
        return self.collections[collection].search(
            query, top_k, max(int(retrieval.get("candidates", 50)), top_k), int(retrieval.get("rrf_k", 60)),
            reranker=self.reranker, rerank_candidates=rerank_candidates,
        )

    def close(self) -> None:
        for item in self.collections.values():
            item.close()


def open_unified_index(
    index_dir: Path,
    config: Mapping[str, Any] | None = None,
    embedder: Embedder | None = None,
    verify_checksums: bool = True,
    reranker: Reranker | None = None,
    load_reranker: bool = False,
) -> UnifiedIndex:
    """Validate, then load. Raises IndexStartupError instead of serving a mismatched index.

    The reranker is loaded only with ``load_reranker=True`` (the API and the CLI), so tests and
    scripts never download a model; a reranker that cannot load leaves search on RRF order.
    """
    config = load_config() if config is None else config
    problems = validate_manifest(index_dir, config, verify_checksums=verify_checksums)
    if problems:
        raise IndexStartupError(problems)
    manifest = json.loads((index_dir / "manifest.json").read_text(encoding="utf-8"))
    if embedder is None and config["embedding"]["provider"] != "none":
        embedder = make_embedder(config["embedding"])
    if embedder is not None and embedding_signature(embedder.describe()) != embedding_signature(config["embedding"]):
        raise IndexStartupError(["Loaded embedder does not match config embedding settings"])
    if reranker is not None:
        status = f"on ({reranker.describe().get('model_id')})"
    elif load_reranker:
        reranker, status = safe_make_reranker(config.get("reranker"))
    else:
        status = "off (not loaded)"
    LOGGER.info("reranker %s", status)
    return UnifiedIndex(index_dir, config, manifest, embedder, reranker, status)


# --- CLI --------------------------------------------------------------------------------


def run_build(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    inputs: dict[str, Any] = {}

    if args.run_classical_ingest:
        classical_dir = args.work_dir / "classical"
        status = classical_ingest.main(["--output-dir", str(classical_dir), "--log-level", "WARNING"])
        if status != 0:
            LOGGER.error("Classical ingestion returned %s", status)
            return status
        args.classical_passages = classical_dir / "classical_passages.jsonl"
    if not args.classical_passages:
        LOGGER.error("Give --classical-passages or --run-classical-ingest")
        return 2
    passages = read_jsonl(args.classical_passages)
    classical_manifest = args.classical_passages.with_name("classical_manifest.json")
    inputs["classical"] = {
        "passages_sha256": sha256_file(args.classical_passages),
        "manifest_sha256": sha256_file(classical_manifest) if classical_manifest.is_file() else None,
    }

    papers = None
    vectors = None
    if args.modern_kaggle:
        papers, inputs["modern"], vectors = kaggle_modern_vectors(args.modern_kaggle, config)
    elif args.fetch_europe_pmc:
        modern_dir = args.work_dir / "europe_pmc"
        modern_dir.mkdir(parents=True, exist_ok=True)
        session = build_index.build_session(build_index.DEFAULT_USER_AGENT, args.http_retries, 1.0)
        try:
            fetched = build_index.fetch_corpus(
                modern_dir, args.europe_pmc_query, args.fetch_europe_pmc, 100, session, args.http_timeout, fresh=False
            )
            pinned = [] if args.no_pinned_sources else build_index.load_pinned_papers(
                Path(__file__).with_name("pinned_sources.json"), session, args.http_timeout
            )
        finally:
            session.close()
        merged = {paper.paper_id: paper for paper in fetched}
        merged.update({paper.paper_id: paper for paper in pinned})
        papers = sorted(merged.values(), key=lambda paper: paper.paper_id)
        inputs["modern"] = {
            "kind": "europe_pmc_fetch",
            "query": args.europe_pmc_query,
            "requested": args.fetch_europe_pmc,
            "fetched": len(fetched),
            "pinned_sources": len(pinned),
            "corpus_sha256": sha256_file(modern_dir / "corpus.jsonl"),
        }
    elif args.modern_corpus:
        papers = load_build_index_papers(args.modern_corpus)
        inputs["modern"] = {
            "kind": "build_index_corpus",
            "corpus_sha256": sha256_file(args.modern_corpus / "corpus.jsonl"),
            "pinned_papers": sum(paper.is_pinned for paper in papers),
        }

    manifest = build_unified_index(
        args.output_dir, config, passages, papers, vectors, inputs, replace=args.replace
    )
    for name, info in manifest["collections"].items():
        LOGGER.info("%s: %d chunks, dense=%s, lanes=%s", name, info["chunk_count"], bool(info["dense"]), info["licence_lanes"])
    problems = validate_manifest(args.output_dir, config)
    if problems:
        LOGGER.error("Built index failed validation: %s", problems)
        return 1
    return 0


def run_check(args: argparse.Namespace) -> int:
    problems = validate_manifest(args.index_dir, load_config(args.config))
    if problems:
        for problem in problems:
            print(f"MISMATCH: {problem}")
        return 1
    print("OK: index matches config")
    return 0


def run_search(args: argparse.Namespace) -> int:
    index = open_unified_index(args.index_dir, load_config(args.config), load_reranker=not args.no_rerank)
    try:
        output = {
            name: [
                {"rank": hit.rank, "score": round(hit.score, 6), "score_scope": hit.score_scope, "matched_by": hit.matched_by,
                 "rrf_rank": hit.rrf_rank,
                 "chunk_id": hit.chunk["chunk_id"], "title": hit.chunk["title"], "text": hit.chunk["text"][:240]}
                for hit in index.search(name, args.query, args.top_k)
            ]
            for name in index.collections
        }
    finally:
        index.close()
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", type=Path, default=None, help="Default: index_config.json or ANVESHA_INDEX_CONFIG")
    parser.add_argument("--log-level", choices=("DEBUG", "INFO", "WARNING", "ERROR"), default="INFO")
    sub = parser.add_subparsers(dest="command", required=True)

    build = sub.add_parser("build", help="Build classical + modern collections and manifest.json")
    build.add_argument("--output-dir", type=Path, required=True)
    build.add_argument("--work-dir", type=Path, default=Path("unified_inputs"), help="Where fetched inputs are cached")
    build.add_argument("--replace", action="store_true", help="Rebuild an existing output directory")
    build.add_argument("--classical-passages", type=Path, help="classical_passages.jsonl from classical_ingest.py")
    build.add_argument("--run-classical-ingest", action="store_true", help="Run classical_ingest.py into --work-dir first")
    modern = build.add_mutually_exclusive_group()
    modern.add_argument("--modern-corpus", type=Path, help="A build_index.py output directory (uses corpus.jsonl)")
    modern.add_argument("--modern-kaggle", type=Path, help="A Kaggle build_index.py output; reuses its vectors")
    modern.add_argument("--fetch-europe-pmc", type=int, metavar="N", help="Fetch an N-paper Europe PMC pilot")
    build.add_argument("--europe-pmc-query", default=build_index.DEFAULT_QUERY)
    build.add_argument("--no-pinned-sources", action="store_true")
    build.add_argument("--http-timeout", type=float, default=45.0, help="Per-request timeout for Europe PMC/arXiv")
    build.add_argument("--http-retries", type=int, default=5, help="Retries per request (full text falls back to abstract)")
    build.set_defaults(handler=run_build)

    check = sub.add_parser("check", help="Validate an index against the config (exit 1 on mismatch)")
    check.add_argument("--index-dir", type=Path, required=True)
    check.set_defaults(handler=run_check)

    search = sub.add_parser("search", help="Search every collection separately")
    search.add_argument("--index-dir", type=Path, required=True)
    search.add_argument("--top-k", type=int, default=5)
    search.add_argument("--no-rerank", action="store_true", help="Keep the RRF order (do not load the reranker)")
    search.add_argument("query")
    search.set_defaults(handler=run_search)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=getattr(logging, args.log_level), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        return int(args.handler(args))
    except IndexStartupError as error:
        LOGGER.error("%s", error)
        return 1


if __name__ == "__main__":
    sys.exit(main())
