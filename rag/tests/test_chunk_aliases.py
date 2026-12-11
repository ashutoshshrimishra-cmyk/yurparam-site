"""Identical text from two papers must keep both papers citable."""

from __future__ import annotations

import json
import sqlite3

import pytest

import build_index as b
import retriever as r

TEXT = " ".join(f"word{i}" for i in range(300))
UNIQUE = " ".join(f"other{i}" for i in range(120))


def paper(paper_id, sections, **extra):
    return b.Paper(
        paper_id=paper_id,
        source_url=f"https://europepmc.org/article/MED/{paper_id}",
        pmid=paper_id[-1],
        pmcid=None,
        doi=f"10.1/{paper_id}",
        title=f"Title {paper_id}",
        journal="J",
        year=2024,
        author_string="A",
        is_open_access=False,
        citation_count=None,
        publication_type="Journal Article",
        license=None,
        content_source="abstract_metadata",
        is_pinned=False,
        sections=[b.Section(name, text) for name, text in sections],
        **extra,
    )


def test_duplicate_text_becomes_alias_not_dropped_paper():
    papers = [
        paper("paper_a", [("Abstract", TEXT)]),
        paper("paper_b", [("Abstract", TEXT)]),
        paper("paper_c", [("Abstract", TEXT), ("Body", UNIQUE)]),
    ]
    chunks = b.chunk_papers(papers, 220, 40, 50)
    duplicated = [chunk for chunk in chunks if chunk.paper_id == "paper_a"]
    assert len(duplicated) == 2
    assert all(chunk.alias_paper_ids == ("paper_b", "paper_c") for chunk in duplicated)
    # The text is embedded once; paper_c's unique text is still its own chunk.
    assert len(chunks) == 3
    assert {chunk.paper_id for chunk in chunks} == {"paper_a", "paper_c"}


def test_repeat_inside_one_paper_is_not_an_alias():
    chunks = b.chunk_papers([paper("paper_a", [("Abstract", TEXT), ("Body", TEXT)])], 220, 40, 50)
    assert len(chunks) == 2
    assert all(chunk.alias_paper_ids == () for chunk in chunks)


def test_alias_ids_are_deterministic():
    papers = [paper("paper_b", [("Abstract", TEXT)]), paper("paper_a", [("Abstract", TEXT)])]
    first = b.chunk_papers(papers, 220, 40, 50)
    second = b.chunk_papers(list(reversed(papers)), 220, 40, 50)
    assert first == second


@pytest.fixture
def alias_index(tmp_path):
    papers = [
        paper("paper_a", [("Abstract", TEXT)], source_version=None, retrieved_at="2026-12-11T00:00:00+00:00"),
        paper("paper_b", [("Abstract", TEXT)], reuse_license="CC-BY"),
    ]
    chunks = b.chunk_papers(papers, 220, 40, 50)
    b.create_sqlite(tmp_path / "metadata.sqlite3", papers, chunks)
    retriever = object.__new__(r.HybridRetriever)
    retriever.connection = sqlite3.connect(tmp_path / "metadata.sqlite3")
    retriever.connection.row_factory = sqlite3.Row
    retriever._dense_ranking = lambda query, candidates: []
    yield retriever, chunks
    retriever.close()


def test_sqlite_stores_aliases(alias_index):
    retriever, chunks = alias_index
    rows = retriever.connection.execute("SELECT chunk_id, paper_id FROM chunk_aliases ORDER BY chunk_id").fetchall()
    assert [(row["chunk_id"], row["paper_id"]) for row in rows] == [(c.chunk_id, "paper_b") for c in chunks]


def test_search_hit_lists_alias_paper(alias_index):
    retriever, _chunks = alias_index
    hits = retriever.search("word5 word6", top_k=1)
    (hit,) = hits
    assert hit["paper_id"] == "paper_a"
    assert hit["retrieved_at"] == "2026-12-11T00:00:00+00:00"
    (alias,) = hit["also_in"]
    assert alias["paper_id"] == "paper_b"
    assert alias["doi"] == "10.1/paper_b"
    assert alias["reuse_license"] == "CC-BY"
    json.dumps(hits)  # Hits stay JSON-serialisable for the future API.


def test_retriever_rejects_old_index_schema(tmp_path):
    for name in ("index.faiss", "chunk_ids.npy", "metadata.sqlite3"):
        (tmp_path / name).write_bytes(b"")
    (tmp_path / "manifest.json").write_text(json.dumps({"schema_version": "1.0"}))
    pytest.importorskip("faiss")
    pytest.importorskip("sentence_transformers")
    with pytest.raises(ValueError, match="rebuild"):
        r.HybridRetriever(tmp_path)
