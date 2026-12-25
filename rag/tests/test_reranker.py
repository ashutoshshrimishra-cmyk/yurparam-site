"""Cross-encoder reranker on top of RRF, and the index-config switch (BGE-M3 profile).

No model is downloaded: the reranker here is a TEST ONLY stand-in that scores by a fixed rule.
The index is lexical-only, so these tests run without numpy or faiss. All data is synthetic.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

import build_index as b  # noqa: E402
import classical_ingest as c  # noqa: E402
import unified_index as u  # noqa: E402
from conftest import with_cleared_lane  # noqa: E402
from test_caraka_parser import ALLOWLIST as CA_ALLOWLIST, TEI as CA_TEI  # noqa: E402

RAG = Path(__file__).resolve().parents[1]
FILLER = " ".join(f"filler{i}" for i in range(60))


def paper(paper_id, title, abstract):
    return b.Paper(
        paper_id=paper_id, source_url=f"https://europepmc.org/article/MED/{paper_id}", pmid=paper_id[-3:], pmcid=None,
        doi=f"10.0/{paper_id}", title=title, journal="Test Journal", year=2024, author_string="Test A",
        is_open_access=False, citation_count=None, publication_type="Journal Article", license=None,
        content_source="abstract_metadata", is_pinned=False, sections=[b.Section("Abstract", f"{abstract} {FILLER}")],
    )


PAPERS = [
    paper("paper_001", "Ashwagandha sleep sleep sleep", "Ashwagandha sleep sleep sleep in a cohort of adults."),
    paper("paper_002", "Ashwagandha and stress", "Ashwagandha sleep onset improved in a randomized controlled trial."),
    paper("paper_003", "Kapha and obesity", "Kapha prakriti was associated with body mass index."),
]


class RuleReranker:
    """TEST ONLY: prefers text that mentions 'randomized'. Never used outside tests."""

    def __init__(self, fail=False, wrong_length=False):
        self.calls = []
        self.fail = fail
        self.wrong_length = wrong_length

    def describe(self):
        return {"provider": "test", "model_id": "rule-reranker"}

    def score(self, query, texts):
        self.calls.append((query, list(texts)))
        if self.fail:
            raise RuntimeError("TEST failure")
        scores = [1.0 if "randomized" in text else 0.0 for text in texts]
        return scores[:-1] if self.wrong_length else scores


@pytest.fixture
def lexical_config():
    cfg = copy.deepcopy(u.load_config(u.DEFAULT_CONFIG))
    cfg["embedding"] = {"provider": "none"}
    return cfg


@pytest.fixture
def lexical_index(tmp_path, lexical_config):
    registry = json.loads((RAG / "classical_sources.json").read_text(encoding="utf-8"))
    source = next(item for item in registry["sources"] if item["source_id"] == "sarit_carakasamhita")
    passages, _ = c.parse_source(CA_TEI.encode(), with_cleared_lane(source), {"sha256": "0", "fetched_at": "t"}, CA_ALLOWLIST)
    u.build_unified_index(tmp_path / "lex", lexical_config, passages, PAPERS)
    return tmp_path / "lex"


def test_rrf_order_without_a_reranker(lexical_index, lexical_config):
    index = u.open_unified_index(lexical_index, lexical_config)
    try:
        assert index.reranker is None and index.reranker_status == "off (not loaded)"
        hits = index.search("modern", "ashwagandha sleep", top_k=2)
        assert hits[0].chunk["record_id"] == "paper_001"
        assert hits[0].score_scope == "modern-rrf" and hits[0].rrf_rank is None
    finally:
        index.close()


def test_reranker_reorders_the_rrf_candidates(lexical_index, lexical_config):
    reranker = RuleReranker()
    index = u.open_unified_index(lexical_index, lexical_config, reranker=reranker)
    try:
        assert index.reranker_status == "on (rule-reranker)"
        hits = index.search("modern", "ashwagandha sleep", top_k=1)
        assert len(hits) == 1
        assert hits[0].chunk["record_id"] == "paper_002"
        assert hits[0].score_scope == "modern-rerank" and hits[0].rrf_rank == 2 and hits[0].score == 1.0
        # The pool is the configured number of candidates, not just top_k.
        assert len(reranker.calls[0][1]) == 2
        assert reranker.calls[0][0] == "ashwagandha sleep"
    finally:
        index.close()


@pytest.mark.parametrize("reranker", [RuleReranker(fail=True), RuleReranker(wrong_length=True)])
def test_reranker_failure_keeps_rrf_order(lexical_index, lexical_config, reranker):
    index = u.open_unified_index(lexical_index, lexical_config, reranker=reranker)
    try:
        hits = index.search("modern", "ashwagandha sleep", top_k=2)
        assert [hit.chunk["record_id"] for hit in hits] == ["paper_001", "paper_002"]
        assert hits[0].score_scope == "modern-rrf"
        assert index.collections["modern"].last_rerank_error
    finally:
        index.close()


def test_reranker_that_cannot_load_does_not_stop_start_up(lexical_index, lexical_config, monkeypatch):
    def broken(settings):
        raise RuntimeError("TEST no model")

    monkeypatch.setattr(u, "make_reranker", broken)
    index = u.open_unified_index(lexical_index, lexical_config, load_reranker=True)
    try:
        assert index.reranker is None and index.reranker_status.startswith("off: RuntimeError")
        assert index.search("modern", "ashwagandha sleep", top_k=1)[0].score_scope == "modern-rrf"
    finally:
        index.close()


def test_reranker_off_switch(lexical_config):
    assert u.safe_make_reranker({"provider": "none"}) == (None, "off (reranker.provider is none)")
    assert u.make_reranker(None) is None
    with pytest.raises(ValueError):
        u.make_reranker({"provider": "unknown"})


def test_time_budget_stops_between_batches(monkeypatch):
    clock = iter([0.0, 0.0, 10.0, 10.0])
    monkeypatch.setattr(u.time, "perf_counter", lambda: next(clock))
    with pytest.raises(u.RerankUnavailable):
        u.score_in_batches(lambda pairs: [0.5] * len(pairs), "q", ["a", "b", "c"], {"batch_size": 1, "budget_ms": 100})
    pairs_seen = []
    scores = u.score_in_batches(
        lambda pairs: pairs_seen.extend(pairs) or [0.1] * len(pairs), "q", ["x" * 50], {"batch_size": 4, "max_chars": 10}
    )
    assert scores == [0.1] and pairs_seen == [("q", "x" * 10)]


def test_reranker_settings_in_index_config():
    reranker = u.load_config(u.DEFAULT_CONFIG)["reranker"]
    assert reranker["provider"] == "cross-encoder" and reranker["model_id"] == "BAAI/bge-reranker-v2-m3"
    assert reranker["candidates"] >= 10 and reranker["budget_ms"] > 0


def test_bge_m3_profile_is_chosen_by_environment(monkeypatch):
    monkeypatch.delenv("ANVESHA_INDEX_CONFIG", raising=False)
    default = u.load_config()
    monkeypatch.setenv("ANVESHA_INDEX_CONFIG", "index_config.bge-m3.json")
    profile = u.load_config()
    assert default["embedding"]["model_id"] == "intfloat/multilingual-e5-small"
    assert profile["embedding"] == {**profile["embedding"], "model_id": "BAAI/bge-m3", "dimension": 1024,
                                    "query_prefix": "", "passage_prefix": ""}
    # Everything except the dense model is the same, so lexical search and the reranker behave the same.
    for key in ("index_format", "required_collections", "lexical", "modern_chunking", "retrieval", "reranker"):
        assert profile[key] == default[key], key


def test_bge_m3_index_is_refused_under_the_default_config(lexical_index, lexical_config):
    profile = json.loads((RAG / "index_config.bge-m3.json").read_text(encoding="utf-8"))
    problems = u.validate_manifest(lexical_index, profile, verify_checksums=False)
    assert any("embedding" in problem for problem in problems)
