#!/usr/bin/env python3
"""Hybrid dense + SQLite FTS5 retrieval for an Ayurveda literature index."""

from __future__ import annotations

import argparse
import json
import logging
import re
import sqlite3
import sys
import unicodedata
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Sequence


LOGGER = logging.getLogger("retriever")

SUPPORTED_INDEX_SCHEMA = "1.1"
PAPER_COLUMNS = (
    "title", "source_url", "pmid", "pmcid", "doi", "journal", "year", "author_string",
    "is_open_access", "citation_count", "publication_type", "license", "content_source",
    "is_pinned", "reuse_license", "source_version", "retrieved_at",
)

MODEL_IDENTITY_MARKERS = (
    "ayurparam", "आयुरपरम", "who are you", "what are you", "about yourself",
    "तुम कौन", "आप कौन", "अपने बारे", "model ke bare", "model ke baare", "मॉडल के बारे",
)


def is_model_identity_query(query: str) -> bool:
    folded = unicodedata.normalize("NFKC", query.casefold())
    return any(marker in folded for marker in MODEL_IDENTITY_MARKERS)


def word_tokens(value: str) -> list[str]:
    """Extract Unicode letter/mark/number tokens, preserving Indic combining marks."""
    tokens: list[str] = []
    current: list[str] = []
    for character in unicodedata.normalize("NFKC", value.casefold()):
        if unicodedata.category(character)[0] in {"L", "M", "N"}:
            current.append(character)
        elif current:
            tokens.append("".join(current))
            current = []
    if current:
        tokens.append("".join(current))
    return tokens


@dataclass(frozen=True)
class SearchHit:
    rank: int
    score: float
    chunk_id: str
    paper_id: str
    section: str
    snippet: str
    title: str
    source_url: str
    pmid: str | None
    pmcid: str | None
    doi: str | None
    journal: str | None
    year: int | None
    author_string: str | None
    is_open_access: bool
    citation_count: int | None
    publication_type: str | None
    license: str | None
    content_source: str
    is_pinned: bool
    reuse_license: str | None = None
    source_version: str | None = None
    retrieved_at: str | None = None
    # Other papers whose text produced this identical chunk; each stays citable.
    also_in: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def make_fts_query(query: str) -> str | None:
    """Convert user text to a safe FTS5 OR query using only extracted word tokens."""
    tokens = word_tokens(query)
    # Quoted terms prevent FTS operators in user input from being interpreted.
    unique_tokens = list(dict.fromkeys(token for token in tokens if token))[:32]
    if not unique_tokens:
        return None
    escaped = [f'"{token.replace(chr(34), chr(34) * 2)}"' for token in unique_tokens]
    return " OR ".join(escaped)


