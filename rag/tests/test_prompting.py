"""Citations must carry version, retrieval time and alias papers."""

from __future__ import annotations

from prompting import build_grounded_prompt


def test_citation_includes_version_retrieved_at_and_aliases():
    hit = {
        "chunk_id": "c1",
        "paper_id": "paper_a",
        "title": "Original",
        "snippet": "Evidence text.",
        "is_pinned": True,
        "source_version": "v2",
        "retrieved_at": "2026-12-11T00:00:00+00:00",
        "license": "http://creativecommons.org/licenses/by/4.0/",
        "reuse_license": "CC-BY",
        "also_in": [{"paper_id": "paper_b", "title": "Reprint", "doi": "10.1/b"}],
    }
    prompt, (citation,) = build_grounded_prompt("q", [hit])
    assert citation["source_version"] == "v2"
    assert citation["retrieved_at"] == "2026-12-11T00:00:00+00:00"
    assert citation["reuse_license"] == "CC-BY"
    assert citation["also_in"] == [{"paper_id": "paper_b", "title": "Reprint", "doi": "10.1/b"}]
    assert "version: v2" in prompt
    assert "identical text also published as: Reprint (DOI: 10.1/b)" in prompt


def test_hits_without_new_fields_still_work():
    prompt, (citation,) = build_grounded_prompt("q", [{"chunk_id": "c1", "title": "T", "snippet": "x"}])
    assert citation["also_in"] == []
    assert "version:" not in prompt
