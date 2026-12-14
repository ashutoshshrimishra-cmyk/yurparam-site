"""Tests for the four ANVESHA drop-in modules. Synthetic data only: these check
that the code behaves as designed, not that any model is accurate."""

import csv
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import mapping_guard as mg
import option_shuffle_test as ost
import reviewer_agreement as ra
import second_review_sample as srs

HERE = Path(__file__).resolve().parent          # scripts are found from here, whatever the cwd
REVIEWER_SCRIPT = str(HERE / "reviewer_agreement.py")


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
    res = subprocess.run([sys.executable, REVIEWER_SCRIPT, str(src), "--out", str(out)],
                         capture_output=True, text=True)
    assert "cannot_compute_yet" in res.stdout
    header = out.read_text(encoding="utf-8").splitlines()[0]
    assert header == "term,decision,reviewer,second_decision,second_reviewer,second_date"


def test_reviewer_script_uses_label_column_not_name_column(tmp_path):
    src = tmp_path / "r.csv"
    rows = [{"decision": "y", "reviewer": "Dr A", "second_decision": "y"},
            {"decision": "n", "reviewer": "Dr A", "second_decision": "y"}]
    _write_csv(src, rows, ["decision", "reviewer", "second_decision"])
    res = subprocess.run([sys.executable, REVIEWER_SCRIPT, str(src)],
                         capture_output=True, text=True)
    assert "'n_labelled_pairs': 2" in res.stdout and "'percent_agreement': 0.5" in res.stdout


# --- Revision 2 (owner review, 2026-12-15): one or more tests per fix ----------------------------

ROOT = HERE.parent
FOUR = ["a", "b", "c", "d"]


# Fix 1: per-item seeds, never the original order, no repeated permutation per item
def test_fix1_items_get_their_own_permutations():
    perms = {i: [tuple(p) for _, p, _ in ost.item_permutations(FOUR, str(i), 5, 20261215)] for i in range(10)}
    assert len({tuple(v) for v in perms.values()}) > 1          # not the same shuffle for every item


def test_fix1_never_original_order_and_no_repeats():
    for i in range(50):
        used = [tuple(p) for _, p, _ in ost.item_permutations(FOUR, f"item{i}", 5, 20261215)]
        assert len(used) == 5 and len(set(used)) == 5 and tuple(FOUR) not in used
    two = [{"id": "x", "question": "q", "options": ["a", "b"]}]
    report = ost.run(two, ost.positional_answer, seeds=5)
    assert report["per_item_permutations_used"] == {"x": 1}     # 2 options: only one non-original order
    assert report["per_item_flips_out_of_seeds"] == {"x": 1} and report["mean_flip_fraction"] == 1.0


def test_fix1_seed_is_stable_across_python_processes():
    code = ("import option_shuffle_test as o; "
            "print([p for _, p, _ in o.item_permutations(list('abcd'), 'q7', 5, 20261215)])")
    outs = {subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=str(HERE),
                           env={**os.environ, "PYTHONHASHSEED": seed}).stdout for seed in ("1", "2")}
    assert len(outs) == 1 and outs.pop().startswith("[[")


def test_fix1_single_option_item_is_rejected():
    with pytest.raises(ValueError, match="at least 2 options"):
        ost.run([{"id": "1", "question": "q", "options": ["a"]}], ost.stable_answer)


# Fix 2: seeds < 1 is refused with a clear message
def test_fix2_zero_seeds_rejected_in_run_and_cli(tmp_path):
    items = [{"id": "1", "question": "q", "options": FOUR}]
    with pytest.raises(ValueError, match="seeds must be an integer of at least 1"):
        ost.run(items, ost.stable_answer, seeds=0)
    src = tmp_path / "items.jsonl"
    src.write_text('{"id": "1", "question": "q", "options": ["a", "b"]}\n', encoding="utf-8")
    res = subprocess.run([sys.executable, str(HERE / "option_shuffle_test.py"), str(src), "--seeds", "0"],
                         capture_output=True, text=True)
    assert res.returncode == 2 and "--seeds must be at least 1 (got 0)" in res.stderr


# Fix 3: the scripts are found from __file__, so any working directory works
def test_fix3_reviewer_script_runs_from_any_cwd(tmp_path):
    src = tmp_path / "r.csv"
    _write_csv(src, [{"decision": "y", "second_decision": "y"}], ["decision", "second_decision"])
    for cwd in (tmp_path, ROOT, HERE):
        res = subprocess.run([sys.executable, REVIEWER_SCRIPT, str(src)], capture_output=True, text=True, cwd=str(cwd))
        assert res.returncode == 0 and "'n_labelled_pairs': 1" in res.stdout


