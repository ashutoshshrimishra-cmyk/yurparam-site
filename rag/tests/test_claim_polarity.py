"""claim_check: opposite-meaning claims, number words and sentence splitting (TEST DATA, not real studies).

Audit items: (1) "not" / "no" opposite meaning, (2) number words in the claim, (3) ";" must not let a
false clause ride on a true one. The checks are deterministic and uncalibrated; these tests pin what
they do and do not catch.
"""

from __future__ import annotations

import pytest

import claim_check as cc

TEXT = (
    "TEST DATA: Forty adults with chronic stress received ashwagandha root extract for eight weeks. "
    "Ashwagandha reduced serum cortisol and improved stress scores compared with placebo. "
    "Sleep quality did not improve. There was no significant difference in blood pressure. "
    "Twenty-five patients dropped out. Serum cortisol increased in the placebo group."
)


def card(text=TEXT, number=1):
    return {"number": number, "chunk_id": f"c{number}", "text": text, "evidence": {"study_type": "rct"}}


def verdict(claim, text=TEXT, **kwargs):
    result = cc.verify_claims(claim, [card(text)], **kwargs)
    return [c["text"] for c in result["claims"]], [(d["text"], d["reason"]) for d in result["dropped"]]


# --- (1) negation ---------------------------------------------------------------------------------

@pytest.mark.parametrize("claim", [
    "Sleep quality improved [1].",                              # source: did not improve
    "Ashwagandha improved sleep quality [1].",
    "There was a significant difference in blood pressure [1].",  # source: no significant difference
    "Blood pressure differed between the groups [1].",
    "Ashwagandha did not reduce serum cortisol [1].",           # source says reduced; "not" exists elsewhere in the source
    "Ashwagandha did not improve stress scores [1].",
])
def test_opposite_meaning_claims_are_dropped(claim):
    kept, dropped = verdict(claim)
    assert kept == [] and dropped[0][1] == "negation_contradicts_cited_source"


@pytest.mark.parametrize("claim", [
    "Sleep quality did not improve [1].",
    "There was no significant difference in blood pressure [1].",
    "There was no difference in blood pressure [1].",
    "Ashwagandha reduced serum cortisol and improved stress scores [1].",
    "Blood pressure showed no significant difference [1].",
])
def test_same_polarity_claims_are_kept(claim):
    kept, dropped = verdict(claim)
    assert kept and not dropped, dropped


def test_negation_scope_ends_at_but():
    text = "TEST DATA: Sleep quality did not improve in the placebo group but improved in the treatment group."
    assert verdict("Sleep quality improved in the treatment group [1].", text)[0]
    assert verdict("Sleep quality did not improve in the placebo group [1].", text)[0]


def test_not_only_is_not_a_negation():
    text = "TEST DATA: Ashwagandha not only reduced serum cortisol but also improved stress scores."
    assert verdict("Ashwagandha reduced serum cortisol and improved stress scores [1].", text)[0]


def test_contractions_count_as_negation():
    text = "TEST DATA: Sleep quality didn't improve in adults."
    assert verdict("Sleep quality improved in adults [1].", text)[1][0][1] == "negation_contradicts_cited_source"
    assert verdict("Sleep quality did not improve in adults [1].", text)[0]


def test_negation_not_in_the_source_at_all_is_still_dropped():
    kept, dropped = verdict("Ashwagandha did not reduce serum cortisol [1].", "TEST DATA: Ashwagandha reduced serum cortisol in adults.")
    assert kept == [] and dropped[0][1] == "negation_not_in_cited_source"


def test_no_comparable_source_sentence_is_not_judged_by_polarity():
    # Nothing in the source is close to the claim; the lexical support check decides, not polarity.
    rules = cc.load_evidence_config()["claim_check"]
    assert cc.polarity_conflict("Garlic improved appetite in children.", TEXT, rules, set()) is None


def test_direction_words_must_agree():
    text = "TEST DATA: Serum cortisol increased in the placebo group."
    assert verdict("Serum cortisol decreased in the placebo group [1].", text)[1][0][1] == "direction_reversed"
    assert verdict("Serum cortisol increased in the placebo group [1].", text)[0]
    both = "TEST DATA: Serum cortisol decreased in the treatment group and increased in the placebo group."
    assert verdict("Serum cortisol decreased in the treatment group [1].", both)[0]


def test_hindi_negation_needs_a_negation_in_the_source():
    text = "TEST DATA: Ashwagandha reduced serum cortisol in adults."
    kept, dropped = verdict("Ashwagandha ने cortisol कम नहीं किया [1].", text, claim_language="hi")
    assert kept == [] and dropped[0][1] == "negation_not_in_cited_source"


# --- (2) number words, both ways --------------------------------------------------------------------

@pytest.mark.parametrize(("text", "expected"), [
    ("Forty adults", "40 adults"),
    ("Twenty-eight studies; Sixty adults; one hundred rats; seventy five", "28 studies; 60 adults; 100 rats; 75"),
    ("one hundred and twenty patients", "120 patients"),
    ("two thousand five hundred adults", "2500 adults"),
    ("twelve hundred", "1200"),
    ("five ten", "5 10"),                       # two numbers, not 15
    ("no one knows; one of the trials", "no one knows; one of the trials"),   # pronoun
    ("hundreds of patients", "hundreds of patients"),
])
def test_number_words_to_digits(text, expected):
    assert cc.number_words_to_digits(text) == expected


def test_number_word_claim_against_digit_source_and_back():
    assert verdict("Forty adults received ashwagandha root extract [1].", "TEST DATA: 40 adults received ashwagandha root extract.")[0]
    assert verdict("40 adults received ashwagandha root extract [1].", "TEST DATA: Forty adults received ashwagandha root extract.")[0]
    wrong = verdict("Fifty adults received ashwagandha root extract [1].")
    assert wrong[1][0][1] == "number_not_in_cited_source"
    compound = verdict("One hundred and twenty adults received ashwagandha [1].", "TEST DATA: 120 adults received ashwagandha.")
    assert compound[0]


# --- (3) semicolons ---------------------------------------------------------------------------------

def test_false_clause_after_semicolon_does_not_inherit_the_citation():
    kept, dropped = verdict("Ashwagandha reduced serum cortisol [1]; it also reverses cancer.")
    assert [t.rstrip(";") for t in kept] == ["Ashwagandha reduced serum cortisol [1]"]
    assert dropped == [("it also reverses cancer.", "no_citation")]


def test_citation_after_the_last_clause_does_not_cover_the_first():
    kept, dropped = verdict("Ashwagandha reduced serum cortisol; it also reverses cancer [1].")
    assert kept == []
    assert dropped[0] == ("Ashwagandha reduced serum cortisol;", "no_citation")


def test_each_cited_clause_is_judged_alone():
    kept, dropped = verdict("Ashwagandha reduced serum cortisol [1]; it also reverses cancer completely in adults [1].")
    assert len(kept) == 1 and dropped[0][1] == "not_supported_by_cited_source"
