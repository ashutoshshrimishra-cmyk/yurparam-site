"""Grounded answers: the generator writes only from the displayed sources, and every failure is retrieval-only.

ALL DATA IN THIS FILE IS SYNTHETIC TEST DATA. No test reaches the network or loads a model.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import time
from pathlib import Path

import pytest
import requests

import claim_check as cc
import generator as gen
import lexicon as lx
import query_rules as qr
import research_api as ra
import research_prompt as rp
from conftest import FakeResponse
from test_research_api import CLASSICAL, LANES, MODERN, FakeIndex, modern

GOOD = "Early waking reduced fatigue scores compared with placebo in 40 adults [1]."
QUESTION = "early waking fatigue"


class FakeGenerator:
    """TEST ONLY. Counts calls and keeps the prompts it was given."""

    system_prompt = None

    def __init__(self, text=None, error=None, delay=0.0):
        self.text, self.error, self.delay = text, error, delay
        self.prompts: list[str] = []

    def describe(self):
        return {"provider": "test"}

    def count_tokens(self, text):
        return len(text.split())

    def render(self, messages):
        return rp.render(messages)

    def generate(self, prompt, max_new_tokens, temperature):
        self.prompts.append(prompt)
        time.sleep(self.delay)
        if self.error:
            raise self.error
        return self.text


def generator_config(**generation):
    config = {**gen.load_generator_config(), "enabled": True, "provider": "local_peft"}
    config["generation"] = {**config["generation"], **generation}
    return config


def ask(generator, *, question=QUESTION, index=None, generate=True, config=None):
    query_config = qr.load_query_config()
    return asyncio.run(ra.answer_question(
        question, index=ra.LaneOverrideIndex(index or FakeIndex(), LANES), lexicon=lx.Lexicon([], query_config["lexicon"]),
        query_config=query_config, citation_index=ra.citation_index_from_chunks(CLASSICAL), audience="public",
        generate=generate, generator=generator, generator_config=config or generator_config()))


def retrieval_only(question=QUESTION, index=None):
    return ask(None, question=question, index=index, generate=False)


# --- (a) no sources: the model writes nothing -------------------------------------------------------------

def test_no_sources_the_model_is_not_called():
    fake = FakeGenerator(text=GOOD)
    empty = FakeIndex(classical_rows=[], modern_rows=[])
    out = ask(fake, index=empty)
    assert fake.prompts == []                                   # never called
    assert out["mode"] == "retrieval_only" and out["answer"] == "" and out["sources"] == []
    assert out["meta"]["generation"] == {"requested": True, "outcome": "no_sources"}
    assert {k: v for k, v in out.items() if k != "meta"} == {k: v for k, v in retrieval_only(index=empty).items() if k != "meta"}


def test_nothing_matching_the_question_also_keeps_the_model_out():
    fake = FakeGenerator(text=GOOD)
    out = ask(fake, question="completely unrelated quasar telescope question")
    assert fake.prompts == [] and out["mode"] == "retrieval_only"


def test_emergency_route_never_calls_the_model():
    fake = FakeGenerator(text=GOOD)
    out = ask(fake, question="I have chest pain and cannot breathe")
    assert fake.prompts == [] and out["mode"] == "retrieval_only" and out["sources"] == []


def test_not_requested_or_no_generator_is_the_old_response():
    fake = FakeGenerator(text=GOOD)
    out = ask(fake, generate=False)
    assert fake.prompts == [] and out["mode"] == "retrieval_only" and out["meta"]["generation"]["outcome"] == "not_requested"
    assert ask(None)["meta"]["generation"]["outcome"] == "generator_disabled"


# --- grounded answer -------------------------------------------------------------------------------------

def test_verified_sentence_becomes_the_answer_with_label_and_sources():
    fake = FakeGenerator(text=GOOD)
    out = ask(fake)
    assert out["mode"] == "grounded_answer" and out["meta"]["mode"] == "grounded_answer"
    assert out["answer"] == GOOD
    assert out["grounded_claims"] == [{"text": GOOD, "sources": [1]}]
    assert out["answer_label"].startswith("AyurParam wrote this answer only from the sources listed below")
    assert out["retrieval_answer"].startswith("Retrieved 1 modern study")
    assert out["sources"] == retrieval_only()["sources"]        # the displayed list is untouched


def test_the_model_sees_only_the_displayed_modern_sources():
    fake = FakeGenerator(text=GOOD)
    hidden = modern("m9", "TEST review-lane paper", "SECRET-ABSTRACT early waking fatigue in review lane records.", lane="review")
    ask(fake, index=FakeIndex(modern_rows=[*MODERN, hidden]))
    prompt = fake.prompts[0]
    assert "reduced fatigue scores" in prompt                   # the displayed card
    assert "SECRET-ABSTRACT" not in prompt                      # licence-review text never reaches the model
    assert "TEST verse" not in prompt and "Same paper from a second source" not in prompt


def test_citation_numbers_follow_the_displayed_order():
    second = modern("m4", "TEST second trial of early waking", "Early waking improved sleep latency in 30 adults with fatigue.", "Randomized Controlled Trial")
    fake = FakeGenerator(text="Early waking improved sleep latency in 30 adults with fatigue [2].")
    out = ask(fake, index=FakeIndex(modern_rows=[MODERN[0], second]))
    assert out["sources"][1]["title"] == "TEST second trial of early waking"
    assert out["grounded_claims"] == [{"text": "Early waking improved sleep latency in 30 adults with fatigue [2].", "sources": [2]}]
    assert "[2] TEST second trial of early waking" in fake.prompts[0]


# --- (b) an uncited or unverifiable sentence is dropped -----------------------------------------------------

def test_uncited_sentence_is_dropped():
    out = ask(FakeGenerator(text=f"{GOOD} Early waking also cures every disease."))
    assert out["mode"] == "grounded_answer" and out["answer"] == GOOD
    generation = out["meta"]["generation"]
    assert generation["sentences_kept"] == 1 and generation["sentences_dropped"] == 1 and generation["dropped_reasons"] == ["no_citation"]


@pytest.mark.parametrize("text", [
    "Early waking cures every disease.",                                      # no citation
    "Early waking reduced fatigue scores compared with placebo in 400 adults [1].",   # number not in the source
    "Early waking reduced fatigue scores compared with placebo in 40 adults [7].",    # unknown source
    "Early waking did not reduce fatigue scores compared with placebo in 40 adults [1].",   # opposite meaning
    "Study type: RCT [1].",                                                   # label reserved for metadata
])
def test_if_no_sentence_survives_the_answer_is_retrieval_only(text):
    out = ask(FakeGenerator(text=text))
    base = retrieval_only()
    assert out["mode"] == "retrieval_only" and out["answer"] == base["answer"] != ""
    assert out["meta"]["generation"]["outcome"] == "nothing_verified"
    assert "grounded_claims" not in out and "answer_label" not in out


def test_a_model_that_only_abstains_leaves_the_retrieval_output():
    out = ask(FakeGenerator(text="The sources do not address this question."))
    assert out["mode"] == "retrieval_only" and out["meta"]["generation"]["outcome"] == "model_abstained"


# --- (c) model failure: today's retrieval-only output -----------------------------------------------------

@pytest.mark.parametrize("fake", [
    FakeGenerator(error=RuntimeError("TEST ZeroGPU quota")),
    FakeGenerator(error=gen.GeneratorUnavailable("TEST")),
    FakeGenerator(error=TimeoutError("TEST")),
], ids=["runtime", "unavailable", "timeout_error"])
def test_model_failure_gives_the_retrieval_only_response(fake):
    out = ask(fake)
    base = retrieval_only()
    assert out["mode"] == "retrieval_only"
    assert {k: v for k, v in out.items() if k != "meta"} == {k: v for k, v in base.items() if k != "meta"}
    assert out["meta"]["generation"]["outcome"] == "model_failed"
    assert "TEST ZeroGPU" not in json.dumps(out)                # the upstream message is not passed on


def test_a_slow_model_times_out_into_retrieval_only():
    out = ask(FakeGenerator(text=GOOD, delay=0.6), config=generator_config(timeout_ms=100))
    assert out["mode"] == "retrieval_only" and out["meta"]["generation"]["outcome"] == "model_failed"
    assert out["answer"] == retrieval_only()["answer"]


def test_a_broken_verifier_input_still_returns_the_response(monkeypatch):
    def boom(*args, **kwargs):
        raise ValueError("TEST")

    monkeypatch.setattr(ra, "summarise", boom)
    out = ask(FakeGenerator(text=GOOD))
    assert out["mode"] == "retrieval_only" and out["answer"] == retrieval_only()["answer"]


def test_label_language():
    assert ra._label("hi").startswith("आयुरपरम")
    assert ra._label("en") == ra._label("hinglish") == ra._label(None)


# --- Gradio Space provider ---------------------------------------------------------------------------------

class FakeStream:
    def __init__(self, lines):
        self.lines = lines

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def raise_for_status(self):
        pass

    def iter_lines(self, decode_unicode=True):
        return iter(self.lines)


def space_config():
    return {**generator_config(), "provider": "gradio_space"}


def fake_space(monkeypatch, stream_lines, calls):
    def post(url, json=None, headers=None, timeout=None):
        calls.append(("POST", url, json, headers))
        return FakeResponse(text='{"event_id": "e1"}', url=url)

    def get(url, headers=None, stream=False, timeout=None):
        calls.append(("GET", url, None, headers))
        return FakeStream(stream_lines)

    monkeypatch.setattr(requests, "post", post)
    monkeypatch.setattr(requests, "get", get)


def test_space_provider_needs_a_url_and_https(monkeypatch):
    monkeypatch.delenv("ANVESHA_GENERATOR_SPACE_URL", raising=False)
    generator, reason = gen.safe_make_generator(space_config())
    assert generator is None and "ANVESHA_GENERATOR_SPACE_URL" in reason
    monkeypatch.setenv("ANVESHA_GENERATOR_SPACE_URL", "http://example.com")
    assert gen.safe_make_generator(space_config())[0] is None
    assert gen.make_generator({**space_config(), "enabled": False}) is None


def test_space_provider_sends_question_and_sources_and_reads_the_answer(monkeypatch):
    monkeypatch.setenv("ANVESHA_GENERATOR_SPACE_URL", "https://test-owner-research.hf.space/")
    monkeypatch.setenv("HF_TOKEN", "TEST-TOKEN-NOT-REAL")
    calls = []
    fake_space(monkeypatch, ["event: generating", 'data: ["partial"]', "event: complete", f"data: {json.dumps([GOOD])}"], calls)
    generator = gen.make_generator(space_config())
    result = asyncio.run(gen.summarise(
        QUESTION, [{"chunk_id": "m1", "title": "TEST trial", "text": "Early waking reduced fatigue scores compared with placebo in 40 adults.",
                    "citation": {"pmid": "1"}, "evidence": {"study_type": "rct"}}], generator, space_config()))
    assert result["mode"] == "summary" and result["claims"][0]["text"] == GOOD
    method, url, body, headers = calls[0]
    assert (method, url) == ("POST", "https://test-owner-research.hf.space/gradio_api/call/research")
    assert body["data"][0] == QUESTION and body["data"][1].startswith("[1] TEST trial") and "Abstract: Early waking" in body["data"][1]
    assert headers["Authorization"] == "Bearer TEST-TOKEN-NOT-REAL"
    assert calls[1][1].endswith("/gradio_api/call/research/e1")


@pytest.mark.parametrize("lines", [
    ["event: error", "data: null"],                              # ZeroGPU quota used up
    ["event: complete", "data: [null]"],
    ["event: complete", 'data: [""]'],
    [],
])
def test_space_failures_fall_back_to_source_cards(monkeypatch, lines):
    monkeypatch.setenv("ANVESHA_GENERATOR_SPACE_URL", "https://test-owner-research.hf.space")
    fake_space(monkeypatch, lines, [])
    result = asyncio.run(gen.summarise("q", [{"chunk_id": "m1", "title": "T", "text": "TEST text."}], gen.make_generator(space_config()), space_config()))
    assert result["mode"] == "source_cards_only" and result["reason"].startswith("generator error")


def test_space_token_is_not_sent_to_other_hosts(monkeypatch):
    monkeypatch.setenv("ANVESHA_GENERATOR_SPACE_URL", "https://example.com")
    monkeypatch.setenv("HF_TOKEN", "TEST-TOKEN-NOT-REAL")
    assert gen.make_generator(space_config()).token == ""


# --- the Space app: /search with generate ----------------------------------------------------------------

@pytest.fixture
def client(monkeypatch):
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    spec = importlib.util.spec_from_file_location("space_app_under_test", Path(__file__).resolve().parents[2] / "rag_space" / "app.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    query_config = qr.load_query_config()
    for key, value in {"ready": True, "index": ra.LaneOverrideIndex(FakeIndex(), LANES), "query_config": query_config,
                       "lexicon": lx.Lexicon([], query_config["lexicon"]), "citation_index": ra.citation_index_from_chunks(CLASSICAL),
                       "concept_mappings": [], "index_info": {}}.items():
        monkeypatch.setitem(module.STATE, key, value)
    from fastapi.testclient import TestClient

    return module, TestClient(module.app)


def test_search_default_is_retrieval_only_even_with_a_generator(client):
    module, http = client
    fake = FakeGenerator(text=GOOD)
    module.STATE["generator"], module.STATE["generator_config"] = fake, generator_config()
    body = http.post("/search", json={"question": QUESTION}).json()
    assert body["mode"] == "retrieval_only" and fake.prompts == []


def test_search_with_generate_returns_a_grounded_answer(client):
    module, http = client
    module.STATE["generator"], module.STATE["generator_config"] = FakeGenerator(text=GOOD), generator_config()
    body = http.post("/search", json={"question": QUESTION, "generate": True}).json()
    assert body["mode"] == "grounded_answer" and body["answer"] == GOOD


def test_search_with_generate_but_generator_off_is_retrieval_only(client):
    module, http = client
    module.STATE["generator"], module.STATE["generator_config"] = None, None
    body = http.post("/search", json={"question": QUESTION, "generate": True}).json()
    assert body["mode"] == "retrieval_only" and body["meta"]["generation"]["outcome"] == "generator_disabled"


def test_start_generator_is_off_by_default_and_never_raises(client, monkeypatch):
    module, http = client
    module.start_generator()
    assert module.STATE["generator"] is None and module.STATE["generator_status"].startswith("off")
    assert http.get("/health").json()["generator"].startswith("off")
    monkeypatch.setattr(module.gen, "load_generator_config", lambda: (_ for _ in ()).throw(OSError("TEST")))
    module.start_generator()
    assert module.STATE["generator"] is None and module.STATE["generator_status"] == "off: OSError"


def test_claim_check_is_the_verifier_used():
    assert cc.verify_claims(GOOD, [{"number": 1, "chunk_id": "m1", "text": MODERN[0]["text"], "evidence": {"study_type": "rct"}}])["claims"]
