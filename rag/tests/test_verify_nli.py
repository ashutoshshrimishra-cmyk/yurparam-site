"""The optional NLI check of POST /verify (claim_check.nli_mode, rag/nli_support.py). Off by default.

No test loads a model or reaches the network: the NLI function is a stand-in that returns fixed probabilities. What the real
model does on the labelled pairs was measured separately (python rag/verify_eval.py --nli-dir DIR --stress; docs/VERIFY_EVAL.md).
"""

from __future__ import annotations

import copy
import importlib.util
import sys
from pathlib import Path

import pytest

import claim_check as cc
import nli_support as ns
import research_api as ra
import verify_eval as ve
from evidence import load_evidence_config

DATA = ve.load_pairs()
BY_ID = {pair["id"]: pair for pair in DATA["pairs"]}
ENTAILED = {"entailment": 0.9, "neutral": 0.08, "contradiction": 0.02}
NEUTRAL = {"entailment": 0.1, "neutral": 0.85, "contradiction": 0.05}


class Recorder:
    def __init__(self, verdict):
        self.verdict, self.calls = verdict, []

    def __call__(self, premise, hypothesis):
        self.calls.append((premise, hypothesis))
        return self.verdict


def check(pair_id, mode, hook, semantic=None):
    pair = BY_ID[pair_id]
    return ra.verify_answer(pair["sentence"], DATA["cases"][pair["case"]]["sources"], language=pair["language"],
                            config=ve.variant_config("cited_text", False, mode), entailment=hook, semantic_support=semantic)


def test_the_hook_is_ignored_while_the_mode_is_off():
    hook = Recorder(ENTAILED)
    out = check("P02", "off", hook)
    assert out["claims"] == [] and hook.calls == [] and out["settings"]["nli_mode"] == "off"


def test_no_hook_means_the_old_behaviour_even_if_the_mode_is_on():
    out = check("P02", "replace", None)   # callers such as the grounded-answer path do not pass a hook
    assert out["claims"] == [] and out["details"][0]["reason"] == "not_supported_by_cited_source"
    assert out["settings"]["nli_mode"] == "off"


def test_an_unknown_mode_is_refused():
    with pytest.raises(ValueError):
        check("P02", "sometimes", Recorder(ENTAILED))


def test_replace_lets_the_model_decide_a_sentence_that_passes_every_guard():
    kept = check("P02", "replace", Recorder(ENTAILED))
    row = kept["details"][0]
    assert len(kept["claims"]) == 1 and row["method"] == "nli" and row["support"] == 0.9
    assert row["scores"]["nli"] == {"entailment": 0.9, "neutral": 0.08, "contradiction": 0.02}
    assert kept["settings"]["nli_mode"] == "replace"
    dropped = check("P02", "replace", Recorder(NEUTRAL))
    assert dropped["claims"] == [] and dropped["details"][0]["reason"] == "not_entailed_by_cited_source"


def test_replace_reads_the_cited_passage_and_the_sentence_without_its_marker():
    hook = Recorder(ENTAILED)
    check("P02", "replace", hook)
    premise, hypothesis = hook.calls[0]
    assert "Sleep efficiency (SE) scores improved by over 9%" in premise and "Ayurveda Treatments for Insomnia" in premise
    assert "[2]" not in hypothesis and hypothesis.startswith("Patients slept more efficiently")


def test_the_model_cannot_rescue_a_sentence_that_a_guard_dropped():
    hook = Recorder(ENTAILED)
    for pair_id, reason in (("P06", "negation_not_in_cited_source"), ("P07", "number_not_in_cited_source"), ("P08", "number_not_in_cited_source"),
                            ("P09", "no_citation")):
        out = check(pair_id, "replace", hook)
        assert out["claims"] == [] and out["details"][0]["reason"] == reason, pair_id
    assert hook.calls == []   # the model is not even asked


