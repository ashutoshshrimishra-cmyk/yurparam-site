"""M1 unified index: build, load, search per collection, and T10 startup validation.

T10 is inferred from MASTER_PLAN ("mismatch refuses to start"); the spec text defining it
has not been received. All data here is synthetic test data.
"""

from __future__ import annotations

import copy
import hashlib
import json
import sqlite3
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
faiss = pytest.importorskip("faiss")

import build_index as b  # noqa: E402
import classical_ingest as c  # noqa: E402
import unified_index as u  # noqa: E402
from conftest import with_cleared_lane  # noqa: E402
from test_caraka_parser import ALLOWLIST as CA_ALLOWLIST, TEI as CA_TEI  # noqa: E402

REGISTRY = Path(__file__).resolve().parents[1] / "classical_sources.json"


class HashingTestEmbedder:
    """TEST ONLY: deterministic bag-of-words hashing vectors. Never used outside tests."""

    def __init__(self, embedding):
        self.embedding = dict(embedding)
        self.dimension = int(embedding["dimension"])

    def describe(self):
        return u.embedding_signature(self.embedding)

    def _vector(self, text):
        vector = np.zeros(self.dimension, dtype=np.float32)
        for token in u.word_tokens(u.fold_for_ngrams(text)):
            digest = hashlib.sha256(token.encode()).digest()
            vector[int.from_bytes(digest[:4], "little") % self.dimension] += 1.0
        norm = np.linalg.norm(vector)
        return vector / norm if norm else vector

    def encode_passages(self, texts):
        return np.vstack([self._vector(text) for text in texts]).astype(np.float32)

    def encode_query(self, text):
        return self._vector(text).reshape(1, -1).astype(np.float32)


def paper(paper_id, title, abstract, **extra):
    fields = dict(
        paper_id=paper_id, source_url=f"https://europepmc.org/article/MED/{paper_id}", pmid=paper_id[-3:], pmcid=None,
        doi=f"10.0/{paper_id}", title=title, journal="Test Journal", year=2024, author_string="Test A",
        is_open_access=False, citation_count=None, publication_type="Journal Article", license=None,
        content_source="abstract_metadata", is_pinned=False, sections=[b.Section("Abstract", abstract)],
    )
    fields.update(extra)
    return b.Paper(**fields)


FILLER = " ".join(f"filler{i}" for i in range(60))
PAPERS = [
    paper("paper_001", "Ashwagandha and sleep quality", f"Withania somnifera ashwagandha improved sleep onset in a randomized trial. {FILLER}"),
    paper("paper_002", "वात दोष और नींद", f"इस अध्ययन में वात दोष और नींद की गुणवत्ता का मूल्यांकन किया गया। {FILLER}"),
    paper(
        "paper_003", "Kapha and obesity: a cohort", f"Kapha prakriti was associated with body mass index. {FILLER}",
        content_source="europe_pmc_oa_fulltext_xml", reuse_license="CC-BY", license="cc by", is_open_access=True,
    ),
]


@pytest.fixture
def config():
    return u.load_config()


@pytest.fixture
def lexical_config(config):
    cfg = copy.deepcopy(config)
    cfg["embedding"] = {"provider": "none"}
    return cfg


@pytest.fixture
def classical_passages():
    registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
    source = next(item for item in registry["sources"] if item["source_id"] == "sarit_carakasamhita")
    passages, _ = c.parse_source(CA_TEI.encode(), with_cleared_lane(source), {"sha256": "0", "fetched_at": "t"}, CA_ALLOWLIST)
    return passages


@pytest.fixture
def dense_index(tmp_path, config, classical_passages):
    embedder = HashingTestEmbedder(config["embedding"])
    u.build_unified_index(tmp_path / "idx", config, classical_passages, PAPERS, embedder=embedder)
    return tmp_path / "idx", embedder


@pytest.fixture
def lexical_index(tmp_path, lexical_config, classical_passages):
    u.build_unified_index(tmp_path / "lex", lexical_config, classical_passages, PAPERS)
    return tmp_path / "lex"


