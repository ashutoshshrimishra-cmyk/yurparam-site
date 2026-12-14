"""A/B/C harness on SYNTHETIC questions and SYNTHETIC reviews (TEST DATA)."""

from __future__ import annotations

import csv
import io

import pytest

import eval_abc as abc

QUESTIONS = [  # TEST DATA
    {"id": "q1", "question": "TEST nidra", "language": "en", "topic": "Nidra", "expected_ids": ["PMID:11"]},
    {"id": "q2", "question": "TEST agni", "language": "hi", "topic": "Agni"},
]
SOURCE = {"number": 1, "title": "TEST trial", "pmid": "11", "study_type": "rct",
          "text": "TEST trial: extract improved sleep scores compared with placebo in adults."}


def system_a(question):
    return {"answer": "Nidra is sleep and it always cures insomnia."}


def system_b(question):
    return {"answer": "Extract improved sleep scores compared with placebo in adults [1].", "sources": [SOURCE]}


def system_c(question):
    return {**system_b(question), "classical_refs": [{"reference": "T 1.1", "canonical_reference": "T.1.1", "text": "TEST verse"}],
            "gap_candidates": [{"rule_id": "MET-4", "statement": "TEST gap"}],
            "concept_bridges": [{"classical_term": "TESTnidra", "modern_term": "TEST sleep", "label": "partial"}],
            "evidence_matrix": {"studies": [{"evidence_id": "S1", "design": "rct"}]}}


SYSTEMS = {"A": system_a, "B": system_b, "C": system_c}


def test_automatic_metrics():
    runs = abc.run_systems(QUESTIONS, SYSTEMS)
    assert len(runs) == 6
    by = {(r["question_id"], r["system"]): r["auto"] for r in runs}
    assert by[("q1", "A")]["recall_at_k"] == 0.0 and by[("q1", "B")]["recall_at_k"] == 1.0 and by[("q1", "B")]["rank"] == 1
    assert by[("q2", "C")]["recall_at_k"] is None                      # no expected IDs
    assert by[("q1", "A")]["citation_validity"]["share"] == 0.0         # uncited claims
    assert by[("q1", "B")]["citation_validity"]["share"] == 1.0


def test_export_is_blinded_and_shuffled():
    runs = abc.run_systems(QUESTIONS, SYSTEMS)
    text, key = abc.export_blinded(runs)
    rows = list(csv.DictReader(io.StringIO(text)))
    assert len(rows) == 6 and len(key) == 6 and set(key.values()) == {"A", "B", "C"}
    assert all(row["item_code"] in key for row in rows)
    assert "system" not in rows[0] and not any(name in text.split("\n")[0] for name in ("system_a", "System"))
    assert abc.export_blinded(runs)[1] == key                           # seeded, reproducible
    order = [key[row["item_code"]] for row in rows if row["question_id"] == "q1"]
    assert sorted(order) == ["A", "B", "C"]


def fill(text, key, values):
    rows = list(csv.DictReader(io.StringIO(text)))
    for row in rows:
        row.update(values[key[row["item_code"]]], reviewer="TEST", date="2026-12-14")
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=abc.REVIEW_COLUMNS)
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()


def test_scores_per_system():
    runs = abc.run_systems(QUESTIONS, SYSTEMS)
    text, key = abc.export_blinded(runs)
    values = {
        "A": {"usefulness_1_5": "2", "relevance_0_3": "1", "citations_valid_y_n_na": "n"},
        "B": {"usefulness_1_5": "4", "relevance_0_3": "2", "citations_valid_y_n_na": "y"},
        "C": {"usefulness_1_5": "5", "relevance_0_3": "3", "citations_valid_y_n_na": "y", "extraction_fields_correct": "5",
              "extraction_fields_total": "7", "mapping_agree": "1", "mapping_total": "1", "gaps_true": "1", "gaps_false": "1"},
    }
    report = abc.import_reviews(fill(text, key, values), key, runs)["systems"]
    assert report["A"]["usefulness_1_5"]["mean"] == 2 and report["C"]["usefulness_1_5"]["mean"] == 5
    assert report["B"]["citation_validity_expert"]["successes"] == 2
    assert report["C"]["extraction_accuracy"]["value"] == round(10 / 14, 4)
    assert report["C"]["mapping_agreement"]["value"] == 1.0
    assert report["C"]["gap_precision"]["value"] == 0.5 and report["C"]["false_gap_rate"]["value"] == 0.5
    assert report["A"]["gap_precision"]["value"] is None
    assert report["B"]["retrieval_recall_at_k_auto"]["mean"] == 1.0


@pytest.mark.parametrize(
    ("values", "message"),
    [({"usefulness_1_5": "9"}, "1-5"), ({"usefulness_1_5": "3", "reviewer": ""}, "reviewer"),
     ({"usefulness_1_5": "3", "extraction_fields_correct": "5", "extraction_fields_total": "2"}, "between 0")],
)
def test_bad_review_rows_score_nothing(values, message):
    runs = abc.run_systems(QUESTIONS[:1], {"A": system_a})
    text, key = abc.export_blinded(runs)
    rows = list(csv.DictReader(io.StringIO(text)))
    rows[0].update({"reviewer": "TEST", "date": "2026-12-14", **values})
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=abc.REVIEW_COLUMNS)
    writer.writeheader()
    writer.writerows(rows)
    with pytest.raises(abc.HarnessError, match=message):
        abc.import_reviews(buffer.getvalue(), key)


def test_unknown_item_code_is_refused():
    text = "item_code,usefulness_1_5,reviewer,date\nIxxxx,3,TEST,2026-12-14\n"
    with pytest.raises(abc.HarnessError, match="unknown item_code"):
        abc.import_reviews(text, {"Iabc": "A"})


def test_cli_refuses_expert_files_inside_repo(tmp_path):
    inside = abc.er.REPO_ROOT / "docs" / "reviews_round1.csv"
    assert abc.main(["score", "--reviews", str(inside), "--key", str(tmp_path / "k.json")]) == 2


def test_system_adapters_split_b_and_c():
    full = system_c("q")
    b = abc.system_b(lambda q: full)("q")
    c = abc.system_c(lambda q: full, summarise=lambda q, r: "TEST summary [1].")("q")
    a = abc.system_a(lambda q: "TEST model answer")("q")
    assert set(b) == set(abc.B_FIELDS) and "gap_candidates" not in b
    assert c["answer"] == "TEST summary [1]." and c["gap_candidates"]
    assert a == {"answer": "TEST model answer"}



def test_template_header_matches_harness():
    header = (abc.er.REPO_ROOT / "docs" / "expert_abc_review_template.csv").read_text(encoding="utf-8").splitlines()[0]
    assert header.split(",") == abc.REVIEW_COLUMNS