def make_snippet(text: str, query: str, max_chars: int = 700) -> str:
    compact = re.sub(r"\s+", " ", text).strip()
    if len(compact) <= max_chars:
        return compact
    terms = [token for token in word_tokens(query) if len(token) > 2]
    folded = compact.casefold()
    positions = [folded.find(term) for term in terms]
    positions = [position for position in positions if position >= 0]
    center = min(positions) if positions else 0
    start = max(0, center - max_chars // 3)
    end = min(len(compact), start + max_chars)
    if end - start < max_chars:
        start = max(0, end - max_chars)
    prefix = "…" if start else ""
    suffix = "…" if end < len(compact) else ""
    return f"{prefix}{compact[start:end].strip()}{suffix}"


class HybridRetriever:
    """Load index artifacts and combine dense and lexical ranks with RRF."""

    def __init__(self, index_dir: str | Path, model_name: str | None = None) -> None:
        self.index_dir = Path(index_dir)
        required = ("manifest.json", "index.faiss", "chunk_ids.npy", "metadata.sqlite3")
        missing = [name for name in required if not (self.index_dir / name).exists()]
        if missing:
            raise FileNotFoundError(f"Missing index artifacts: {', '.join(missing)}")

        try:
            import faiss
            import numpy as np
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise RuntimeError("Install requirements.txt before using the retriever") from exc

        self.manifest = json.loads((self.index_dir / "manifest.json").read_text(encoding="utf-8"))
        schema = self.manifest.get("schema_version")
        if schema != SUPPORTED_INDEX_SCHEMA:
            raise ValueError(
                f"Index schema {schema!r} is not supported; rebuild it with build_index.py "
                f"(expects {SUPPORTED_INDEX_SCHEMA})"
            )
        self.model_name = model_name or self.manifest.get("embedding_model")
        if not self.model_name:
            raise ValueError("No embedding model supplied and manifest has no embedding_model")
        self.faiss = faiss
        self.np = np
        self.model = SentenceTransformer(self.model_name)
        self.index = faiss.read_index(str(self.index_dir / "index.faiss"))
        self.chunk_ids = np.load(self.index_dir / "chunk_ids.npy", allow_pickle=False)
        self.connection = sqlite3.connect(self.index_dir / "metadata.sqlite3")
        self.connection.row_factory = sqlite3.Row

        if self.index.ntotal != len(self.chunk_ids):
            self.close()
            raise ValueError(
                f"FAISS rows ({self.index.ntotal}) do not match chunk_ids.npy ({len(self.chunk_ids)})"
            )
        manifest_dimension = self.manifest.get("embedding_dimension")
        if manifest_dimension and int(manifest_dimension) != int(self.index.d):
            self.close()
            raise ValueError("Manifest embedding dimension does not match FAISS index")

    def close(self) -> None:
        if getattr(self, "connection", None) is not None:
            self.connection.close()
            self.connection = None  # type: ignore[assignment]

    def __enter__(self) -> "HybridRetriever":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _dense_ranking(self, query: str, candidates: int) -> list[str]:
        if self.index.ntotal == 0:
            return []
        vector = self.model.encode(
            [f"query: {query}"],
            convert_to_numpy=True,
            normalize_embeddings=True,
            show_progress_bar=False,
        ).astype(self.np.float32, copy=False)
        if vector.ndim != 2 or vector.shape[1] != self.index.d:
            raise ValueError(
                f"Query embedding dimension {vector.shape} does not match index dimension {self.index.d}"
            )
        count = min(candidates, int(self.index.ntotal))
        _scores, rows = self.index.search(self.np.ascontiguousarray(vector), count)
        return [str(self.chunk_ids[row]) for row in rows[0] if row >= 0]

    def _lexical_ranking(self, query: str, candidates: int) -> list[str]:
        fts_query = make_fts_query(query)
        if not fts_query:
            return []
        rows = self.connection.execute(
            """
            SELECT chunk_id
            FROM chunk_fts
            WHERE chunk_fts MATCH ?
            ORDER BY bm25(chunk_fts)
            LIMIT ?
            """,
            (fts_query, candidates),
        ).fetchall()
        return [str(row["chunk_id"]) for row in rows]

    def _pinned_ranking(self, candidates: int) -> list[str]:
        rows = self.connection.execute(
            """
            SELECT c.chunk_id
            FROM chunks AS c
            JOIN papers AS p ON p.paper_id = c.paper_id
            WHERE p.is_pinned = 1
            ORDER BY
                CASE
                    WHEN lower(c.section) = 'abstract' THEN 0
                    WHEN lower(c.section) LIKE '%model%' OR lower(c.section) LIKE '%architecture%' THEN 1
                    WHEN lower(c.section) LIKE '%dataset%' OR lower(c.section) LIKE '%data%' THEN 2
                    WHEN lower(c.section) LIKE '%experiment%' OR lower(c.section) LIKE '%evaluation%' OR lower(c.section) LIKE '%result%' THEN 3
                    ELSE 4
                END,
                c.chunk_id
            LIMIT ?
            """,
            (candidates,),
        ).fetchall()
        return [str(row["chunk_id"]) for row in rows]

    def _load_rows(self, chunk_ids: Sequence[str]) -> dict[str, sqlite3.Row]:
        if not chunk_ids:
            return {}
        placeholders = ",".join("?" for _ in chunk_ids)
        rows = self.connection.execute(
            f"""
            SELECT
                c.chunk_id, c.paper_id, c.section, c.text,
                {", ".join(f"p.{column}" for column in PAPER_COLUMNS)}
            FROM chunks AS c
            JOIN papers AS p ON p.paper_id = c.paper_id
            WHERE c.chunk_id IN ({placeholders})
            """,
            tuple(chunk_ids),
        ).fetchall()
        return {str(row["chunk_id"]): row for row in rows}

    def _load_aliases(self, chunk_ids: Sequence[str]) -> dict[str, list[dict[str, Any]]]:
        if not chunk_ids:
            return {}
        placeholders = ",".join("?" for _ in chunk_ids)
        rows = self.connection.execute(
            f"""
            SELECT a.chunk_id, a.paper_id, p.title, p.source_url, p.pmid, p.pmcid, p.doi,
                   p.journal, p.year, p.author_string, p.license, p.reuse_license
            FROM chunk_aliases AS a
            JOIN papers AS p ON p.paper_id = a.paper_id
            WHERE a.chunk_id IN ({placeholders})
            ORDER BY a.chunk_id, a.paper_id
            """,
            tuple(chunk_ids),
        ).fetchall()
        aliases: dict[str, list[dict[str, Any]]] = {}
        for row in rows:
            record = {key: row[key] for key in row.keys() if key != "chunk_id"}
            aliases.setdefault(str(row["chunk_id"]), []).append(record)
        return aliases

    def search(
        self,
        query: str,
        top_k: int = 8,
        candidates: int = 50,
        max_chunks_per_paper: int = 2,
        rrf_k: int = 60,
    ) -> list[dict[str, Any]]:
        query = query.strip()
        if not query:
            raise ValueError("query must not be empty")
        if min(top_k, candidates, max_chunks_per_paper, rrf_k) <= 0:
            raise ValueError("retrieval limits and rrf_k must be positive")
        if top_k > 1_000 or candidates > 1_000:
            raise ValueError("top_k and candidates must not exceed 1000")
        candidates = max(candidates, top_k)

        dense_ids = self._dense_ranking(query, candidates)
        lexical_ids = self._lexical_ranking(query, candidates)
        fused: dict[str, float] = {}
        for ranking in (dense_ids, lexical_ids):
            for rank, chunk_id in enumerate(ranking, start=1):
                fused[chunk_id] = fused.get(chunk_id, 0.0) + 1.0 / (rrf_k + rank)

        # Model-self questions must never depend on a lucky semantic match. Force chunks from
        # the official pinned paper above ordinary literature, while still returning other hits.
        identity_query = is_model_identity_query(query)
        if identity_query:
            for rank, chunk_id in enumerate(self._pinned_ranking(candidates), start=1):
                fused[chunk_id] = max(fused.get(chunk_id, 0.0), 1.0 - rank * 0.001)

        ordered_ids = sorted(fused, key=lambda chunk_id: (-fused[chunk_id], chunk_id))
        rows = self._load_rows(ordered_ids)
        selected: list[tuple[str, sqlite3.Row]] = []
        paper_counts: dict[str, int] = {}
        for chunk_id in ordered_ids:
            row = rows.get(chunk_id)
            if row is None:
                LOGGER.warning("Chunk %s is present in ranking but absent from SQLite", chunk_id)
                continue
            paper_id = str(row["paper_id"])
            paper_limit = max(max_chunks_per_paper, 4) if identity_query and bool(row["is_pinned"]) else max_chunks_per_paper
            if paper_counts.get(paper_id, 0) >= paper_limit:
                continue
            paper_counts[paper_id] = paper_counts.get(paper_id, 0) + 1
            selected.append((chunk_id, row))
            if len(selected) >= top_k:
                break

        aliases = self._load_aliases([chunk_id for chunk_id, _row in selected])
        hits: list[dict[str, Any]] = []
        for rank, (chunk_id, row) in enumerate(selected, start=1):
            hit = SearchHit(
                rank=rank,
                score=fused[chunk_id],
                chunk_id=chunk_id,
                paper_id=str(row["paper_id"]),
                section=str(row["section"]),
                snippet=make_snippet(str(row["text"]), query),
                title=str(row["title"]),
                source_url=str(row["source_url"]),
                pmid=row["pmid"],
                pmcid=row["pmcid"],
                doi=row["doi"],
                journal=row["journal"],
                year=row["year"],
                author_string=row["author_string"],
                is_open_access=bool(row["is_open_access"]),
                citation_count=row["citation_count"],
                publication_type=row["publication_type"],
                license=row["license"],
                content_source=str(row["content_source"]),
                is_pinned=bool(row["is_pinned"]),
                reuse_license=row["reuse_license"],
                source_version=row["source_version"],
                retrieved_at=row["retrieved_at"],
                also_in=aliases.get(chunk_id, []),
            )
            hits.append(hit.to_dict())
        return hits


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query", help="Natural-language search query")
    parser.add_argument("--index-dir", type=Path, default=Path("index_output"))
    parser.add_argument("--model", help="Override the embedding model in manifest.json")
    parser.add_argument("--top-k", type=int, default=8)
    parser.add_argument("--candidates", type=int, default=50)
    parser.add_argument("--max-chunks-per-paper", type=int, default=2)
    parser.add_argument("--log-level", choices=("DEBUG", "INFO", "WARNING", "ERROR"), default="WARNING")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(level=getattr(logging, args.log_level), format="%(levelname)s: %(message)s")
    with HybridRetriever(args.index_dir, args.model) as retriever:
        hits = retriever.search(
            args.query,
            top_k=args.top_k,
            candidates=args.candidates,
            max_chunks_per_paper=args.max_chunks_per_paper,
        )
    print(json.dumps(hits, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (FileNotFoundError, RuntimeError, ValueError, sqlite3.Error) as exc:
        LOGGER.error("Search failed: %s", exc)
        sys.exit(1)
