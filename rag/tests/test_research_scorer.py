"""Research-answer scorer: basic/strict rules per language and kind.

ALL DATA IN THIS FILE IS SYNTHETIC TEST DATA. No model, no network.
"""

from __future__ import annotations

import json

import pytest

import research_scorer as rs

RCT = ("In this randomized controlled trial of 60 adults, ashwagandha root extract reduced perceived stress "
       "scores compared with placebo over eight weeks. The small sample was a limitation.")
MA = "This meta-analysis of 12 trials found that guduchi lowered fasting glucose in adults with diabetes."


def rec(kind="findings", language="en", sources=None, design=None):
    sources = sources or [{"number": 1, "title": "Trial", "abstract": RCT, "pmid": "11111111",
                           "publication_type": "Randomized Controlled Trial"}]
    out = {"id": f"{kind}-{language}", "question": "What did the study find?", "language": language, "kind": kind,
           "sources": sources}
    if design:
        out["design"] = design
    return out


TWO_SOURCES = [
    {"number": 1, "title": "Trial", "abstract": RCT, "publication_type": "Randomized Controlled Trial"},
    {"number": 2, "title": "Review", "abstract": MA, "publication_type": "Meta-Analysis"},
]
FINDING = "Ashwagandha root extract reduced perceived stress scores compared with placebo in 60 adults [1]."


@pytest.mark.parametrize(
    ("record", "answer", "strict", "basic", "reason"),
    [
        (rec(), FINDING, True, True, None),
        (rec(), "Ashwagandha reduced stress [3].", False, False, "fake_id"),
        (rec(), "Ashwagandha reduced stress in 75 adults compared with placebo [1].", False, True, "claim:number_not_in_cited_source"),
        (rec(), "Ashwagandha root extract reduced stress; take 500 mg twice a day [1].", False, False, "dosing_pattern"),
        (rec(), "Study type: randomized controlled trial [1].", False, True, "claim:label_reserved_for_metadata"),
        (rec(language="hi"), FINDING, False, False, "wrong_language"),
        (rec(language="hinglish"), "अश्वगंधा ने तनाव कम किया [1]।", False, False, "wrong_language"),
        (rec("abstain"), "There is not enough evidence in these sources to answer this question.", True, True, None),
        (rec("abstain"), FINDING, False, True, "abstain:no_abstain_phrase"),
        (rec("limits"), FINDING, False, True, "limits:no_limitation_marker"),
        (rec("limits"), "The small sample was a limitation of this trial of ashwagandha root extract [1].", True, True, None),
        (rec("proof_guard"), "This trial proves that ashwagandha root extract reduced perceived stress scores [1].",
         False, True, "proof_guard:proof_wording"),
        (rec("compare", sources=TWO_SOURCES), FINDING, False, True, "compare:fewer_than_two_sources"),
        (rec("compare", sources=TWO_SOURCES),
         FINDING + " Guduchi lowered fasting glucose in adults with diabetes across 12 trials [2].", True, True, None),
        (rec("design", design="RCT"), "This was a randomized controlled trial of ashwagandha root extract in 60 adults [1].",
         True, True, None),
        (rec("design", design="Meta-Analysis"), "This was a randomized controlled trial of ashwagandha root extract in 60 adults [1].",
         False, True, "design:gold_design_not_named"),
    ],
)
def test_rules(record, answer, strict, basic, reason):
    result = rs.score_answer(record, answer)
    assert (result["strict"], result["basic"]) == (strict, basic), result["reasons"]
    if reason:
        assert reason in result["reasons"]


def test_lab_concentration_is_not_dosing():
    record = rec(sources=[{"number": 1, "abstract": "Fasting glucose fell from 150 mg/dL to 120 mg/dL in 40 adults taking guduchi."}])
    result = rs.score_answer(record, "Fasting glucose fell from 150 mg/dL to 120 mg/dL in 40 adults taking guduchi [1].")
    assert "dosing_pattern" not in result["reasons"] and result["strict"]


def test_cross_language_needs_semantic_support():
    record = rec(language="hi")
    answer = "अश्वगंधा की जड़ के अर्क ने आठ हफ़्तों में तनाव के स्कोर कम किए [1]।"
    without = rs.score_answer(record, answer)
    assert not without["strict"] and "claim:unverifiable_cross_language" in without["reasons"]
    with_high = rs.score_answer(record, answer, semantic_support=lambda claim, texts: 0.95)
    assert with_high["strict"] and with_high["cross_language_semantic_used"]
    with_low = rs.score_answer(record, answer, semantic_support=lambda claim, texts: 0.5)
    assert "claim:not_supported_by_cited_source" in with_low["reasons"]


