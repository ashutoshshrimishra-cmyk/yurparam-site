"""Quote, garbled-text and language guards (ported from AACHARYA). ALL DATA IS SYNTHETIC TEST DATA."""

from __future__ import annotations

import answer_guards as ag
import claim_check as cc

EN_SOURCE = {"number": 1, "chunk_id": "c1", "text": "TEST trial. Extract reduced perceived stress scores compared with placebo in sixty adults."}
DEVA_SOURCE = {"number": 1, "chunk_id": "c1", "text": "TEST गुडूची और गिलोय का प्रयोग ज्वर में किया जाता है। अश्वगन्धारसायनप्रयोग का वर्णन है।"}
IAST_SOURCE = {"number": 1, "chunk_id": "c1", "text": "brāhme muhūrta uttiṣṭhet svastho rakṣārtham āyuṣaḥ"}


def test_quote_must_match_word_for_word():
    good = 'The authors wrote "reduced perceived stress scores compared with placebo" [1].'
    bad = 'The authors wrote "reduced perceived anxiety scores compared with placebo" [1].'
    assert ag.unquoted_spans(good, [EN_SOURCE["text"]]) == []
    assert ag.unquoted_spans(bad, [EN_SOURCE["text"]]) == ["reduced perceived anxiety scores compared with placebo"]
    assert ag.unquoted_spans('A "two words" quote [1].', [EN_SOURCE["text"]]) == []          # under 3 words: not checked
    result = cc.verify_claims(bad, [EN_SOURCE])
    assert result["dropped"][0]["reason"] == "quote_not_in_cited_source"
    assert cc.verify_claims(good, [EN_SOURCE])["claims"]


def test_quote_case_whitespace_and_curly_quotes_are_folded():
    assert ag.unquoted_spans("“Reduced   perceived stress scores” [1].", [EN_SOURCE["text"]]) == []


def test_mangled_long_indic_word_in_same_script():
    claim = "अश्वगन्धरसायनप्रयगोका वर्णन है [1]।"     # garbled run-on, in no source
    assert ag.mangled_words(claim, [DEVA_SOURCE["text"]]) == ["अश्वगन्धरसायनप्रयगोका"]
    assert ag.mangled_words("अश्वगन्धारसायनप्रयोग का वर्णन है [1]।", [DEVA_SOURCE["text"]]) == []
    # A Hindi claim about an English source cannot be judged word by word: no false alarm.
    assert ag.mangled_words(claim, [EN_SOURCE["text"]]) == []
    result = cc.verify_claims(claim, [DEVA_SOURCE], claim_language="hi")
    assert result["dropped"][0]["reason"] == "garbled_word"


def test_unknown_share_and_whole_answer_garbled():
    clean = "गुडूची और गिलोय का प्रयोग ज्वर में किया जाता है [1]।"
    garbled = "गुडूसी और गिलोस का प्रयगो ज्वरर में किया जातता है [1]।"
    assert ag.unknown_share(clean, [DEVA_SOURCE["text"]]) == 0.0
    assert ag.unknown_share(garbled, [DEVA_SOURCE["text"]]) > 0.25
    assert ag.unknown_share("English only text here [1].", [DEVA_SOURCE["text"]]) is None
    result = cc.verify_claims(garbled, [DEVA_SOURCE], claim_language="hi")
    assert result["answer_checks"]["garbled"] is True and result["claims"] == []


def test_iast_words_checked_against_iast_sources():
    assert ag.mangled_words("brāhmemuhūrtauttiṣṭhet is the rule [1].", [IAST_SOURCE["text"]]) == ["brāhmemuhūrtauttiṣṭhet"]


def test_vocabulary_extends_known_words():
    claim = "अश्वगन्धरसायनप्रयगोका [1]।"
    assert ag.mangled_words(claim, [DEVA_SOURCE["text"]], vocab={"अश्वगन्धरसायनप्रयगोका"}) == []


def test_language_rule():
    assert ag.answer_language_ok("लेखकों ने बताया: This case report demonstrates improved care. [1] यह एक case report है।", "hi")
    assert not ag.answer_language_ok("This answer is only in English, with no Hindi at all. [1]", "hi")
    assert not ag.answer_language_ok("यह उत्तर पूरी तरह हिंदी में लिखा गया है [1]।", "en")
    assert ag.answer_language_ok("Yeh jawab Hinglish mein hai [1].", "hinglish")
    assert ag.answer_language_ok("ठीक", "en")                      # too short to judge
    assert ag.answer_language_ok("anything", "sa-IAST")            # not one of the checked languages


def test_wrong_language_answer_falls_back_to_cards():
    result = cc.verify_claims("Extract reduced perceived stress scores compared with placebo [1].", [EN_SOURCE], claim_language="hi")
    assert result["answer_checks"]["language_ok"] is False
    assert result["claims"] == [] and result["mode"] == "source_cards_only"
    assert result["dropped"][-1]["reason"] == "answer_wrong_language"
