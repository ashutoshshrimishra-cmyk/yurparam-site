"""Study extraction: every stated field has a verbatim span. ALL ABSTRACTS ARE SYNTHETIC TEST DATA."""

from __future__ import annotations

import pytest

import study_extraction as se

RCT = ("Background: Stress is common. Methods: Sixty adults were randomly allocated to take either a placebo or "
       "a TEST herb extract once daily for eight weeks. Outcomes were measured using the TEST Anxiety Scale and serum cortisol. "
       "Results: Compared with placebo, the extract group showed a significant reduction in anxiety scores. "
       "The small sample size was a limitation.")
REVIEW = ("Objective: to review TEST herb. Twenty-eight studies were selected. "
          "W. testensis significantly restored stress markers in rodent brain.")
EMPTY = "This narrative essay discusses the history of TEST herb in texts."


def record(text, pub_type="Journal Article"):
    return {"record_id": "r1", "text": text, "citation": {"title": "TEST", "pmid": "1", "publication_type": pub_type,
                                                          "content_source": "europe_pmc_oa_fulltext_xml"}}


def spans_are_verbatim(study, text):
    for field in study["fields"].values():
        if field["status"] == "stated" and field["span"]["source"] == "abstract":
            assert text[field["span"]["start"]:field["span"]["end"]] == field["span"]["text"]
            for extra in field.get("spans", []):
                assert text[extra["start"]:extra["end"]] == extra["text"]


def test_rct_fields_with_spans():
    study = se.extract_study(record(RCT, "Randomized Controlled Trial"))
    fields = study["fields"]
    assert fields["design"] == {**fields["design"], "value": "rct", "method": "metadata"}
    assert fields["population"]["value"]["n"] == 60 and fields["population"]["value"]["unit"] == "adults"
    assert "TEST herb extract" in fields["exposure_intervention"]["value"]
    assert fields["comparator"]["value"] in ("placebo", "a placebo")
    assert "TEST Anxiety Scale" in fields["outcomes"]["value"]
    assert fields["results"]["value"][0].startswith("Results: Compared with placebo")
    assert fields["limitations"]["status"] == "stated"
    spans_are_verbatim(study, RCT)


def test_design_from_abstract_when_metadata_is_silent():
    text = "This randomised controlled trial enrolled 40 patients. Scores improved."
    design = se.extract_study(record(text))["fields"]["design"]
    assert design["method"] == "rule" and design["value"] == "randomised controlled trial"


def test_review_counts_studies_and_does_not_split_on_initials():
    study = se.extract_study(record(REVIEW, "Meta-Analysis"))
    assert study["fields"]["population"]["value"] == {**study["fields"]["population"]["value"], "n": 28, "unit": "studies"}
    assert study["fields"]["results"]["value"][0].startswith("W. testensis significantly")
    spans_are_verbatim(study, REVIEW)


def test_missing_information_is_not_stated():
    study = se.extract_study(record(EMPTY))
    assert study["stated_fields"] == []
    assert all(field == se.not_stated() for field in study["fields"].values())


def test_protocol_dose_is_flagged_not_advice():
    text = "Sixty adults received 240 mg of TEST extract or placebo. Scores improved significantly."
    field = se.extract_study(record(text))["fields"]["exposure_intervention"]
    assert "240 mg" in field["value"] and field["flags"] == ["study_protocol_dose_not_advice"]


@pytest.mark.parametrize(
    ("proposal", "status"),
    [({"value": "TEST herb", "span_text": "the history of TEST herb"}, "stated"),
     ({"value": "invented", "span_text": "a span that is not in the abstract"}, "not_stated"),
     (None, "not_stated")],
)
def test_model_proposals_need_a_verbatim_span(proposal, status):
    calls = []

    def model(field, abstract):
        calls.append(field)
        return proposal if field == "exposure_intervention" else None

    study = se.extract_study(record(EMPTY), model=model)
    field = study["fields"]["exposure_intervention"]
    assert field["status"] == status
    if status == "stated":
        assert field["method"] == "model_proposal" and EMPTY[field["span"]["start"]:field["span"]["end"]] == field["span"]["text"]
    assert "design" in calls                                   # only fields rules left empty are offered


def test_model_never_overrides_rules():
    study = se.extract_study(record(RCT, "Randomized Controlled Trial"), model=lambda f, a: {"value": "X", "span_text": "Stress"})
    assert study["fields"]["design"]["method"] == "metadata" and study["fields"]["population"]["method"] == "rule"