def test_fold_keeps_devanagari_and_strips_iast_diacritics():
    assert u.fold_for_ngrams("Dīrghañjīvitīyam") == "dirghanjivitiyam"
    assert u.fold_for_ngrams("वात दोष") == "वात दोष"


def test_build_and_load_on_cpu_with_dense(dense_index, config):
    index_dir, embedder = dense_index
    manifest = json.loads((index_dir / "manifest.json").read_text())
    assert set(manifest["collections"]) == {"classical", "modern"}
    assert manifest["embedding"]["model_id"] == config["embedding"]["model_id"]
    assert manifest["collections"]["modern"]["dense"]["rows"] == manifest["collections"]["modern"]["chunk_count"]
    index = u.open_unified_index(index_dir, config, embedder=embedder)
    try:
        hits = index.search("modern", "ashwagandha sleep", top_k=3)
        assert hits[0].chunk["record_id"] == "paper_001"
        assert {"words", "dense"} <= set(hits[0].matched_by)
        assert hits[0].score_scope == "modern-rrf"
        assert hits[0].chunk["citation"]["doi"] == "10.0/paper_001"
    finally:
        index.close()


def test_lexical_only_mode_loads_without_any_model(lexical_index, lexical_config):
    index = u.open_unified_index(lexical_index, lexical_config)
    try:
        assert index.collections["classical"].dense is None
        devanagari = index.search("modern", "वात दोष", top_k=3)
        assert devanagari[0].chunk["record_id"] == "paper_002"
        # Whole ASCII words already match through unicode61 remove_diacritics.
        whole = index.search("classical", "dirgham jivitam", top_k=3)
        assert whole[0].chunk["reference"]["internal_reference"] == "Ca.1.1.3"
        # A fragment of the compound "jīvitamanvicchan" is found only by character n-grams.
        fragment = index.search("classical", "jivitamanv", top_k=3)
        assert fragment[0].chunk["reference"]["internal_reference"] == "Ca.1.1.3"
        assert fragment[0].matched_by == ["ngrams"]
        assert fragment[0].score_scope == "classical-rrf"
    finally:
        index.close()


def test_romanised_query_reaches_iast_text_through_ngrams(lexical_index, lexical_config):
    # R5: "jeevitamanv" (ee for ī) is folded like the indexed "jīvitamanvicchan" ("jivitamanv").
    index = u.open_unified_index(lexical_index, lexical_config)
    try:
        hits = index.search("classical", "jeevitamanv", top_k=3)
        assert hits[0].chunk["reference"]["internal_reference"] == "Ca.1.1.3"
        assert "ngrams" in hits[0].matched_by
    finally:
        index.close()


def test_classical_chunk_keeps_reference_and_licence(lexical_index, lexical_config):
    index = u.open_unified_index(lexical_index, lexical_config)
    try:
        hit = index.search("classical", "guru piṣṭamayaṃ", top_k=1)[0].chunk
    finally:
        index.close()
    assert hit["reference"]["reference_kind"] == "unnumbered"
    assert hit["reference"]["canonical_reference"] is None
    assert hit["reference"]["display_reference"]["text_hi"].endswith("बिना number का पाठ (SARIT Ca.1.1.14 के बाद)")
    assert hit["licence"]["status"] == "cleared"
    assert "variant_readings" not in hit and "edition_footnotes" not in hit


def test_modern_licence_lane_and_export_flag(lexical_index):
    manifest = json.loads((lexical_index / "manifest.json").read_text())
    assert manifest["collections"]["modern"]["licence_lanes"] == {"cleared": 1, "review": 2}
    assert manifest["public_export_allowed"] is False


def test_pending_classical_passage_is_refused(classical_passages):
    passage = copy.deepcopy(classical_passages[0])
    passage["source"]["licence_lane"] = {"status": "pending", "redistribution_allowed": False}
    with pytest.raises(ValueError, match="pending"):
        u.classical_chunks([passage])


def test_existing_output_needs_replace(tmp_path, lexical_config, classical_passages):
    u.build_unified_index(tmp_path / "x", lexical_config, classical_passages, PAPERS)
    with pytest.raises(FileExistsError):
        u.build_unified_index(tmp_path / "x", lexical_config, classical_passages, PAPERS)
    u.build_unified_index(tmp_path / "x", lexical_config, classical_passages, PAPERS, replace=True)