# Fix 4: ruff clean with the repository config; zip() is strict
def test_fix4_ruff_clean_on_this_folder():
    res = subprocess.run([sys.executable, "-m", "ruff", "check", "--config", str(ROOT / "rag" / "ruff.toml"), str(HERE)],
                         capture_output=True, text=True)
    if res.returncode != 0 and "No module named ruff" in res.stderr:
        pytest.skip("ruff is not installed in this environment")
    assert res.returncode == 0, res.stdout


def test_fix4_nli_output_length_mismatch_is_an_error():
    import numpy as np

    class Session:
        def run(self, _outputs, _feed):
            return [np.array([[0.1, 0.9]])]          # 2 logits for 3 labels

    nli = object.__new__(mg.OnnxNLI)
    nli.np, nli.session, nli.max_length, nli.input_names = np, Session(), 8, {"input_ids"}
    nli.labels = ["contradiction", "entailment", "neutral"]
    nli.tokenizer = lambda *a, **k: {"input_ids": np.array([[1, 2]])}
    with pytest.raises(ValueError):
        nli.score("premise", "hypothesis")


# Fix 5: NLI label order from config.json; refuse models without the three labels
def _config(tmp_path, id2label):
    (tmp_path / "config.json").write_text(json.dumps({"id2label": id2label}), encoding="utf-8")
    return tmp_path


def test_fix5_label_order_is_read_from_config(tmp_path):
    cross = _config(tmp_path, {"0": "contradiction", "1": "entailment", "2": "neutral"})
    assert mg.labels_from_config(cross) == ["contradiction", "entailment", "neutral"]
    (tmp_path / "m2").mkdir()
    mnli = _config(tmp_path / "m2", {"0": "CONTRADICTION", "1": "NEUTRAL", "2": "ENTAILMENT"})
    assert mg.labels_from_config(mnli) == ["contradiction", "neutral", "entailment"]


@pytest.mark.parametrize("id2label", [{"0": "LABEL_0", "1": "LABEL_1", "2": "LABEL_2"},
                                      {"0": "contradiction", "1": "entailment"},
                                      {"0": "contradiction", "2": "entailment", "3": "neutral"},
                                      None])
def test_fix5_refuses_unusable_label_configs(tmp_path, id2label):
    if id2label is not None:
        _config(tmp_path, id2label)
    with pytest.raises(ValueError):
        mg.labels_from_config(tmp_path)
    with pytest.raises(ValueError):                    # refused before onnxruntime is even imported
        mg.OnnxNLI(str(tmp_path))


# Fix 6: second-review sample with control (decoy) items
def _entry(term, target, concept, group, status="proposed", source="test_src"):
    return {"id": f"lex_{term}_{target}", "term": term, "target_term": target, "concept_id": concept, "relation": "approximate",
            "status": status, "source_id": source, "category": "term", "note": f"row_status:added; group:{group}; row:{term}"}


ENTRIES = (
    [_entry("Testa", f"alpha{i}", "c:testa", "G1") for i in range(6)]
    + [_entry("Testb", f"beta{i}", "c:testb", "G2") for i in range(6)]
    + [_entry("Testc", f"gamma{i}", "c:testc", "G3", status="approved") for i in range(6)]
    + [_entry("Testa", "shared", "c:testa", "G1"), _entry("Testb", "shared", "c:testb", "G2")]
    + [_entry("Otherplant", "beta0", "c:plant", None, source="other_src")]
)


def test_fix6_sample_mixes_proposed_rows_and_about_20_percent_decoys():
    rows, key = srs.build_sample(ENTRIES, "test_src", 0.2, seed=7)
    real = [k for k in key if k["kind"] == "real"]
    decoys = [k for k in key if k["kind"] == "decoy"]
    assert len(real) == 14 and len(decoys) == round(14 * 0.2 / 0.8) == 4
    existing = {(e["term"].casefold(), e["target_term"].casefold()) for e in ENTRIES}
    concept_of = {}
    for e in ENTRIES:
        concept_of.setdefault(e["target_term"], set()).add(e["concept_id"])
    for d in decoys:
        assert (d["term"].casefold(), d["target_term"].casefold()) not in existing
        assert d["term"] in {"Testa", "Testb"}                               # terms that also appear as real rows
        own = {"Testa": "c:testa", "Testb": "c:testb"}[d["term"]]
        assert own not in concept_of[d["target_term"]] and d["target_term"] != "shared"