def test_replace_judges_a_hindi_sentence_without_the_embedder():
    kept = check("P22", "replace", Recorder(ENTAILED))
    assert len(kept["claims"]) == 1 and kept["details"][0]["method"] == "nli"
    assert check("P22", "replace", Recorder(NEUTRAL))["claims"] == []


def test_replace_does_not_call_the_embedder():
    calls = []
    check("P22", "replace", Recorder(ENTAILED), semantic=lambda claim, texts: calls.append(claim) or 1.0)
    assert calls == []


def test_and_needs_both_the_word_overlap_check_and_the_model():
    hook = Recorder(ENTAILED)
    assert check("P02", "and", hook)["claims"] == [] and hook.calls == []   # word overlap drops it first; the model is not asked
    kept = check("P01", "and", hook)
    assert len(kept["claims"]) == 1 and kept["details"][0]["method"] == "lexical+nli"
    refused = check("P01", "and", Recorder(NEUTRAL))
    assert refused["claims"] == [] and refused["details"][0]["reason"] == "not_entailed_by_cited_source"


def test_a_skipped_check_drops_the_sentence_and_says_why():
    for why in ("model_not_loaded", "time_budget", "passage_too_long"):
        out = check("P01", "replace", Recorder({"skipped": why}))
        row = out["details"][0]
        assert out["claims"] == [] and row["reason"] == "nli_not_run" and row["scores"]["nli"] == {"skipped": why}


def test_the_rule_is_that_entailment_is_the_top_label():
    assert cc.nli_entails({"entailment": 0.4, "neutral": 0.35, "contradiction": 0.25})
    assert not cc.nli_entails({"entailment": 0.45, "neutral": 0.5, "contradiction": 0.05})
    assert ns.is_entailed({"entailment": 0.4, "neutral": 0.35, "contradiction": 0.25}) == cc.nli_entails({"entailment": 0.4, "neutral": 0.35, "contradiction": 0.25})


# --- nli_support without a model ----------------------------------------------------------------------------------------

def test_windows_keep_order_and_respect_the_limit():
    windows = ns.pack_windows(["a", "b", "c", "d", "e"], [3, 3, 3, 3, 3], 7)
    assert windows == [["a", "b"], ["c", "d"], ["e"]]
    assert ns.pack_windows(["huge"], [900], 100) == [["huge"]]   # a sentence that is too long stands alone; the tokenizer truncates it
    assert ns.pack_windows([], [], 100) == []


class FakeModel:
    max_windows = 2

    def __init__(self, windows, answers):
        self._windows, self._answers, self.seen = windows, list(answers), []

    def windows(self, premise, hypothesis):
        return self._windows

    def classify(self, premise, hypothesis):
        self.seen.append(premise)
        return self._answers.pop(0)


def test_the_hook_takes_the_window_with_the_most_entailment():
    model = FakeModel(["w1", "w2"], [NEUTRAL, ENTAILED])
    assert ns.entailment_hook(model, max_seconds=5)("long premise", "claim") == ENTAILED
    assert model.seen == ["w1", "w2"]


def test_the_hook_skips_instead_of_truncating_a_passage_with_too_many_windows():
    model = FakeModel(["w1", "w2", "w3"], [ENTAILED] * 3)
    assert ns.entailment_hook(model, max_seconds=5)("p", "c") == {"skipped": "passage_too_long"} and model.seen == []


def test_the_hook_skips_when_there_is_no_model_or_no_time():
    assert ns.entailment_hook(None, max_seconds=5)("p", "c") == {"skipped": "model_not_loaded"}
    ticks = iter([0.0, 1.0, 99.0])   # made at 0, first window at 1, second window after the 5 s budget
    model = FakeModel(["w1", "w2"], [NEUTRAL, ENTAILED])
    assert ns.entailment_hook(model, max_seconds=5, clock=lambda: next(ticks))("p", "c") == {"skipped": "time_budget"}


