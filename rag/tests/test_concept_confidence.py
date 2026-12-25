"""Evidence support ("confidence") of approved concept bridges (D-107). Synthetic TEST data only."""

from __future__ import annotations

import concept_mapping as cm

BRIDGE = {"classical_term": "nidra", "modern_term": "sleep", "label": "partial", "reviewer": "TEST", "date": "2026-12-24"}


def card(text, study_type):
    return {"title": "TEST", "text": text, "evidence": {"study_type": study_type}}


def test_no_evidence_is_low_and_only_the_review_counts():
    result = cm.bridge_confidence(BRIDGE, [], [])
    assert result["score"] == 0.2 and result["band"] == "low"
    assert result["basis"]["parts"] == {"reviewed": 1.0, "classical": 0.0, "modern": 0.0}
    assert result["text_key"] == "concept.confidence.low" and "uncalibrated" in result["generated_by"]


def test_strong_designs_and_passages_give_high():
    cards = [card("Sleep quality improved.", "rct"), card("Sleep onset", "meta_analysis"), card("sleep diary", "observational")]
    refs = [{"reference": "Ca 1.1", "text": "nidra ..."}, {"reference": "Ca 1.2", "text": "nidra again"}]
    result = cm.bridge_confidence(BRIDGE, cards, refs)
    assert result["score"] == 1.0 and result["band"] == "high"
    assert result["basis"]["modern_sources"] == [1, 2, 3] and result["basis"]["best_modern_design"] == "meta_analysis"
    assert result["basis"]["classical_references"] == ["Ca 1.1", "Ca 1.2"]


def test_weak_design_stays_medium_or_low():
    cards = [card("sleep case", "case_report")]
    refs = [{"reference": "Ca 1.1", "text": "nidra"}]
    result = cm.bridge_confidence(BRIDGE, cards, refs)
    # 0.2 + 0.3 * 0.5 + 0.5 * (0.3 * 1/3) = 0.4
    assert result["score"] == 0.4 and result["band"] == "medium"


def test_cards_that_do_not_mention_the_term_do_not_count():
    result = cm.bridge_confidence(BRIDGE, [card("Stress and cortisol", "rct")], [{"reference": "x", "text": "agni"}])
    assert result["basis"]["modern_sources"] == [] and result["basis"]["classical_passages"] == 0


def test_settings_from_config_override_defaults():
    config = {"concept_confidence": {"weights": {"reviewed": 0.0}, "bands": {"low": 0}}}
    assert cm.bridge_confidence(BRIDGE, [], [], config)["score"] == 0.0


def test_with_confidence_keeps_the_bridge_fields():
    out = cm.with_confidence([BRIDGE], [], [])
    assert out[0]["label"] == "partial" and out[0]["confidence"]["band"] == "low"
    assert "confidence" not in BRIDGE