def test_fix6_csv_does_not_reveal_decoys_and_key_is_separate(tmp_path):
    rows, _ = srs.build_sample(ENTRIES, "test_src", 0.2, seed=7)
    assert all(r["note"] == "" and r["relation"] == "approximate" for r in rows)
    assert all(set(r) == set(srs.COLUMNS) and r["sample_id"].startswith("s") for r in rows)
    review = tmp_path / "review"
    with pytest.raises(ValueError, match="same folder"):
        srs.check_key_path(review / "key.json", review / "sample.csv")
    with pytest.raises(ValueError, match="outside the repository"):
        srs.check_key_path(ROOT / "data" / "key.json", review / "sample.csv")
    srs.check_key_path(tmp_path / "private" / "key.json", review / "sample.csv")
    assert "control items" in srs.INSTRUCTIONS and "not disclosed" in srs.INSTRUCTIONS


def test_fix6_build_and_score_count_accepted_decoys_without_touching_the_lexicon(tmp_path):
    lex = tmp_path / "lex"
    lex.mkdir()
    (lex / "lexicon.jsonl").write_text("".join(json.dumps(e) + "\n" for e in ENTRIES), encoding="utf-8")
    before = (lex / "lexicon.jsonl").read_bytes()
    sample, key_path = tmp_path / "review" / "sample.csv", tmp_path / "private" / "key.json"
    script = str(HERE / "second_review_sample.py")
    res = subprocess.run([sys.executable, script, "build", "--lexicon", str(lex), "--source-id", "test_src",
                          "--out-csv", str(sample), "--key", str(key_path), "--seed", "7"], capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    assert (lex / "lexicon.jsonl").read_bytes() == before and oct(key_path.stat().st_mode)[-3:] == "600"
    assert (tmp_path / "review" / "sample_INSTRUCTIONS.txt").is_file()
    key = srs.load_key(key_path)
    decoy_ids = {k["sample_id"] for k in key["items"] if k["kind"] == "decoy"}
    with open(sample, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    accepted = sorted(decoy_ids)[:1]
    for row in rows:      # synthetic reviewer: says y to everything except all decoys but one
        row.update(decision="n" if row["sample_id"] in decoy_ids and row["sample_id"] not in accepted else "y",
                   reviewer="TEST R1", date="2026-12-15")
    _write_csv(sample, rows, srs.COLUMNS)
    clean = tmp_path / "review" / "real_rows.csv"
    res = subprocess.run([sys.executable, script, "score", "--csv", str(sample), "--key", str(key_path), "--clean-out", str(clean)],
                         capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    result = json.loads(res.stdout)["decoy_results"]["decision"]
    assert result == {"reviewers": ["TEST R1"], "decoys": 4, "accepted_y": 1, "partial": 0, "rejected_n": 3, "blank": 0}
    with open(clean, newline="", encoding="utf-8") as f:
        kept = list(csv.DictReader(f))
    assert len(kept) == 14 and "sample_id" not in kept[0] and all(r["entry_id"] for r in kept)
    assert (lex / "lexicon.jsonl").read_bytes() == before


def test_fix6_score_refuses_rows_that_do_not_match_the_key():
    rows, key_items = srs.build_sample(ENTRIES, "test_src", 0.2, seed=7)
    key = {"items": key_items, "n_decoys": 4}
    with pytest.raises(ValueError, match="do not match the key"):
        srs.score(rows[:-1], key)


def test_fix6_replace_swaps_only_chosen_decoys_and_reissues_ids():
    rows, key_items = srs.build_sample(ENTRIES, "test_src", 0.2, seed=7)
    key = {"source_id": "test_src", "category": "term", "n_decoys": 4, "items": key_items}
    decoys = [k for k in key_items if k["kind"] == "decoy"]
    target = decoys[0]
    new_rows, new_items, new, gone = srs.replace_decoys(ENTRIES, key, [target["sample_id"]], seed=99)
    pairs = {(k["term"], k["target_term"]) for k in new_items if k["kind"] == "decoy"}
    assert gone == [(target["term"], target["target_term"])] and (target["term"], target["target_term"]) not in pairs
    assert len(new) == 1 and len(pairs) == 4
    assert {(d["term"], d["target_term"]) for d in decoys[1:]} <= pairs            # the other decoys stay
    assert {k["entry_id"] for k in new_items if k["kind"] == "real"} == {k["entry_id"] for k in key_items if k["kind"] == "real"}
    assert not ({r["sample_id"] for r in new_rows} & {r["sample_id"] for r in rows})   # ids cannot be matched across files
    existing = {(e["term"].casefold(), e["target_term"].casefold()) for e in ENTRIES}
    assert all((t.casefold(), k.casefold()) not in existing for t, k in new)
    with pytest.raises(ValueError, match="not decoys"):
        srs.replace_decoys(ENTRIES, key, [next(k["sample_id"] for k in key_items if k["kind"] == "real")], seed=1)
