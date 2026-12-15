"""Multi-database literature search with fake databases. No network, no model."""

from __future__ import annotations

import json
import threading

import literature_search as ls
import literature_sources as src
import literature_vocab as lv
import pytest

CFG = ls.load_config()
STOP = CFG["relevance"]["context_stopwords"]


def matcher_for(question: str):
    plan = lv.build_plan(question, lv.Vocabulary.builtin(), STOP, CFG["guard_words"])
    return ls.Matcher(plan, CFG), plan


def judge(question: str, title: str, abstract: str = "") -> dict:
    matcher, _ = matcher_for(question)
    return ls.assess({"title": title, "abstract": abstract}, matcher, CFG)


# ---- fake databases -----------------------------------------------------------------------------------

DESIGNS = ["randomized controlled trial", "case report", "clinical study", "review"]


def article(i: int) -> dict:
    kind = DESIGNS[i % len(DESIGNS)]
    return {
        "title": f"Marsha Nasya with Anu Taila in migraine: a {kind} number {i}", "year": 2010 + i % 15, "doi": f"10.1000/nasya.{i}",
        "abstract": f"Patients with migraine received Nasya. Pain improved significantly. Ayurveda. Record {i}.",
        "journal": "J Test", "pmid": str(1000 + i),
    }


def fake_fetch_factory(count: int = 14, fail: set[str] | None = None, gate: threading.Event | None = None):
    """Four databases that all return the same ``count`` articles, so records must be merged."""
    fail = fail or set()
    items = [article(i) for i in range(count)]
    calls: list[str] = []

    def fetch(url, params, kind="json", timeout=10.0):
        if gate is not None:
            gate.wait(timeout=20)
        calls.append(url)
        if "europepmc" in url:
            if "europe" in fail:
                raise RuntimeError("down")
            result = [{"id": str(a["pmid"]), "source": "MED", "title": a["title"], "pubYear": str(a["year"]), "doi": a["doi"],
                       "pmid": a["pmid"], "journalTitle": a["journal"], "abstractText": a["abstract"],
                       "pubTypeList": {"pubType": ["Randomized Controlled Trial"] if "randomized" in a["title"] else []},
                       "meshHeadingList": {"meshHeading": [{"descriptorName": "Humans"}]}} for a in items]
            return {"hitCount": len(result), "resultList": {"result": result}, "nextCursorMark": "*"}
        if "esearch" in url:
            if "pubmed" in fail:
                raise RuntimeError("down")
            return {"esearchresult": {"count": str(count), "idlist": [a["pmid"] for a in items]}}
        if "efetch" in url:
            body = "".join(
                f"<PubmedArticle><MedlineCitation><PMID>{a['pmid']}</PMID><Article><Journal><Title>{a['journal']}</Title>"
                f"<JournalIssue><PubDate><Year>{a['year']}</Year></PubDate></JournalIssue></Journal>"
                f"<ArticleTitle>{a['title']}</ArticleTitle><Abstract><AbstractText>{a['abstract']}</AbstractText></Abstract>"
                f"</Article></MedlineCitation></PubmedArticle>" for a in items)
            return f"<PubmedArticleSet>{body}</PubmedArticleSet>"
        if "openalex" in url:
            if "openalex" in fail:
                raise RuntimeError("down")
            results = [{"title": a["title"], "publication_year": a["year"], "doi": f"https://doi.org/{a['doi']}",
                        "type": "article", "ids": {"pmid": f"https://pubmed.ncbi.nlm.nih.gov/{a['pmid']}"},
                        "abstract_inverted_index": {w: [n] for n, w in enumerate(a["abstract"].split())},
                        "primary_location": {"source": {"display_name": a["journal"]}}} for a in items]
            return {"results": results, "meta": {"count": len(results)}}
        if "crossref" in url:
            if "crossref" in fail:
                raise RuntimeError("down")
            return {"message": {"total-results": count, "items": [
                {"DOI": a["doi"], "title": [a["title"]], "container-title": [a["journal"]], "issued": {"date-parts": [[a["year"]]]}}
                for a in items]}}
        raise AssertionError(f"unexpected URL {url}")

    fetch.calls = calls
    return fetch


