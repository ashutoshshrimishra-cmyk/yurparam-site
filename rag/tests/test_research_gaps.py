"""Evidence landscape, gap candidates, directions and confidence on synthetic snapshots. No network."""

from __future__ import annotations

import json

import literature_search as ls
import literature_vocab as lv
import research_gaps as rg

CFG = ls.load_config()
STOP = CFG["relevance"]["context_stopwords"]
SECRET = "UNIQUE-ABSTRACT-SENTENCE-7731"


def plan(question: str = "Nasya"):
    return lv.build_plan(question, lv.Vocabulary.builtin(), STOP, CFG["guard_words"])


def record(i: int, *, design="design_not_stated", population="human", category="direct", abstract=None, year=2020, **extra):
    return {
        "id": f"L{i:04d}", "title": f"Nasya study {i}", "year": year, "journal": "J", "doi": None, "pmid": None, "url": None,
        "sources": ["PubMed"], "category": category, "design": design, "design_basis": "title", "population": population,
        "population_basis": "mesh", "context_match": True, "match_in": "title", "matched_terms": ["Nasya"], "mesh": [],
        "abstract": abstract if abstract is not None else f"Participants were treated. {SECRET}", "relevance": 0.8, "formulations": [], **extra,
    }


def snapshot(records, *, adequate=True, question="Nasya", databases=None):
    return {
        "question": question, "pending": False, "plan": plan(question), "records": records,
        "databases": databases or [], "runs": [],
        "counts": {"retrieved": len(records), "unique": len(records), "relevant": len(records), "not_relevant": 0, "core": len(records)},
        "coverage": {"status": "adequate" if adequate else "limited", "gap_analysis_enabled": adequate,
                     "gap_withheld_note": None if adequate else CFG["coverage"]["gap_withheld"]},
        "semantic": {"used": False, "name": None},
    }


def cards(analysis):
    return {c["id"]: c for c in analysis["opportunity_cards"]}


def many(n, **kw):
    return [record(i, **kw) for i in range(n)]


# ---- gating ---------------------------------------------------------------------------------------------


def test_nothing_is_inferred_when_coverage_is_not_adequate():
    out = rg.analyse(snapshot(many(20, design="case_report"), adequate=False), CFG)
    assert out["enabled"] is False
    assert out["gaps"] == [] and out["future_directions"] == [] and out["opportunity_cards"] == []
    assert out["withheld_note"] == CFG["coverage"]["gap_withheld"]
    assert [c["status"] for c in out["categories"]] == ["withheld"] * 6
    assert out["evidence_confidence"]["overall"]["level"] == "insufficient"
    assert out["evidence_landscape"]["records_core"] == 20           # the descriptive landscape is still returned
    states = {w["id"]: w["state"] for w in out["workflow"]}
    assert states["gaps"] == "blocked" and states["directions"] == "blocked"


def test_too_few_core_records_also_withholds_gaps():
    out = rg.analyse(snapshot(many(CFG["gaps"]["min_core_records"] - 1)), CFG)
    assert out["enabled"] is False and "core records" in out["withheld_note"]


def test_all_six_categories_are_always_listed():
    out = rg.analyse(snapshot(many(12)), CFG)
    assert [c["id"] for c in out["categories"]] == list(rg.CATEGORY_ORDER)
    assert {c["status_text"] for c in out["categories"]} <= set(CFG["gaps"]["status_text"].values())


# ---- rules ------------------------------------------------------------------------------------------------


def test_few_randomised_trials_is_a_candidate_with_linked_records():
    records = many(1, design="rct") + many(11, design="case_report")
    for i, r in enumerate(records):
        r["id"] = f"L{i:04d}"
    out = rg.analyse(snapshot(records), CFG)
    card = cards(out)["rct_few"]
    assert card["category"] == "methodological" and card["evidence"]["matching"] == 1 and card["evidence"]["assessed"] == 12
    ids = {r["id"] for r in records}
    assert card["evidence"]["supporting_count"] > 0
    assert {s["id"] for s in card["evidence"]["supporting"]} <= ids          # every supporting record was retrieved
    assert "uncalibrated" in card["evidence"]["basis"]


def test_enough_randomised_trials_is_checked_with_no_candidate():
    records = many(5, design="rct") + many(5, design="case_report")
    for i, r in enumerate(records):
        r["id"] = f"L{i:04d}"
    out = rg.analyse(snapshot(records), CFG)
    method = next(c for c in out["categories"] if c["id"] == "methodological")
    assert "rct_few" not in cards(out)
    assert next(k for k in method["checks"] if k["rule"] == "rct_few")["status"] == "checked_none"


def test_too_few_records_with_a_stated_design_is_not_assessable_and_not_a_gap():
    out = rg.analyse(snapshot(many(12)), CFG)        # no record states a design
    method = next(c for c in out["categories"] if c["id"] == "methodological")
    assert method["status"] == "not_assessable"
    assert "rct_few" not in cards(out) and "no_synthesis" not in cards(out)


def test_missing_information_is_a_reporting_note_never_a_gap():
    out = rg.analyse(snapshot(many(12, population="not_determined", abstract="")), CFG)
    kinds = {n["id"] for n in out["reporting_notes"]}
    assert {"study_type", "population", "abstract"} <= kinds
    assert all(n["label"] == CFG["gaps"]["reporting_note_label"] for n in out["reporting_notes"] if n["id"] in ("study_type", "population", "abstract"))
    assert not any(c["id"] in ("animal_dominant", "pediatric_few") for c in out["opportunity_cards"])


