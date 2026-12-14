"""Evidence matrix and 6-category gap rules. ALL DATA IS SYNTHETIC TEST DATA."""

from __future__ import annotations

import gap_engine as ge
import study_extraction as se

COVERAGE = {"databases": ["TEST db"], "query": "q", "date": "2026-12-14", "number_screened": 5, "number_included": 3}


def study(text, pub_type="Journal Article", number=1, content_source="europe_pmc_oa_fulltext_xml"):
    record = {"record_id": f"r{number}", "text": text,
              "citation": {"pmid": str(number), "publication_type": pub_type, "content_source": content_source}}
    return {**se.extract_study(record), "number": number}


RAT = study("Thirty rats received TEST herb extract. Serum catalase levels increased significantly.", number=1)
NULL = study("Forty adults received TEST herb or placebo. There was no significant difference in sleep scores.", number=2)
EFFECT = study("Forty-two adults received TEST herb or placebo. Sleep scores improved significantly.", number=3,
               pub_type="Randomized Controlled Trial")
VAGUE = study("This paper discusses TEST herb.", number=4, content_source="abstract_metadata")


def rule_ids(gaps):
    return {g["rule_id"] for g in gaps}


def test_matrix_rows_come_from_extracted_fields():
    matrix = ge.evidence_matrix([RAT, NULL], [{"work": "TESTWORK", "reference": "T 1.1"}])
    first = matrix["studies"][0]
    assert first == {**first, "evidence_id": "S1", "population_n": 30, "population_group": "rats", "result_direction": "effect"}
    assert matrix["studies"][1]["result_direction"] == "null"
    assert matrix["classical"] == [{"evidence_id": "C1", "work": "TESTWORK", "reference": "T 1.1"}]


def test_every_gap_is_a_candidate_with_coverage():
    gaps = ge.run_rules("TEST herb sleep", ge.evidence_matrix([RAT, NULL, EFFECT, VAGUE], []), COVERAGE)
    assert gaps and all(g["status"] == "candidate" and g["coverage"] == COVERAGE and g["expert"] is None for g in gaps)
    assert {g["category"] for g in gaps} <= set(ge.CATEGORIES)
    assert all(g["statement"] == ge.load_config()["rules"][g["rule_id"]]["statement"] for g in gaps)


def test_conflicting_directions_and_population_rules():
    gaps = ge.run_rules("TEST herb sleep", ge.evidence_matrix([NULL, EFFECT], []), COVERAGE)
    assert "CON-1" in rule_ids(gaps)
    con = next(g for g in gaps if g["rule_id"] == "CON-1")
    assert con["evidence_ids"] == ["S2", "S3"]
    assert "MET-1" not in rule_ids(gaps)                 # S3 is an RCT
    assert "MET-4" in rule_ids(gaps)                     # 40 and 42 participants, both under 50
    animal = ge.run_rules("TEST herb", ge.evidence_matrix([RAT], []), COVERAGE)
    assert {"POP-2", "OUT-1", "MET-1", "MET-3"} <= rule_ids(animal)
    surrogate = study("Thirty rats received TEST herb. Outcomes were measured using serum catalase levels. Levels increased.", number=5)
    assert "OUT-2" in rule_ids(ge.run_rules("TEST herb", ge.evidence_matrix([surrogate], []), COVERAGE))


def test_missing_fields_rules():
    gaps = ge.run_rules("TEST herb", ge.evidence_matrix([VAGUE], []), COVERAGE)
    assert {"POP-1", "INT-1", "OUT-1", "MET-1", "MET-2", "MET-3"} <= rule_ids(gaps)


def test_conceptual_rules():
    classical = [{"work": "TESTWORK", "reference": "T 1.1"}]
    gaps = ge.run_rules("nidra", ge.evidence_matrix([NULL], classical), COVERAGE)
    assert "CO-1" in rule_ids(gaps)                      # classical passage, no study names "nidra"
    assert "CO-2" in rule_ids(ge.run_rules("TEST herb", ge.evidence_matrix([NULL], []), COVERAGE))
    withheld = {**COVERAGE, "classical_withheld": 3}
    assert "CO-2" not in rule_ids(ge.run_rules("TEST herb", ge.evidence_matrix([NULL], []), withheld))


def test_no_studies_no_study_rules():
    assert ge.run_rules("TEST", ge.evidence_matrix([], []), COVERAGE) == []


def test_only_expert_flags_change_status():
    gaps = ge.run_rules("TEST herb", ge.evidence_matrix([VAGUE], []), COVERAGE)
    reviews = [{"question": "TEST herb", "rule_id": "MET-1", "decision": "confirmed", "reviewer": "TEST", "date": "2026-12-14"},
               {"question": "TEST herb", "rule_id": "POP-1", "decision": "rejected", "reviewer": "TEST", "date": "2026-12-14"},
               {"question": "TEST herb", "rule_id": "INT-1", "decision": "confirmed", "reviewer": "", "date": "2026-12-14"},
               {"question": "other question", "rule_id": "OUT-1", "decision": "confirmed", "reviewer": "TEST", "date": "x"}]
    status = {g["rule_id"]: g["status"] for g in ge.apply_expert_flags(gaps, reviews, "TEST herb")}
    assert status["MET-1"] == "expert_confirmed" and status["POP-1"] == "expert_rejected"
    assert status["INT-1"] == "candidate" and status["OUT-1"] == "candidate"
    assert "verified" not in set(status.values())