# --- T10 (inferred): any mismatch refuses to start --------------------------------------


def refuses(index_dir, config, needle, embedder=None):
    with pytest.raises(u.IndexStartupError) as error:
        u.open_unified_index(index_dir, config, embedder=embedder)
    assert any(needle in problem for problem in error.value.problems), error.value.problems


def test_t10_model_id_mismatch(dense_index, config):
    index_dir, embedder = dense_index
    changed = copy.deepcopy(config)
    changed["embedding"]["model_id"] = "intfloat/multilingual-e5-base"
    refuses(index_dir, changed, "embedding.model_id")


def test_t10_dimension_and_prefix_mismatch(dense_index, config):
    index_dir, _ = dense_index
    changed = copy.deepcopy(config)
    changed["embedding"]["dimension"] = 768
    changed["embedding"]["query_prefix"] = ""
    refuses(index_dir, changed, "embedding.dimension")
    refuses(index_dir, changed, "embedding.query_prefix")


def test_t10_dense_expected_but_index_is_lexical(lexical_index, config):
    refuses(lexical_index, config, "embedding.provider")


def test_t10_missing_required_collection(tmp_path, lexical_config, classical_passages):
    u.build_unified_index(tmp_path / "only_classical", lexical_config, classical_passages, None)
    refuses(tmp_path / "only_classical", lexical_config, "required collection 'modern' is missing")


def test_t10_tampered_file_checksum(lexical_index, lexical_config):
    with (lexical_index / "collections" / "classical" / "chunks.jsonl").open("a") as handle:
        handle.write("\n")
    refuses(lexical_index, lexical_config, "classical/chunks.jsonl checksum")


def test_t10_lexical_row_count(lexical_index, lexical_config):
    connection = sqlite3.connect(lexical_index / "collections" / "modern" / "lexical.sqlite3")
    connection.execute("DELETE FROM chunks WHERE row = 0")
    connection.commit()
    connection.close()
    problems = u.validate_manifest(lexical_index, lexical_config, verify_checksums=False)
    assert any("lexical rows" in problem for problem in problems)


def test_t10_format_tokenizer_and_missing_manifest(lexical_index, lexical_config, tmp_path):
    changed = copy.deepcopy(lexical_config)
    changed["index_format"] = "anvesha-unified-2"
    changed["lexical"]["ngram_tokenizer"] = "unicode61"
    refuses(lexical_index, changed, "index_format")
    refuses(lexical_index, changed, "lexical.ngram_tokenizer")
    refuses(tmp_path / "nowhere", lexical_config, "not found")


def test_t10_embedder_must_match_config(dense_index, config):
    index_dir, _ = dense_index
    other = HashingTestEmbedder({**config["embedding"], "model_id": "someone/else"})
    refuses_loaded = pytest.raises(u.IndexStartupError, match="Loaded embedder")
    with refuses_loaded:
        u.open_unified_index(index_dir, config, embedder=other)


def test_t10_cli_check_exit_codes(dense_index, config, tmp_path, capsys):
    index_dir, _ = dense_index
    assert u.main(["check", "--index-dir", str(index_dir)]) == 0
    changed = copy.deepcopy(config)
    changed["embedding"]["dimension"] = 512
    path = tmp_path / "cfg.json"
    path.write_text(json.dumps(changed))
    assert u.main(["--config", str(path), "check", "--index-dir", str(index_dir)]) == 1
    assert "MISMATCH: embedding.dimension" in capsys.readouterr().out


# --- Kaggle artifact reuse --------------------------------------------------------------