def searcher(**kwargs) -> ls.LiteratureSearcher:
    config = json.loads(json.dumps(CFG))
    config["run"]["request_timeout_s"] = 5
    config["run"]["deadline_s"] = 10
    config["run"].update(kwargs.pop("run", {}))
    found = ls.LiteratureSearcher(config=config, fetch=kwargs.pop("fetch"), stopwords=STOP)
    found.throttle = src.Throttle(0)   # the real throttle spaces NCBI calls; fake databases need no spacing
    return found


# ---- merging and classification ------------------------------------------------------------------------


def test_merge_records_by_doi_pmid_and_title():
    a = {"sources": ["PubMed"], "title": "Nasya for migraine in adults", "year": 2020, "doi": "10.1/x", "pmid": "7", "abstract": None}
    b = {"sources": ["OpenAlex"], "title": "A different title", "year": 2020, "doi": "10.1/x", "pmid": None, "abstract": "text"}
    c = {"sources": ["Crossref"], "title": "Nasya for Migraine in Adults.", "year": 2021, "doi": None, "pmid": None, "abstract": None}
    d = {"sources": ["Crossref"], "title": "Unrelated record about something else", "year": 2000, "doi": None, "pmid": None, "abstract": None}
    merged = ls.merge_records([a, b, c, d])
    assert len(merged) == 2
    big = next(r for r in merged if r["doi"] == "10.1/x")
    assert set(big["sources"]) == {"PubMed", "OpenAlex", "Crossref"}
    assert big["abstract"] == "text"
    assert big["id"].startswith("L")


def test_design_rules_use_publication_type_before_title():
    assert ls.classify_design({"publication_types": ["Randomized Controlled Trial"], "title": "x"})[0] == "rct"
    assert ls.classify_design({"publication_types": [], "title": "A case report of migraine"})[0] == "case_report"
    assert ls.classify_design({"publication_types": [], "title": "Nasya in migraine"})[0] == "design_not_stated"


def test_population_uses_mesh_then_text():
    assert ls.classify_population({"mesh": ["Humans"]}, CFG)[0] == "human"
    assert ls.classify_population({"mesh": ["Animals"]}, CFG)[0] == "animal_or_lab"
    assert ls.classify_population({"title": "Effect in rats", "abstract": ""}, CFG)[0] == "animal_or_lab"
    assert ls.classify_population({"title": "A study", "abstract": ""}, CFG)[0] == "not_determined"


# ---- relevance categories ------------------------------------------------------------------------------


def test_name_in_title_is_a_direct_record():
    j = judge("Nasya", "Marsha Nasya in Ardhavabhedaka")
    assert j["category"] == "direct" and j["match_in"] == "title"


def test_name_only_in_abstract_is_still_direct_but_marked_as_a_mention():
    j = judge("Nasya", "Ayurvedic management of dry eye", "Treatment included Nasya and Tarpana.")
    assert j["category"] == "direct" and j["match_in"] == "abstract"


def test_formulation_needs_the_practice_next_to_it():
    assert judge("Nasya", "Ksheerabala Taila in Shirodhara for insomnia")["category"] is None
    assert judge("Nasya", "Anu Taila Nasya in sinusitis")["category"] == "formulation"


def test_modern_terms_make_a_related_contemporary_record():
    j = judge("Nasya", "Nose-to-brain delivery of insulin by intranasal administration")
    assert j["category"] == "related_contemporary" and not j["ayurveda_marker"]


def test_unrelated_record_is_dropped():
    assert judge("Nasya", "Statin use and cardiovascular risk")["category"] is None


def test_context_word_must_match_for_a_core_record():
    assert judge("Nasya in migraine", "Marsha Nasya in migraine")["context_match"] is True
    assert judge("Nasya in migraine", "Marsha Nasya in sinusitis")["context_match"] is False


# ---- coverage and gating ------------------------------------------------------------------------------


def test_full_search_merges_databases_and_enables_gap_analysis():
    s = searcher(fetch=fake_fetch_factory())
    snap = s.search("Nasya in migraine")
    assert not snap["pending"]
    assert snap["counts"]["unique"] == 14             # the same 14 articles came back from four databases
    assert snap["counts"]["retrieved"] > snap["counts"]["unique"]
    assert snap["coverage"]["status"] == "adequate" and snap["coverage"]["gap_analysis_enabled"]
    assert {d["source"] for d in snap["databases"]} == {"pubmed", "europe_pmc", "openalex", "crossref"}
    assert all(len(r["sources"]) >= 2 for r in snap["records"])


