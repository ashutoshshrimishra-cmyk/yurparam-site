"""M2 Research API core: response fields come only from retrieval, rules and metadata.

ALL DATA IN THIS FILE IS SYNTHETIC TEST DATA.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

import pytest

import lexicon as lx
import query_rules as qr
import research_api as ra
from test_lexicon_and_query import make_entry


@dataclass
class Hit:
    rank: int
    score: float
    score_scope: str
    chunk: dict
    matched_by: list


def classical(chunk_id, ref, text, source_id="test_classical", kind="verse"):
    return {
        "chunk_id": chunk_id, "record_id": chunk_id, "collection": "classical", "source_id": source_id,
        "title": f"TEST {ref}", "text": text,
        "licence": {"status": "cleared", "redistribution_allowed": True, "license_id": "CC-BY-SA-3.0", "attribution_statement": "TEST"},
        "reference": {"work": "TESTWORK", "internal_reference": ref, "canonical_reference": ref if kind == "verse" else None,
                      "reference_kind": kind, "citable_as_verse": kind == "verse", "line_ids": [f"{ref}ab"],
                      "display_reference": {"label": f"T {ref}", "text_en": f"T {ref} (TEST {ref})"}},
    }


def modern(chunk_id, title, text, pub_type="Journal Article", lane="cleared", content_source="europe_pmc_oa_fulltext_xml"):
    return {
        "chunk_id": chunk_id, "record_id": f"paper_{chunk_id}", "collection": "modern", "title": title, "text": text,
        "licence": {"status": lane, "redistribution_allowed": lane == "cleared"},
        "citation": {"title": title, "journal": "TEST Journal", "year": 2024, "pmid": "12345678",
                     "source_url": "https://europepmc.org/article/MED/12345678", "publication_type": pub_type,
                     "content_source": content_source},
    }


CLASSICAL = [classical("k1", "T.1.1.1", "TEST verse about waking early"),
             classical("k2", "T.1.1.1+1", "TEST unnumbered passage", kind="unnumbered"),
             classical("k3", "T.2.1.1", "TEST verse from a review-lane source", source_id="test_review")]
MODERN = [modern("m1", "TEST trial of early waking", "Background text. Early waking reduced fatigue scores compared with placebo in 40 adults.",
                 "Randomized Controlled Trial"),
          modern("m2", "TEST trial of early waking", "Same paper from a second source."),
          modern("m3", "TEST survey", "This study aims to describe routines.", content_source="abstract_metadata")]
LANES = {"test_classical": {"status": "cleared", "redistribution_allowed": True},
         "test_review": {"status": "review", "redistribution_allowed": False}}


class FakeIndex:
    def __init__(self, classical_rows=CLASSICAL, modern_rows=MODERN, expanded_rows=None):
        self.rows = {"classical": classical_rows, "modern": modern_rows}
        self.expanded_rows = expanded_rows

    def search(self, collection, query, top_k=10):
        rows = self.rows[collection]
        if self.expanded_rows is not None and "Otherplant" in query and collection == "modern":
            rows = self.expanded_rows
        return [Hit(i + 1, 1.0 / (61 + i), f"{collection}-rrf", dict(r), ["words"]) for i, r in enumerate(rows[:top_k])]


def run(question, index, lexicon=None, audience="public", api_config=None):
    config = qr.load_query_config()
    lexicon = lexicon or lx.Lexicon([], config["lexicon"])
    citation_index = ra.citation_index_from_chunks(CLASSICAL)
    wrapped = ra.LaneOverrideIndex(index, LANES)
    return asyncio.run(ra.answer_question(question, index=wrapped, lexicon=lexicon, query_config=config,
                                          citation_index=citation_index, audience=audience, config=api_config))


def test_response_fields_and_sources_from_metadata():
    out = run("early waking fatigue", FakeIndex())
    assert set(out) == {"mode", "answer", "sources", "classical_refs", "findings", "gaps", "gap_candidates", "concept_bridges", "withheld_records", "evidence_matrix", "emergency", "meta"}
    assert all(g["status"] == "candidate" for g in out["gap_candidates"])
    assert out["evidence_matrix"]["studies"][0]["design"] == "rct"
    assert out["gap_candidates"][0]["coverage"]["number_screened"] == 6
    first = out["sources"][0]
    assert first == {**first, "title": "TEST trial of early waking", "journal": "TEST Journal", "year": 2024,
                     "study_type": "rct", "url": "https://europepmc.org/article/MED/12345678"}
    assert len(out["sources"]) == 1     # duplicate paper (same title) shown once; the survey does not cover the question
    assert out["meta"]["not_usable_low_coverage"]["modern"] == 1
    assert out["meta"]["evidence_tier"]["overall"] == "strong" and out["meta"]["evidence_tier"]["state"] == "evidence_found"
    assert out["meta"]["generated_by"].endswith("no language model")


def test_findings_are_verbatim_sentences_from_sources():
    out = run("early waking fatigue", FakeIndex())
    assert out["findings"] == [{"text": "Early waking reduced fatigue scores compared with placebo in 40 adults.",
                                "source": 1, "kind": "verbatim_from_source"}]
    assert all(f["text"] in MODERN[f["source"] - 1]["text"] for f in out["findings"])
    assert '"Early waking reduced fatigue' in out["answer"]


def test_classical_refs_only_verified_verses_from_cleared_lanes():
    out = run("early waking fatigue", FakeIndex())
    assert [c["reference"] for c in out["classical_refs"]] == ["T T.1.1.1 (TEST T.1.1.1)"]
    assert out["classical_refs"][0]["text"] == "TEST verse about waking early"
    assert out["meta"]["classical_withheld_by_licence"] == 1          # k3: review lane, public audience
    assert any("not cleared for public display" in gap for gap in out["gaps"])


def test_registry_lane_overrides_stale_index_lane():
    stale = [classical("k9", "T.1.1.1", "TEST verse", source_id="test_review")]   # chunk says cleared
    out = run("early waking", FakeIndex(classical_rows=stale))
    assert out["classical_refs"] == [] and out["meta"]["classical_withheld_by_licence"] == 1


def test_nothing_retrieved_gives_empty_lists_and_no_text():
    out = run("early waking", FakeIndex(classical_rows=[], modern_rows=[]))
    assert out["answer"] == "" and out["sources"] == [] and out["classical_refs"] == [] and out["findings"] == []
    assert out["gaps"] == ["No modern study was retrieved for this question.", "No classical passage was retrieved for this question."]


def test_gaps_from_study_types():
    out = run("routines", FakeIndex(classical_rows=[], modern_rows=[MODERN[2]]))
    assert "None of the retrieved studies is labelled as a randomized controlled trial, systematic review or meta-analysis in its metadata." in out["gaps"]
    assert "Only abstracts were available for the retrieved studies; full texts were not checked." in out["gaps"]
    assert out["findings"] == []                                      # an aim sentence is not a finding


def test_proposed_expansion_results_are_not_used_as_sources():
    config = qr.load_query_config()
    lexicon = lx.Lexicon([make_entry("Testherb", "Otherplant")], config["lexicon"])
    noise = [modern("z1", "TEST unrelated herb study", "Otherplant improved memory scores in 90 rats compared with control.")]
    out = run("Testherb", FakeIndex(modern_rows=[], classical_rows=[], expanded_rows=noise), lexicon=lexicon)
    assert out["sources"] == [] and out["findings"] == []
    assert out["meta"]["expansions"] and out["meta"]["expanded_results_used"] is False


def test_invalid_query_raises():
    with pytest.raises(qr.QueryRejected):
        run("   ", FakeIndex())


def test_emergency_returns_empty_lists():
    phrase = qr.load_query_config()["emergency"]["phrases"][0]
    out = run(phrase, FakeIndex())
    assert out["meta"]["route"] == "emergency"
    assert out["sources"] == [] and out["classical_refs"] == [] and out["findings"] == [] and out["gaps"] == []


def test_unrelated_results_give_insufficient_evidence():
    out = run("zzqx nonsense words", FakeIndex())
    assert out["sources"] == [] and out["classical_refs"] == [] and out["answer"] == ""
    assert out["meta"]["evidence_tier"]["state"] == "insufficient_evidence"
    assert "not enough evidence to answer it" in out["gaps"][-1]


def test_weak_tier_adds_related_only_gap():
    out = run("early waking fatigue liver kidney heart lung skin bone brain blood", FakeIndex(classical_rows=[]))
    assert out["meta"]["evidence_tier"]["overall"] == "weak"
    assert out["meta"]["evidence_tier"]["state"] == "related_evidence_only"
    assert any("cover only part of the question" in gap for gap in out["gaps"])


def test_search_log_records_every_screening_decision():
    out = run("early waking fatigue", FakeIndex())
    log = out["meta"]["search_log"]
    assert {d["name"] for d in log["databases"]} == {"Europe PMC", "SARIT / Saktumiva 2 (TEI)"}
    assert log["queries"][0] == {"variant": "original", "text": "early waking fatigue"} and log["date"]
    decisions = {(e["id"], e["decision"], e["reason"]) for e in log["screening"]}
    assert ("m1", "included", "shown_as_source") in decisions and ("k1", "included", "verified_classical_reference") in decisions
    assert ("m2", "excluded", "duplicate") in decisions and ("m3", "excluded", "coverage_below_minimum") in decisions
    assert ("k3", "excluded", "licence lane 'review' not cleared for public output") in decisions
    assert all(e["decision"] in ("included", "excluded") and e["reason"] for e in log["screening"])
    assert log["counts"] == {**log["counts"], "screened": 6, "included": 2, "excluded": 4}


def test_unverified_classical_reference_is_logged():
    out = run("TEST unnumbered passage", FakeIndex(modern_rows=[]))
    reasons = {e["id"]: e["reason"] for e in out["meta"]["search_log"]["screening"]}
    assert reasons["k2"] == "citation_check:internal_reference_not_a_verse_number"



# --- records hidden by licence (abstract-only, review lane) ---------------------------------------

HIDDEN_RCT_TEXT = "TEST hidden abstract: early waking reduced fatigue scores compared with placebo in 120 adults."
SHOWN_SURVEY = modern("s1", "TEST survey of early waking and fatigue", "Early waking was associated with lower fatigue in 300 adults.",
                      "Journal Article")
HIDDEN_RCT = modern("h1", "TEST randomized trial of early waking and fatigue", HIDDEN_RCT_TEXT, "Randomized Controlled Trial",
                    lane="review", content_source="abstract_metadata")


def test_hidden_rct_changes_the_public_gap_text_not_the_truth():
    index = FakeIndex(classical_rows=[], modern_rows=[SHOWN_SURVEY, HIDDEN_RCT])
    public, local = run("early waking fatigue", index), run("early waking fatigue", index, audience="local")
    assert [s["title"] for s in public["sources"]] == [SHOWN_SURVEY["title"]]
    plain = "None of the retrieved studies is a randomized controlled trial, systematic review or meta-analysis."
    assert plain not in public["gaps"] and plain not in local["gaps"]
    assert ("None of the displayed studies is a randomized controlled trial, systematic review or meta-analysis, but at least "
            "one retrieved study that is not displayed is; based on 1 displayed records; 1 more not displayed.") in public["gaps"]
    assert "MET-1" not in {g["rule_id"] for g in public["gap_candidates"]}
    # MET-3 too: the hidden trial states a placebo comparator.
    assert public["meta"]["gap_rules_not_true_for_all_records"] == ["MET-1", "MET-3"]
    assert public["meta"]["modern_withheld_by_licence"] == 1 and local["meta"]["modern_withheld_by_licence"] == 0


def test_hidden_records_listed_as_metadata_only():
    out = run("early waking fatigue", FakeIndex(classical_rows=[], modern_rows=[SHOWN_SURVEY, HIDDEN_RCT]))
    listed = out["withheld_records"]
    assert listed["count"] == 1 and listed["label"] == "1 records not displayed (licence review)"
    assert listed["records"] == [{"title": HIDDEN_RCT["title"], "journal": "TEST Journal", "year": 2024, "pmid": "12345678",
                                  "doi": None, "url": "https://europepmc.org/article/MED/12345678"}]
    assert "1 records not displayed (licence review)" in out["answer"]
    import json
    dumped = json.dumps(out)
    assert "TEST hidden abstract" not in dumped                     # the abstract text never leaves the API
    assert [r["design"] for r in out["evidence_matrix"]["studies"]] == [None]   # matrix lists displayed rows only


def test_metadata_switch_off_hides_list_but_gaps_still_count_hidden():
    config = ra.load_config()
    config = {**config, "public_review_metadata": {**config["public_review_metadata"], "enabled": False}}
    out = run("early waking fatigue", FakeIndex(classical_rows=[], modern_rows=[SHOWN_SURVEY, HIDDEN_RCT]), api_config=config)
    assert out["withheld_records"] is None and "licence review" not in out["answer"]
    assert any("1 more not displayed" in gap for gap in out["gaps"])


def test_only_hidden_records_is_not_reported_as_nothing_retrieved():
    out = run("early waking fatigue", FakeIndex(classical_rows=[], modern_rows=[HIDDEN_RCT]))
    assert "No modern study was retrieved for this question." not in out["gaps"]
    assert ("No modern study can be displayed for this question; based on 0 displayed records; 1 more not displayed."
            in out["gaps"])
    assert out["sources"] == [] and out["withheld_records"]["count"] == 1


# --- display gate (synthetic; uncalibrated; not an accuracy claim) -------------------------------

GATE_Q = "What does Brahma Muhurta mean in Ayurveda"
ON_TOPIC = classical("g1", "T.1.1.1", "brahme muhurta uttishthet swastho rakshartham ayushah")
STRAY = classical("g2", "T.1.1.2", "The brahmana list is recited in this passage.")
OFF_MODERN = modern("g3", "Ayurveda review of diabetic neuropathy",
                    "Ayurveda management of diabetic neuropathy is discussed at length in this review.")


def test_display_gate_hides_stray_and_ayurveda_only_keeps_on_topic():
    out = run(GATE_Q, FakeIndex(classical_rows=[ON_TOPIC, STRAY], modern_rows=[OFF_MODERN]))
    assert [c["text"] for c in out["classical_refs"]] == [ON_TOPIC["text"]]
    assert out["sources"] == []


def test_display_gate_all_hidden_gives_gap_not_a_crash():
    out = run(GATE_Q, FakeIndex(classical_rows=[STRAY], modern_rows=[OFF_MODERN]))
    assert out["sources"] == [] and out["classical_refs"] == []
    assert "Retrieved records did not match the question closely enough to display." in out["gaps"]
    assert "no research exists" not in " ".join(out["gaps"]).casefold()
    assert out["answer"] == ""


def test_dinacharya_spellings_are_candidates_and_not_approved():
    data = ra.load_spelling_candidates()
    assert data["approved"] is False and data["message_approved"] is False
    aliases = {row["alias"] for row in data["aliases"]}
    assert {"dinacarya", "dinacaryA"} <= aliases
    assert all(row["approved"] is False and row["status"] == "proposed" for row in data["aliases"])
    terms = ra.question_display_terms("Dinacharya daily routine", [], {"ayurveda", "ayurvedic"})
    assert "dinacarya" not in terms and "dinacarya" not in terms
    passage = classical("d1", "T.1.1.1", "dinacarya is described in this classical passage at length.")
    out = run("Dinacharya daily routine", FakeIndex(classical_rows=[passage], modern_rows=[]))
    assert out["classical_refs"] == []
