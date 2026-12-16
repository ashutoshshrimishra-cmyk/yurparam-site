"""POST /verify (the sentence check used by the website proxy) and the classical edition links.

ALL DATA IN THIS FILE IS SYNTHETIC TEST DATA. No test reaches the network or loads a model.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

import research_api as ra
from test_research_api import FakeIndex, run

SOURCES = [
    {"number": 1, "title": "TEST trial of early waking", "study_type": "rct", "pmid": "12345678",
     "text": "Early waking reduced fatigue scores compared with placebo in 40 adults."},
    {"number": 2, "title": "TESTWORK T 1.1", "text": "TEST nidrā verse about waking early"},
]


def test_a_supported_cited_sentence_is_kept_with_its_numbers_and_label():
    out = ra.verify_answer("Early waking reduced fatigue scores compared with placebo in 40 adults [1].", SOURCES)
    assert [c["sources"] for c in out["claims"]] == [[1]]
    assert out["answer"].startswith("Early waking reduced fatigue") and out["answer_label"]
    assert out["dropped"] == 0


def test_uncited_unsupported_and_unknown_citations_are_dropped():
    text = ("Early waking reduced fatigue scores compared with placebo in 40 adults [1]. "
            "Early waking cures every disease without exception. "
            "Early waking reduced fatigue scores compared with placebo in 40 adults [9].")
    out = ra.verify_answer(text, SOURCES)
    assert [c["sources"] for c in out["claims"]] == [[1]]
    assert out["dropped"] == 2
    assert {"no_citation", "cites_unknown_source"} <= set(out["dropped_reasons"])


def test_nothing_kept_means_no_answer_and_no_label():
    out = ra.verify_answer("Made up sentence that no source supports [1].", SOURCES)
    assert out["claims"] == [] and out["answer"] == "" and out["answer_label"] is None


def test_an_invented_number_is_dropped():
    out = ra.verify_answer("Early waking reduced fatigue scores compared with placebo in 400 adults [1].", SOURCES)
    assert out["claims"] == [] and "number_not_in_cited_source" in out["dropped_reasons"]


def test_not_enough_evidence_is_not_an_answer():
    out = ra.verify_answer("There is not enough evidence in the sources to answer this question.", SOURCES)
    assert out["claims"] == []


def test_label_follows_the_language_of_the_question():
    english, hindi = ra._label("en"), ra._label("hi")
    assert "AyurParam" in english and english != hindi and any("\u0900" <= ch <= "\u097f" for ch in hindi)


def test_an_english_answer_to_a_hindi_question_is_not_shown():
    out = ra.verify_answer("Early waking reduced fatigue scores compared with placebo in 40 adults [1].", SOURCES, language="hi")
    assert out["claims"] == [] and out["answer_label"] is None


@pytest.fixture
def http(monkeypatch):
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    spec = importlib.util.spec_from_file_location("space_app_for_verify", Path(__file__).resolve().parents[2] / "rag_space" / "app.py")
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)   # pydantic resolves the request model's annotations through sys.modules
    spec.loader.exec_module(module)
    from fastapi.testclient import TestClient

    return TestClient(module.app)


def test_verify_endpoint_keeps_only_checked_sentences(http):
    payload = {"answer": "Early waking reduced fatigue scores compared with placebo in 40 adults [1]. Unsupported claim here [2].",
               "sources": SOURCES}
    body = http.post("/verify", json=payload).json()
    assert [c["sources"] for c in body["claims"]] == [[1]]
    assert body["dropped"] == 1


def test_verify_endpoint_refuses_oversized_input(http):
    assert http.post("/verify", json={"answer": "x" * 6001, "sources": SOURCES}).status_code == 413
    assert http.post("/verify", json={"answer": "ok", "sources": [{"number": 1, "text": "y" * 6001}]}).status_code == 413
    assert http.post("/verify", json={"answer": "ok"}).status_code == 422
    assert http.post("/verify", json={"answer": "ok", "sources": [{"number": "1", "text": "t"}]}).status_code == 422
    assert http.post("/verify", json={"answer": "ok", "sources": [{"number": 1}]}).status_code == 422


def test_verify_makes_no_network_call(http, monkeypatch):
    import socket

    def blocked(*args, **kwargs):
        raise AssertionError("network used")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    assert http.post("/verify", json={"answer": "Unsupported [1].", "sources": SOURCES}).status_code == 200


# --- classical edition links -------------------------------------------------------------------------------------------

def test_every_registry_entry_has_a_github_page_link_built_from_its_own_fields():
    registry = json.loads((Path(ra.__file__).parent / "classical_sources.json").read_text(encoding="utf-8"))
    links = ra.source_links()
    assert len(links) == len(registry["sources"]) > 0
    for entry in registry["sources"]:
        assert links[entry["source_id"]] == f"https://github.com/{entry['repository']}/blob/{entry['ref']}/{entry['file_path']}"
        assert entry["url"] == f"https://raw.githubusercontent.com/{entry['repository']}/{entry['ref']}/{entry['file_path']}"   # the file the text came from
        assert links[entry["source_id"]].startswith("https://")


def test_classical_refs_carry_the_link_of_their_source_or_none():
    ra._CLASSICAL_LINKS.clear()
    try:
        out = run("early waking fatigue", FakeIndex())
        assert [c["url"] for c in out["classical_refs"]] == [None]    # "test_classical" is not in the registry: no invented link
        ra._CLASSICAL_LINKS.update({"test_classical": "https://github.com/test/repo/blob/main/t.xml"})
        out = run("early waking fatigue", FakeIndex())
        assert [c["url"] for c in out["classical_refs"]] == ["https://github.com/test/repo/blob/main/t.xml"]
    finally:
        ra._CLASSICAL_LINKS.clear()