def test_one_working_database_is_not_adequate_and_gaps_are_withheld():
    import research_gaps as rg

    s = searcher(fetch=fake_fetch_factory(fail={"europe", "pubmed", "openalex"}))
    snap = s.search("Nasya in migraine")
    assert snap["coverage"]["status"] != "adequate"
    assert snap["coverage"]["gap_analysis_enabled"] is False
    analysis = rg.analyse(snap, CFG)
    assert analysis["enabled"] is False and analysis["gaps"] == [] and analysis["opportunity_cards"] == []
    assert "not adequate" in analysis["withheld_note"]
    assert all(c["status"] == "withheld" for c in analysis["categories"])


def test_a_failing_database_is_reported_and_does_not_fail_the_search():
    s = searcher(fetch=fake_fetch_factory(fail={"crossref"}))
    snap = s.search("Nasya in migraine")
    crossref = next(d for d in snap["databases"] if d["source"] == "crossref")
    assert crossref["status"] == "error" and crossref["error"]
    assert snap["counts"]["relevant"] > 0


def test_pending_search_is_never_adequate_and_finishes_in_the_background():
    gate = threading.Event()
    s = searcher(fetch=fake_fetch_factory(gate=gate))
    snap = s.search("Nasya in migraine", wait_s=0)
    assert snap["pending"] is True
    assert snap["coverage"]["gap_analysis_enabled"] is False
    gate.set()
    final = s.search("Nasya in migraine", wait_s=10)
    assert final["pending"] is False and final["coverage"]["status"] == "adequate"


def test_too_many_running_searches_are_refused():
    gate = threading.Event()
    s = searcher(fetch=fake_fetch_factory(gate=gate), run={"max_running_jobs": 1})
    s.search("Nasya", wait_s=0)
    with pytest.raises(ls.LiteratureBusy):
        s.search("Virechana", wait_s=0)
    assert s.search("Nasya", wait_s=0)["pending"] is True   # the same question joins the running search
    gate.set()
    s.search("Nasya", wait_s=10)


# ---- public payload -----------------------------------------------------------------------------------


def test_public_payload_has_metadata_only_and_the_search_log():
    s = searcher(fetch=fake_fetch_factory())
    snap = s.search("Nasya in migraine")
    payload = ls.public_payload(snap, CFG)
    text = json.dumps(payload)
    assert "Pain improved significantly" not in text      # abstract sentences never leave the server
    for record in payload["records"]:
        assert not ({"abstract", "mesh", "publication_types", "keywords"} & set(record))
    assert payload["schema"] == "anvesha-literature/1.0"
    assert payload["queries"] and all(q["text"] for q in payload["queries"])
    assert payload["counts"]["relevant"] == snap["counts"]["relevant"]
    assert [c["id"] for c in payload["categories"]] == CFG["categories"]["order"]
    assert payload["coverage"]["disclaimer"].startswith("Absence of retrieved studies is not proof")


def test_every_category_keeps_its_own_records_in_the_payload():
    snap = {"records": [], "plan": {"kind": "concept", "vocabulary": "v", "context_terms": [], "concepts": [], "terms": []},
            "question": "q", "pending": False, "databases": [], "runs": [], "coverage": {}, "semantic": {},
            "counts": {"by_category": {}, "retrieved": 0, "unique": 0, "relevant": 0, "not_relevant": 0, "core": 0, "in_title": 0}}
    for name, n in (("direct", 300), ("formulation", 5), ("related_contemporary", 5)):
        snap["records"] += [{"id": f"{name}{i}", "category": name, "title": "t", "year": 2020} for i in range(n)]
    out = ls.public_payload(snap, CFG)
    by = {name: sum(1 for r in out["records"] if r["category"] == name) for name in CFG["categories"]["order"]}
    assert by == {"direct": CFG["display"]["max_per_category"], "formulation": 5, "related_contemporary": 5}