def make_kaggle_dir(directory, config, model_id=None):
    directory.mkdir()
    b.write_corpus(directory / "corpus.jsonl", PAPERS)
    b.write_corpus(directory / "pinned_papers.jsonl", [])
    chunks = b.chunk_papers(PAPERS, 220, 40, 50)
    embedder = HashingTestEmbedder(config["embedding"])
    vectors = embedder.encode_passages([chunk.text for chunk in chunks])
    index = faiss.IndexFlatIP(vectors.shape[1])
    index.add(vectors)
    faiss.write_index(index, str(directory / "index.faiss"))
    np.save(directory / "chunk_ids.npy", np.asarray([chunk.chunk_id for chunk in chunks], dtype=str))
    (directory / "manifest.json").write_text(
        json.dumps(
            {
                "schema_version": b.SCHEMA_VERSION, "embedding_model": model_id or config["embedding"]["model_id"],
                "embedding_dimension": config["embedding"]["dimension"], "chunk_words": 220, "chunk_overlap": 40,
                "min_chunk_words": 50, "built_at": "test",
            }
        )
    )
    return {chunk.chunk_id: vectors[row] for row, chunk in enumerate(chunks)}


def test_kaggle_vectors_are_reused_in_order(tmp_path, config, classical_passages):
    expected = make_kaggle_dir(tmp_path / "kaggle", config)
    papers, info, vectors = u.kaggle_modern_vectors(tmp_path / "kaggle", config)
    assert info["kind"] == "kaggle_build_index"
    embedder = HashingTestEmbedder(config["embedding"])
    u.build_unified_index(tmp_path / "idx", config, classical_passages, papers, vectors, {"modern": info}, embedder=embedder)
    ids = [str(item) for item in np.load(tmp_path / "idx" / "collections" / "modern" / "dense_ids.npy")]
    stored = faiss.read_index(str(tmp_path / "idx" / "collections" / "modern" / "dense.faiss")).reconstruct_n(0, len(ids))
    assert all(np.allclose(stored[row], expected[chunk_id]) for row, chunk_id in enumerate(ids))
    u.open_unified_index(tmp_path / "idx", config, embedder=embedder).close()


def test_kaggle_model_mismatch_is_refused(tmp_path, config):
    make_kaggle_dir(tmp_path / "kaggle", config, model_id="sentence-transformers/all-MiniLM-L6-v2")
    with pytest.raises(u.IndexStartupError, match="Kaggle model"):
        u.kaggle_modern_vectors(tmp_path / "kaggle", config)


def test_kaggle_chunk_mismatch_is_refused(tmp_path, config):
    make_kaggle_dir(tmp_path / "kaggle", config)
    np.save(tmp_path / "kaggle" / "chunk_ids.npy", np.asarray(["chunk_x"], dtype=str))
    with pytest.raises(u.IndexStartupError, match="do not match"):
        u.kaggle_modern_vectors(tmp_path / "kaggle", config)


def test_vectors_are_reused_only_for_same_id_and_text(dense_index, config, classical_passages):
    directory, embedder = dense_index
    chunks = u.modern_chunks(PAPERS, config["modern_chunking"])
    changed = [dict(chunk) for chunk in chunks]
    changed[0]["text"] = changed[0]["text"] + " edited"
    calls = []

    class Counting(HashingTestEmbedder):
        def encode_passages(self, texts):
            calls.extend(texts)
            return super().encode_passages(texts)

    vectors, info = u.vectors_with_reuse(directory, "modern", changed, config, Counting(config["embedding"]))
    assert info["reused"] == len(chunks) - 1 and info["embedded"] == 1 and calls == [changed[0]["text"]]
    assert np.allclose(vectors[1:], embedder.encode_passages([c["text"] for c in changed[1:]]))
    classical, info = u.vectors_with_reuse(directory, "classical", u.classical_chunks(classical_passages), config, embedder)
    assert info["embedded"] == 0
    u.build_unified_index(directory.parent / "again", config, classical_passages, PAPERS, vectors, embedder=embedder,
                          classical_vectors=classical)
    u.open_unified_index(directory.parent / "again", config, embedder=embedder).close()


def test_vector_reuse_refuses_other_embedding(dense_index, config):
    directory, embedder = dense_index
    other = copy.deepcopy(config)
    other["embedding"]["model_id"] = "other/model"
    with pytest.raises(u.IndexStartupError, match="embedding settings differ"):
        u.vectors_with_reuse(directory, "modern", [], other, embedder)
