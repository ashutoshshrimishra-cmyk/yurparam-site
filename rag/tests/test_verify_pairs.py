"""The /verify claim checker against the hand-labelled pairs (rag/tests/data/verify_pairs.json), and its switches.

The pairs were labelled by an AI agent and are not yet reviewed by a person; there are few of them. This file pins
today's behaviour so that a change to the checker is visible and deliberate: if a pair flips in either direction a
test fails, and the numbers in docs/VERIFY_EVAL.md must be re-measured (python rag/verify_eval.py --grid). It does
not show that the checker is accurate. No test loads a model or reaches the network: the semantic path is tested
with a stand-in similarity function.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import sys
from pathlib import Path

import pytest

import claim_check as cc
import research_api as ra
import verify_eval as ve
from evidence import load_evidence_config

DATA = ve.load_pairs()
BY_ID = {pair["id"]: pair for pair in DATA["pairs"]}

# Measured on 2026-12-20 with the settings in evidence_config.json and no embedder (what POST /verify did before this change).
KNOWN_FALSE_REJECTS = {"P02", "P10", "P11", "P12", "P16", "P21", "P22", "P24", "P25"}
KNOWN_FALSE_PASSES = {"P15"}


def run(basis="cited_text", backstop=False, hook=None):
    return ve.run_variant(DATA, ve.variant_config(basis, backstop), hook)


def test_the_pairs_are_well_formed():
    ids = [pair["id"] for pair in DATA["pairs"]]
    assert len(ids) == len(set(ids)) and len(ids) >= 10
    assert {pair["expected"] for pair in DATA["pairs"]} == {"support", "not_support"}
    assert "not yet reviewed" in DATA["label_status"].lower()
    for pair in DATA["pairs"]:
        numbers = {source["number"] for source in DATA["cases"][pair["case"]]["sources"]}
        cited = cc.cited_numbers(pair["sentence"])
        if pair["id"] == "P09":
            assert cited == []   # no citation on purpose: such a sentence is dropped by design
        else:
            assert cited and set(cited) <= numbers, pair["id"]


def test_today_s_misses_are_exactly_the_known_ones():
    result = run()
    assert set(result["false_rejects"]) == KNOWN_FALSE_REJECTS
    assert set(result["false_passes"]) == KNOWN_FALSE_PASSES
    assert result["n"] - result["correct"] == len(KNOWN_FALSE_REJECTS) + len(KNOWN_FALSE_PASSES)


def test_the_title_only_basis_changes_one_false_pass_into_one_false_reject():
    """Measured: without the title, the unsupported 'insomnia patients' sentence (P15) is dropped, but the vague
    paraphrase P03, which only matched through the title words 'narrative review', is dropped too."""
    result = run(basis="body")
    assert set(result["false_passes"]) == set()
    assert set(result["false_rejects"]) == KNOWN_FALSE_REJECTS | {"P03"}
    assert run(basis="best_sentence")["false_passes"] == []


def test_unsupported_pairs_that_fail_a_guard_keep_their_reason():
    rows = {row["id"]: row for row in run()["rows"]}
    assert rows["P06"]["reason"] == "negation_not_in_cited_source"
    assert rows["P07"]["reason"] == "number_not_in_cited_source"
    assert rows["P09"]["reason"] == "no_citation"
    assert rows["P12"]["reason"] == "unverifiable_cross_language"


def test_every_sentence_has_a_row_with_decision_reason_and_numbers_and_no_passage_text():
    sources = DATA["cases"]["insomnia_and_verse"]["sources"]
    text = ("Sleep efficiency scores improved by over 9% [2]. Sleep efficiency scores improved by over 19% [2]. "
            "There is not enough evidence in the sources to answer this. Made up claim without a number.")
    out = ra.verify_answer(text, sources)
    rows = out["details"]
    assert [row["position"] for row in rows] == [0, 1, 2, 3]
    assert [row["decision"] for row in rows] == ["kept", "dropped", "abstain", "dropped"]
    assert rows[0]["reason"] is None and rows[0]["support"] == 1.0 and rows[0]["method"] == "lexical"
    assert rows[0]["scores"]["cited_text"] == 1.0 and rows[0]["scores"]["best_source"] == 2
    assert rows[1]["reason"] == "number_not_in_cited_source" and rows[1]["support"] is None
    assert rows[3]["reason"] == "no_citation"
    assert out["dropped"] == 2 and out["dropped_reasons"] == ["no_citation", "number_not_in_cited_source"]
    assert out["settings"] == {"support_basis": "cited_text", "semantic_backstop": False, "semantic_available": False, "nli_mode": "off",
                               "min_support": 0.6, "semantic_min_support": 0.88, "scores_are": "uncalibrated"}
    blob = json.dumps(out["details"][0]["scores"]) + json.dumps(out["settings"])
    assert "Hamilton" not in blob and "Narrative" not in blob   # numbers only, never passage text


def test_the_old_response_keys_are_unchanged():
    out = ra.verify_answer("Sleep efficiency scores improved by over 9% [2].", DATA["cases"]["insomnia_and_verse"]["sources"])
    assert {"claims", "answer", "answer_label", "dropped", "dropped_reasons", "verifier"} <= set(out)
    assert out["claims"] == [{"text": "Sleep efficiency scores improved by over 9% [2].", "sources": [2]}]


def test_an_unknown_support_basis_is_refused():
    config = copy.deepcopy(load_evidence_config())
    config["claim_check"]["support_basis"] = "vibes"
    with pytest.raises(ValueError):
        ra.verify_answer("Sleep efficiency scores improved [2].", DATA["cases"]["insomnia_and_verse"]["sources"], config=config)


# --- the semantic path, with a stand-in for the embedder ----------------------------------------------------------------

def constant(value):
    return lambda claim, texts: value


def test_backstop_off_never_calls_the_embedder_for_a_same_language_claim():
    calls = []

    def hook(claim, texts):
        calls.append(claim)
        return 1.0

    pair = BY_ID["P02"]
    out = ra.verify_answer(pair["sentence"], DATA["cases"]["insomnia_and_verse"]["sources"], semantic_support=hook,
                           config=ve.variant_config("cited_text", False))
    assert out["claims"] == [] and calls == []


def test_backstop_on_rescues_a_same_language_claim_only_above_the_threshold():
    sources = DATA["cases"]["insomnia_and_verse"]["sources"]
    sentence = BY_ID["P02"]["sentence"]
    config = ve.variant_config("cited_text", True)
    kept = ra.verify_answer(sentence, sources, semantic_support=constant(0.9), config=config)
    assert len(kept["claims"]) == 1 and kept["details"][0]["method"] == "semantic" and kept["details"][0]["support"] == 0.9
    assert kept["details"][0]["scores"]["semantic"] == 0.9 and kept["details"][0]["scores"]["cited_text"] < 0.6
    dropped = ra.verify_answer(sentence, sources, semantic_support=constant(0.87), config=config)
    assert dropped["claims"] == [] and dropped["details"][0]["reason"] == "not_supported_by_cited_source"
    assert dropped["details"][0]["method"] == "semantic" and dropped["details"][0]["support"] == 0.87


def test_backstop_on_without_an_embedder_changes_nothing():
    assert run(backstop=True)["rows"] == run(backstop=False)["rows"]


def test_the_backstop_never_overrides_a_guard():
    """Number, negation and citation guards run before the support step; a high similarity cannot rescue them."""
    config = ve.variant_config("cited_text", True)
    for pair_id, reason in (("P06", "negation_not_in_cited_source"), ("P07", "number_not_in_cited_source"), ("P09", "no_citation")):
        pair = BY_ID[pair_id]
        out = ra.verify_answer(pair["sentence"], DATA["cases"][pair["case"]]["sources"], language=pair["language"],
                               semantic_support=constant(1.0), config=config)
        assert out["claims"] == [] and out["details"][0]["reason"] == reason


def test_the_cross_language_path_keeps_its_old_behaviour():
    hindi = BY_ID["P22"]
    sources = DATA["cases"][hindi["case"]]["sources"]
    plain = ra.verify_answer(hindi["sentence"], sources, language="hi")
    assert plain["claims"] == [] and plain["dropped_reasons"] == ["unverifiable_cross_language"]
    with_hook = ra.verify_answer(hindi["sentence"], sources, language="hi", semantic_support=constant(0.9))
    assert len(with_hook["claims"]) == 1 and with_hook["details"][0]["method"] == "semantic"
    assert ra.verify_answer(hindi["sentence"], sources, language="hi", semantic_support=constant(0.5))["claims"] == []


# --- the Space route -------------------------------------------------------------------------------------------------------

class FakeEmbedderIndex:
    class embedder:   # noqa: N801 - mimics index.embedder
        @staticmethod
        def encode_symmetric(texts):
            import numpy as np

            return np.ones((len(texts), 3), dtype="float32") / (3 ** 0.5)   # every text identical: cosine 1.0


@pytest.fixture
def space(monkeypatch):
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    spec = importlib.util.spec_from_file_location("space_app_for_verify_pairs", Path(ra.__file__).resolve().parents[1] / "rag_space" / "app.py")
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    from fastapi.testclient import TestClient

    return module, TestClient(module.app)


def hindi_payload():
    pair = BY_ID["P22"]
    return {"answer": pair["sentence"], "language": "hi", "sources": DATA["cases"][pair["case"]]["sources"]}


def test_endpoint_returns_details_and_logs_decisions_without_text(space, caplog):
    module, client = space
    caplog.set_level("INFO", logger="anvesha.space")
    body = client.post("/verify", json={"answer": "Sleep efficiency scores improved by over 9% [2]. Ashwagandha raises serotonin levels in every patient [2].",
                                        "sources": DATA["cases"]["insomnia_and_verse"]["sources"]}).json()
    assert [row["decision"] for row in body["details"]] == ["kept", "dropped"] and body["settings"]["scores_are"] == "uncalibrated"
    lines = [record.getMessage() for record in caplog.records if record.name == "anvesha.space" and record.getMessage().startswith("verify ")]
    assert any("decision=dropped reason=not_supported_by_cited_source" in line for line in lines)
    assert any("kept=1 dropped=1" in line for line in lines)
    assert not any("Sleep efficiency" in line or "serotonin" in line for line in lines)


def test_endpoint_uses_the_embedder_only_when_the_switch_is_on(space, monkeypatch):
    module, client = space
    module.STATE["index"] = FakeEmbedderIndex()
    assert client.post("/verify", json=hindi_payload()).json()["claims"] == []   # switch off (default): Hindi against English is dropped
    config = copy.deepcopy(load_evidence_config())
    config["claim_check"]["semantic_in_verify_endpoint"] = True
    monkeypatch.setattr(ra.ev, "load_evidence_config", lambda *a, **k: config)
    monkeypatch.setattr(cc, "load_evidence_config", lambda *a, **k: config)
    body = client.post("/verify", json=hindi_payload()).json()
    assert len(body["claims"]) == 1 and body["details"][0]["method"] == "semantic" and body["settings"]["semantic_available"] is True


def test_the_defaults_in_the_config_are_the_original_behaviour():
    rules = load_evidence_config()["claim_check"]
    assert (rules["support_basis"], rules["semantic_backstop"], rules["semantic_in_verify_endpoint"], rules["nli_mode"]) == ("cited_text", False, False, "off")
    assert rules["min_support"] == 0.6 and rules["semantic_min_support"] == 0.88
