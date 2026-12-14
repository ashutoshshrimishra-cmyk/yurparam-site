"""Evidence tiers strong / weak / none (ported from AACHARYA). TEST DATA only."""

from __future__ import annotations

import evidence_tiers as et
import eval_retrieval as er

CONFIG = {"evidence_tiers": {"question_stopwords": ["what", "is", "the", "of", "does", "say", "about", "ayurveda"]}}


def test_coverage_folds_scripts_and_inflection():
    assert et.coverage("Brahma Muhurta", "brāhme muhūrta uttiṣṭhet svastho", CONFIG) == 1.0
    assert et.coverage("ब्रह्म मुहूर्त", "brāhme muhūrta uttiṣṭhet", CONFIG) == 1.0
    assert et.coverage("what does ayurveda say about agni", "TEST text about digestion", CONFIG) == 0.0
    assert et.coverage("the of is", "anything", CONFIG) == 0.0           # nothing left to cover


def test_tier_thresholds():
    assert et.tier(None) == "none" and et.tier(0.1) == "none"
    assert et.tier(0.2) == "weak" and et.tier(0.33) == "weak"
    assert et.tier(0.34) == "strong" and et.tier(1.0) == "strong"


def test_tiers_map_onto_existing_states():
    cards = {"classical": [{"text": "brāhme muhūrta uttiṣṭhet"}], "modern": [{"title": "TEST unrelated", "text": "x"}]}
    out = et.tiers_for("Brahma Muhurta", cards, CONFIG)
    assert out["per_collection"]["classical"]["tier"] == "strong" and out["per_collection"]["modern"]["tier"] == "none"
    assert out["overall"] == "strong" and out["state"] == "evidence_found" and out["calibrated"] is False
    assert et.tiers_for("Brahma Muhurta", {"modern": []}, CONFIG)["state"] == "insufficient_evidence"


def test_usable_filters_and_eval_abstains_on_none():
    cards = [{"text": "brāhme muhūrta"}, {"text": "unrelated"}]
    kept = et.usable("Brahma Muhurta", cards, CONFIG)
    assert len(kept) == 1 and kept[0]["coverage"] == 1.0
    abstain = er.tier_abstains(CONFIG)
    assert abstain("Brahma Muhurta", {"classical": [{"text": "unrelated"}]}) is True
    assert abstain("Brahma Muhurta", {"classical": [{"text": "brāhme muhūrta"}]}) is False
