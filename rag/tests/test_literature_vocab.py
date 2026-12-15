"""Literature query planning: starter vocabulary, D-75 query rules, renderers. No network."""

from __future__ import annotations

import sys
from pathlib import Path

import literature_vocab as lv

STOP = ["in", "and", "of", "the", "for", "with", "on", "a"]
GUARD = ["Ayurveda", "Ayurvedic"]


def plan(question: str):
    return lv.build_plan(question, lv.Vocabulary.builtin(), STOP, GUARD)


def roles(p):
    out: dict[str, list[str]] = {}
    for term in p["terms"]:
        out.setdefault(term["role"], []).append(term["text"])
    return out


def test_concept_question_gets_names_keywords_formulations_and_contemporary_terms():
    p = plan("Nasya in migraine")
    assert p["kind"] == "concept"
    assert p["context_terms"] == ["migraine"]
    r = roles(p)
    assert "Nasya" in r["ayurvedic_name"]
    assert r["research_keyword"] and r["formulation"] and r["contemporary"]
    ids = [q["id"] for q in p["queries"]]
    assert ids[0] == "q_names"
    assert {"q_names_context", "q_keywords", "q_formulations", "q_contemporary"} <= set(ids)


def test_starter_terms_are_marked_proposed_and_not_expert_reviewed():
    p = plan("Nasya")
    assert p["vocabulary"] == "builtin_starter"
    assert all(t["status"] in ("proposed", "guard") or t["role"] == "guard" for t in p["terms"] if t["role"] != "spelling_variant")
    assert {c["label"] for c in p["concepts"]} <= {"direct", "partial", "distinct", "conflicting", "unclear"}


def test_free_text_question_keeps_content_words_only():
    p = plan("sleep and ashwagandha")
    assert p["kind"] == "free_text"
    words = [t["text"].casefold() for t in p["terms"]]
    assert "and" not in words
    assert any("ashwagandha" in w for w in words)


def test_keyword_queries_are_anded_with_the_ayurveda_guard_d75():
    p = plan("Nasya")
    keywords = next(q for q in p["queries"] if q["id"] == "q_keywords")
    text = lv.to_europepmc(keywords)
    assert " AND " in text and "Ayurveda" in text
    assert "TITLE_ABS:" in text


def test_renderers_use_each_database_syntax():
    p = plan("Nasya")
    names = next(q for q in p["queries"] if q["id"] == "q_names")
    assert "[tiab]" in lv.to_pubmed(names)
    assert lv.to_europepmc(names).startswith("TITLE_ABS:(")
    assert lv.to_openalex(names)
    crossref = lv.to_crossref(names)
    assert crossref and len(crossref) <= 2 and all('"' not in t and " OR " not in t for t in crossref)


def test_search_terms_and_spellings_match_the_demo_fetch_rules():
    """The helpers copy tools/demo_fetch.py (D-75, D-80); this keeps the two from drifting apart."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
    import demo_fetch as d

    for keyword in ["non-alcoholic thing (NAT)", "headache (e.g., inner)", "plain term", "nasal drug delivery (NDD)"]:
        assert lv.search_terms(keyword) == d.search_terms(keyword)
    names = ["Nasya", "Panchakarma", "Virechana"]
    assert lv.with_spellings(names) == list(dict.fromkeys(d.with_spellings(names)))


def test_clean_term_removes_quotes_and_commas():
    assert lv.clean_term('"Nasya",') == "Nasya"
    assert lv.clean_term("  nasal   oil ") == "nasal oil"


def test_owner_mapping_is_never_loaded_by_default():
    assert lv.Vocabulary.builtin().match("Nasya")[0].source == "builtin_starter"
