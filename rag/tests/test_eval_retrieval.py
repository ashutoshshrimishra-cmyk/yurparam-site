"""Retrieval evaluation metrics on SYNTHETIC gold questions (TEST DATA, not the owner's gold set)."""

from __future__ import annotations

import json

import pytest

import eval_retrieval as er

GOLD = [  # TEST DATA
    {"id": "s1", "question": "TEST waking early", "expected_ids": ["Ca.1.1.3"], "answerable": True, "language": "en", "split": "dev"},
    {"id": "s2", "question": "TEST sleep trial", "expected_ids": ["PMID:111"], "answerable": True, "language": "en", "split": "dev"},
    {"id": "s3", "question": "TEST agni prose", "expected_ids": ["Ca.1.2.*"], "answerable": True, "language": "hi", "split": "dev"},
    {"id": "s4", "question": "TEST unknown topic", "expected_ids": [], "answerable": False, "language": "en", "split": "dev"},
    {"id": "s5", "question": "TEST missed", "expected_ids": ["Ca.9.9.9", "PMID:999"], "answerable": True, "language": "hi", "split": "dev"},
    {"id": "t1", "question": "TEST held out", "expected_ids": ["PMID:111"], "answerable": True, "language": "en", "split": "test"},
]


def classical(ref):
    return {"chunk_id": f"c-{ref}", "reference": {"canonical_reference": ref, "internal_reference": ref}}


def paper(pmid):
    return {"chunk_id": f"m-{pmid}", "record_id": f"paper_{pmid}", "citation": {"pmid": pmid}}


RESULTS = {
    "TEST waking early": {"classical": [classical("Ca.1.1.3"), classical("Ca.1.1.4")], "modern": [paper("222")]},
    "TEST sleep trial": {"classical": [classical("Ca.1.1.7")], "modern": [paper("333"), paper("444"), paper("111")]},
    "TEST agni prose": {"classical": [classical("Ah.1.1.001"), classical("Ca.1.2.5")], "modern": []},
    "TEST unknown topic": {"classical": [], "modern": []},
    "TEST missed": {"classical": [classical("Ca.1.1.1")], "modern": [paper("999")]},
    "TEST held out": {"classical": [], "modern": [paper("111")]},
}


def search(question, k):
    return {name: hits[:k] for name, hits in RESULTS[question].items()}


def test_metrics_on_dev():
    report = er.evaluate(GOLD, search, k=3)
    overall = report["overall"]
    assert overall["n"] == 5 and overall["n_answerable"] == 4
    assert overall["hit@1"]["successes"] == 2          # s1 (classical rank 1), s5 (modern rank 1)
    assert overall["hit@3"]["successes"] == 4          # s2 at modern rank 3, s3 at classical rank 2
    assert overall["mrr"] == round((1 + 1 / 3 + 1 / 2 + 1) / 4, 4)
    assert overall["recall@k"] == round((1 + 1 + 1 + 0.5) / 4, 4)   # s5 found 1 of 2 expected IDs
    assert overall["abstention_accuracy"]["successes"] == 5
    assert report["by_language"]["hi"]["n"] == 2
    assert report["by_collection"]["modern"]["hit@1"]["successes"] == 1


def test_k_limits_the_ranking():
    assert er.evaluate(GOLD, search, k=2)["overall"]["hit@3"]["successes"] == 3   # s2's paper is at rank 3


def test_test_split_needs_explicit_permission():
    with pytest.raises(er.EvalError, match="final report"):
        er.evaluate(GOLD, search, split="test")
    assert er.evaluate(GOLD, search, split="test", allow_test=True)["overall"]["n"] == 1


def test_tuning_refuses_test_split():
    with pytest.raises(er.EvalError, match="dev split only"):
        er.sweep_abstain_threshold(GOLD, search, lambda r: 1.0, [0.5], split="test")
    table = er.sweep_abstain_threshold(GOLD, search, lambda r: float(any(r.values())), [0.5])
    assert table[0]["successes"] == 5 and table[0]["n"] == 5


def test_wilson_interval():
    assert er.wilson(0, 0) is None
    low, high = er.wilson(8, 10)
    assert 0.49 < low < 0.5 and 0.94 < high < 0.95
    assert er.wilson(10, 10)[1] == 1.0


def test_fixed_split_is_stable_and_explicit_split_wins():
    item = {"id": "q-stable", "question": "x", "expected_ids": [], "answerable": False}
    assert er.fixed_split(item) == er.fixed_split(dict(item))
    assert er.fixed_split({**item, "split": "test"}) == "test"
    shares = [er.fixed_split({"id": f"q{i}"}) for i in range(1000)]
    assert 250 < shares.count("test") < 350


def test_gold_validation(tmp_path):
    bad = [{"id": "a", "question": "q", "expected_ids": [], "answerable": True}]
    path = tmp_path / "gold.json"
    path.write_text(json.dumps(bad))
    with pytest.raises(er.EvalError, match="no expected_ids"):
        er.read_gold(path)
    path.write_text("\n".join(json.dumps(item) for item in GOLD))
    assert len(er.read_gold(path)) == 6


def test_cli_refuses_real_gold_inside_repo(tmp_path):
    inside = er.REPO_ROOT / "rag" / "tests" / "my_gold.jsonl"
    assert er.main(["--gold", str(inside), "--index-dir", str(tmp_path)]) == 2
    assert er.inside_repo(inside) and not er.inside_repo(tmp_path / "x.jsonl")


def test_doi_and_prefix_matching():
    ids = er.hit_ids({"citation": {"doi": "10.1000/ABC", "pmid": "5"}, "reference": {"canonical_reference": "Ca.1.2.5"}})
    assert er.matches(ids, "10.1000/abc") and er.matches(ids, "doi:10.1000/ABC") and er.matches(ids, "5")
    assert er.matches(ids, "Ca.1.2.*") and not er.matches(ids, "Ca.1.3.*")
