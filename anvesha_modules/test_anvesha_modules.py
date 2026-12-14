"""Tests for the four ANVESHA drop-in modules. Synthetic data only: these check
that the code behaves as designed, not that any model is accurate."""

import csv
import json
import subprocess
import sys

import mapping_guard as mg
import option_shuffle_test as ost
import reviewer_agreement as ra


class FakeNLI:
    available = True

    def __init__(self, c, e, n):
        self.p = {"contradiction": c, "entailment": e, "neutral": n}

    def score(self, premise, hypothesis):
        return self.p


CLAIM = "early rising improves attention"
ON_TOPIC = "early rising improves attention and memory in students"   # lexical: supports
OFF_TOPIC = "cardiac output in rats under anaesthesia"                # lexical: does_not_support
SUPPORT = FakeNLI(0.05, 0.90, 0.05)
CONTRA = FakeNLI(0.90, 0.05, 0.05)
NEUTRAL = FakeNLI(0.10, 0.10, 0.80)


def test_guard_without_nli_is_not_evaluated():
    r = mg.guard(CLAIM, ON_TOPIC)
    assert r["guard_status"] == "not_evaluated" and r["final_guard"] is None


def test_guard_both_support_passes():
    assert mg.guard(CLAIM, ON_TOPIC, nli=SUPPORT)["final_guard"] == "pass"


def test_guard_both_against_fails():
    r = mg.guard(CLAIM, OFF_TOPIC, nli=CONTRA)
    assert r["final_guard"] == "fail" and r["guard_status"] == "agreement_against"


def test_guard_lexical_against_but_nli_supports_is_unclear():
    # this case wrongly returned "pass" in the first version
    r = mg.guard(CLAIM, OFF_TOPIC, nli=SUPPORT)
    assert r["final_guard"] == "unclear" and r["guard_status"] == "disagreement"


def test_guard_lexical_supports_but_nli_contradicts_is_unclear():
    r = mg.guard(CLAIM, ON_TOPIC, nli=CONTRA)
    assert r["final_guard"] == "unclear" and r["guard_status"] == "disagreement"


def test_guard_neutral_nli_is_unclear():
    assert mg.guard(CLAIM, ON_TOPIC, nli=NEUTRAL)["final_guard"] == "unclear"


def test_guard_empty_claim_does_not_crash():
    assert mg.guard("", ON_TOPIC, nli=SUPPORT)["final_guard"] in {"unclear", "fail", "pass"}


def test_shuffle_stable_backend_never_flips():
    items = [{"id": str(i), "question": "q", "options": ["a", "b [correct]", "c", "d"]} for i in range(10)]
    assert ost.run(items, ost.stable_answer)["flip_rate"] == 0.0


def test_shuffle_positional_backend_flips():
    items = [{"id": str(i), "question": "q", "options": ["a", "b", "c", "d"]} for i in range(20)]
    assert ost.run(items, ost.positional_answer, seeds=5)["flip_rate"] > 0.8


def test_shuffle_rejects_duplicate_options():
    try:
        ost.run([{"id": "1", "question": "q", "options": ["a", "a"]}], ost.stable_answer)
    except ValueError:
        return
    raise AssertionError("duplicate options were accepted")


def test_kappa_known_values():
    assert ra.cohens_kappa(list("yyyny"), list("yyyyy")) == 0.0  # agreement no better than chance
    a = ["y", "y", "n", "n", "y"]
    b = ["y", "y", "n", "y", "y"]
    assert round(ra.cohens_kappa(a, b), 4) == 0.5455  # by hand: po 0.8, pe 0.56, (0.8-0.56)/0.44
    assert ra.cohens_kappa(["y", "n", "y"], ["y", "n", "y"]) == 1.0


def test_kappa_undefined_when_single_label():
    assert ra.cohens_kappa(["y", "y"], ["y", "y"]) is None


def _write_csv(path, rows, fields):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def test_reviewer_script_cannot_compute_without_second_labels(tmp_path):
    src, out = tmp_path / "r.csv", tmp_path / "r2.csv"
    _write_csv(src, [{"term": "t", "decision": "y", "reviewer": "Dr X"}], ["term", "decision", "reviewer"])
    res = subprocess.run([sys.executable, "reviewer_agreement.py", str(src), "--out", str(out)],
                         capture_output=True, text=True, cwd=".")
    assert "cannot_compute_yet" in res.stdout
    header = out.read_text(encoding="utf-8").splitlines()[0]
    assert header == "term,decision,reviewer,second_decision,second_reviewer,second_date"


def test_reviewer_script_uses_label_column_not_name_column(tmp_path):
    src = tmp_path / "r.csv"
    rows = [{"decision": "y", "reviewer": "Dr A", "second_decision": "y"},
            {"decision": "n", "reviewer": "Dr A", "second_decision": "y"}]
    _write_csv(src, rows, ["decision", "reviewer", "second_decision"])
    res = subprocess.run([sys.executable, "reviewer_agreement.py", str(src)],
                         capture_output=True, text=True, cwd=".")
    assert "'n_labelled_pairs': 2" in res.stdout and "'percent_agreement': 0.5" in res.stdout