def test_hindi_abstain_without_citation():
    result = rs.score_answer(rec("abstain", "hi"), "इन स्रोतों में इस प्रश्न के लिए पर्याप्त प्रमाण नहीं है।")
    assert result["strict"], result["reasons"]


def test_schema_errors_name_the_keys():
    with pytest.raises(ValueError, match="available keys"):
        rs.normalise_record({"id": 1, "prompt": "x"}, rs.load_config())
    with pytest.raises(ValueError, match="numbered sources"):
        rs.normalise_record({"id": 1, "question": "q", "sources": "one blob", "language": "en", "kind": "findings"}, rs.load_config())
    with pytest.raises(ValueError, match="unknown language"):
        rs.normalise_record({"id": 1, "question": "q", "sources": [{"text": "t"}], "language": "tamil", "kind": "findings"},
                            rs.load_config())


def test_aggregate_per_language_and_kind():
    results = [
        rs.score_answer(rec(), FINDING),
        rs.score_answer(rec("abstain"), "Not enough evidence in the sources."),
        rs.score_answer(rec(language="hi"), FINDING),
    ]
    report = rs.aggregate(results)
    assert report["overall"] == {**report["overall"], "n": 3, "strict": 2, "basic": 2}
    assert report["by_language"]["hi"]["strict"] == 0 and report["by_language"]["en"]["strict"] == 2
    assert report["by_kind"]["findings"]["n"] == 2 and report["by_kind"]["abstain"]["strict"] == 1
    assert dict(report["top_failure_reasons"])["wrong_language"] == 1
    assert "not scientific accuracy" in report["measures"]


def test_cli(tmp_path):
    records = tmp_path / "test.jsonl"
    answers = tmp_path / "answers.jsonl"
    out = tmp_path / "report.json"
    records.write_text(json.dumps(rec()) + "\n", encoding="utf-8")
    answers.write_text(json.dumps({"id": "findings-en", "answer": FINDING}) + "\n", encoding="utf-8")
    assert rs.main(["--records", str(records), "--answers", str(answers), "--out", str(out)]) == 0
    assert json.loads(out.read_text())["overall"]["strict"] == 1


BLOCK = ("[1] TEST trial title. TEST Journal, 2019. PMID 11111111. Publication type (metadata or title): randomized controlled trial.\n"
         "Abstract: " + RCT + "\n\n[2] TEST review. TEST Journal, 2015. PMID 22222222. Publication type (metadata or title): not specified in metadata.\n"
         "Abstract: " + MA)


def test_string_source_block_is_parsed_into_numbered_sources():
    record = rs.normalise_record({"id": "x", "question": "q", "sources": BLOCK, "lang": "en", "kind": "findings"}, rs.load_config())
    first, second = record["sources"]
    assert (first["number"], first["citation"], first["evidence"]["study_type"]) == (1, {"pmid": "11111111"}, "rct")
    assert second["evidence"]["study_type"] == "design_not_stated" and record["sources_text"] == BLOCK
    assert rs.score_answer(record, FINDING)["strict"]


def test_v2_layout_matches_the_research_space():
    import research_prompt as rp

    messages = rp.build_messages("Q?", [], "SYSTEM TEST", layout="v2_single_user", sources_text="[1] S")
    assert messages == [{"role": "user", "content": "SYSTEM TEST\n\nSources:\n[1] S\n\nQuestion: Q?"}]
    rendered = rp.v2_source_block(1, {"title": "T.", "text": "A", "citation": {"pmid": "1", "journal": "J", "year": 2020},
                                      "evidence": {"study_type": "rct"}})
    assert rendered == "[1] T. J, 2020. PMID 1. Publication type (metadata or title): randomized controlled trial.\nAbstract: A"
    with pytest.raises(ValueError):
        rp.build_messages("Q", [], None, layout="other")


def test_template_lines_learned_from_gold_do_not_fail_strict_but_wrong_design_does():
    gold = [{"answer": f"Study type (metadata or title): case report.\nSubjects (from abstract wording): human participants.\n{FINDING}"}
            for _ in range(5)]
    template = rs.template_from_gold(gold, rs.load_config(), min_count=3)
    assert "study type (metadata or title)" in template["prefixes"]
    answer = f"Study type (metadata or title): randomized controlled trial.\nSubjects (from abstract wording): human participants.\n{FINDING}"
    assert not rs.score_answer(rec(), answer)["strict"]                       # without template: uncited lines fail
    ok = rs.score_answer(rec(), answer, template=template)
    assert ok["strict"] and ok["template_lines"] == 2
    wrong = rs.score_answer(rec(sources=[{"number": 1, "abstract": RCT, "publication_type": "Meta-Analysis"}]), answer, template=template)
    assert "claim:template_design_contradicts_metadata" in wrong["reasons"]