def test_animal_dominant_candidate_needs_enough_records_with_a_population():
    records = many(2, population="human") + many(8, population="animal_or_lab")
    for i, r in enumerate(records):
        r["id"] = f"L{i:04d}"
    assert "animal_dominant" in cards(rg.analyse(snapshot(records), CFG))
    few = many(3, population="animal_or_lab") + many(9, population="not_determined")
    for i, r in enumerate(few):
        r["id"] = f"L{i:04d}"
    out = rg.analyse(snapshot(few), CFG)
    assert "animal_dominant" not in cards(out)


def test_no_synthesis_candidate_and_checked_when_one_exists():
    base = many(6, design="rct") + many(4, design="case_report")
    for i, r in enumerate(base):
        r["id"] = f"L{i:04d}"
    assert "no_synthesis" in cards(rg.analyse(snapshot(base), CFG))
    with_review = base + [record(99, design="systematic_review")]
    assert "no_synthesis" not in cards(rg.analyse(snapshot(with_review), CFG))


def test_concept_mapping_gap_uses_the_proposed_label_and_related_records():
    records = many(10) + [record(100 + i, category="related_contemporary") for i in range(4)]
    out = rg.analyse(snapshot(records), CFG)
    card = cards(out)["concept_mapping_partial"]
    assert card["category"] == "conceptual_operational"
    assert "pending expert review" in card["evidence"]["basis"]
    assert card["evidence"]["supporting_count"] == 4


def test_mixed_findings_needs_both_kinds_of_wording():
    trials = ([record(i, design="rct", abstract="Pain was significantly reduced.") for i in range(4)]
              + [record(10 + i, design="rct", abstract="There was no significant difference between groups.") for i in range(3)])
    out = rg.analyse(snapshot(trials + many(5, design="case_report")), CFG)
    card = cards(out)["mixed_findings"]
    assert card["category"] == "conflicting_evidence"
    assert {s["note"] for s in card["evidence"]["supporting"]} == {"improvement wording", "no-difference wording"}
    one_sided = [record(i, design="rct", abstract="Pain was significantly reduced.") for i in range(7)]
    assert "mixed_findings" not in cards(rg.analyse(snapshot(one_sided + many(5, design="case_report")), CFG))


# ---- wording, directions, confidence ---------------------------------------------------------------------


def test_every_card_is_labelled_a_candidate_and_every_direction_a_potential_direction():
    out = rg.analyse(snapshot(many(1, design="rct") + many(11, design="case_report")), CFG)
    assert out["opportunity_cards"]
    for card in out["opportunity_cards"]:
        assert card["label"] == CFG["gaps"]["label_candidate"] and "not reviewed by an expert" in card["label"]
        assert card["direction"]["label"] == CFG["gaps"]["label_potential"]
        assert "not an established scientific gap" in card["direction"]["label"]
        for key in ("question", "design", "population", "outcomes"):
            assert card["direction"][key] and "{topic}" not in card["direction"][key]
    assert len(out["future_directions"]) == len(out["gaps"]) == len(out["opportunity_cards"])


def test_wording_never_claims_that_no_research_exists():
    out = rg.analyse(snapshot(many(10, design="case_report")), CFG)
    text = json.dumps(out).lower().replace(out["labels"]["absence"].lower(), "")   # that sentence says the opposite
    assert "no research exists" not in text and "no studies exist" not in text and "never been studied" not in text
    assert "not proof that no research exists" in out["labels"]["absence"].lower()


def test_confidence_levels_follow_the_configured_rules():
    def level(records, ok=True):
        return rg.confidence_for(records, ok, CFG)["level"]

    assert level([]) == "insufficient"
    assert level(many(10, design="rct"), ok=False) == "insufficient"
    assert level(many(4, design="rct")) == "well_supported"
    assert level(many(3, design="systematic_review")) == "well_supported"
    assert level(many(1, design="rct") + many(3, design="case_report")) == "limited"
    assert level(many(5, design="case_report", population="human")) == "limited"
    assert level(many(4, design="case_report", population="animal_or_lab")) == "preliminary"
    assert rg.confidence_for(many(4, design="rct"), True, CFG)["calibrated"] is False


# ---- output hygiene -----------------------------------------------------------------------------------


def test_output_has_no_abstract_text():
    records = many(1, design="rct") + many(11, design="case_report")
    for i, r in enumerate(records):
        r["id"] = f"L{i:04d}"
    out = rg.analyse(snapshot(records), CFG)
    assert out["enabled"]
    assert SECRET not in json.dumps(out)


def test_landscape_counts_the_designs_populations_and_years():
    records = many(3, design="rct", year=2019) + many(5, design="case_report", year=2021, population="animal_or_lab")
    for i, r in enumerate(records):
        r["id"] = f"L{i:04d}"
    land = rg.analyse(snapshot(records), CFG)["evidence_landscape"]
    assert {d["id"]: d["count"] for d in land["designs"]} == {"case_report": 5, "rct": 3}
    assert {p["id"]: p["count"] for p in land["populations"]} == {"animal_or_lab": 5, "human": 3}
    assert land["years"]["first"] == 2019 and land["years"]["latest"] == 2021
    assert [h["year"] for h in land["years"]["histogram"]] == [2019, 2021]