def test_the_hook_builder_returns_none_while_the_mode_is_off_and_a_hook_otherwise():
    config = copy.deepcopy(load_evidence_config())
    assert ra.verify_nli_hook(None, config) is None
    config["claim_check"]["nli_mode"] = "replace"
    assert ra.verify_nli_hook(None, config)("p", "c") == {"skipped": "model_not_loaded"}


def test_the_pinned_model_settings_are_complete():
    nli = load_evidence_config()["claim_check"]["nli"]
    assert len(nli["revision"]) == 40 and all(ch in "0123456789abcdef" for ch in nli["revision"])
    assert nli["model_id"].count("/") == 1 and nli["onnx_file"].endswith(".onnx")
    assert nli["max_seconds_per_request"] < 8   # the website gives the whole sentence check 8 s (D-101)


# --- the Space ---------------------------------------------------------------------------------------------------------

@pytest.fixture
def space(monkeypatch):
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    spec = importlib.util.spec_from_file_location("space_app_for_verify_nli", Path(ra.__file__).resolve().parents[1] / "rag_space" / "app.py")
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    from fastapi.testclient import TestClient

    return module, TestClient(module.app)


def with_mode(monkeypatch, mode):
    config = copy.deepcopy(load_evidence_config())
    config["claim_check"]["nli_mode"] = mode
    monkeypatch.setattr(ra.ev, "load_evidence_config", lambda *a, **k: config)
    monkeypatch.setattr(cc, "load_evidence_config", lambda *a, **k: config)
    return config


def payload(pair_id):
    pair = BY_ID[pair_id]
    return {"answer": pair["sentence"], "language": pair["language"], "sources": DATA["cases"][pair["case"]]["sources"]}


def test_start_nli_does_nothing_while_the_mode_is_off(space, monkeypatch):
    module, client = space
    monkeypatch.setattr(ns, "load_from_config", lambda settings: pytest.fail("the model must not load while the mode is off"))
    module.start_nli()
    assert module.STATE["nli"] is None and module.STATE["nli_status"].startswith("off")
    assert client.get("/health").json()["nli"].startswith("off")


def test_start_nli_loads_the_pinned_model_when_the_mode_is_on(space, monkeypatch):
    module, client = space
    seen = []
    config = with_mode(monkeypatch, "replace")
    monkeypatch.setattr(ns, "load_from_config", lambda settings: seen.append(settings) or "MODEL")
    module.start_nli()
    assert seen == [config["claim_check"]["nli"]] and module.STATE["nli"] == "MODEL"
    assert module.STATE["nli_status"].startswith("on (replace, ") and config["claim_check"]["nli"]["revision"][:8] in module.STATE["nli_status"]


def test_a_model_that_cannot_load_is_reported_and_its_sentences_are_dropped(space, monkeypatch):
    module, client = space

    def broken(settings):
        raise ModuleNotFoundError("onnxruntime")

    with_mode(monkeypatch, "replace")
    monkeypatch.setattr(ns, "load_from_config", broken)
    module.start_nli()
    assert module.STATE["nli"] is None and module.STATE["nli_status"] == "unavailable: ModuleNotFoundError"
    body = client.post("/verify", json=payload("P01")).json()
    assert body["claims"] == [] and body["details"][0]["reason"] == "nli_not_run" and body["details"][0]["scores"]["nli"] == {"skipped": "model_not_loaded"}
    assert body["settings"]["nli_mode"] == "replace"


def test_verify_uses_the_loaded_model_only_when_the_mode_is_on(space, monkeypatch):
    module, client = space

    class Model:
        max_windows = 4

        def windows(self, premise, hypothesis):
            return [premise]

        def classify(self, premise, hypothesis):
            return ENTAILED

    module.STATE["nli"] = Model()
    off = client.post("/verify", json=payload("P02")).json()
    assert off["claims"] == [] and off["settings"]["nli_mode"] == "off"
    with_mode(monkeypatch, "replace")
    on = client.post("/verify", json=payload("P02")).json()
    assert len(on["claims"]) == 1 and on["details"][0]["method"] == "nli" and on["settings"]["nli_mode"] == "replace"
