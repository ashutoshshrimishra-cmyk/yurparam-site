"""The harvester: dedup, licence compliance, incremental updates, and what it refuses to touch.

No test here reaches the network. The fetchers are replaced; what is tested is the store and the rules.
"""

import json
import importlib.util
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
spec = importlib.util.spec_from_file_location("harvest_sources", os.path.join(ROOT, "tools", "harvest_sources.py"))
harvest = importlib.util.module_from_spec(spec)
sys.modules["harvest_sources"] = harvest
spec.loader.exec_module(harvest)


@pytest.fixture()
def db(tmp_path):
    return harvest.open_db(str(tmp_path / "t.db"))


def paper(**over):
    base = {"title": "Ayurvedic management of amavata", "year": 2024, "journal": "J Ayurveda",
            "authors": "A B, C D", "url": "https://example.org/1", "licence": "", "abstract": None}
    base.update(over)
    return base


class TestOneWorkOneRecord:
    def test_the_same_doi_from_two_sources_is_one_record_with_two_citations(self, db):
        harvest.save(db, "europe_pmc", paper(doi="10.1/ABC", pmid="123"), "https://ebi/one")
        harvest.save(db, "pubmed", paper(doi="10.1/abc", pmid="123"), "https://ncbi/two")
        assert db.execute("SELECT COUNT(*) FROM records").fetchone()[0] == 1
        rows = db.execute("SELECT source_id, fetched_from FROM record_sources ORDER BY source_id").fetchall()
        # Merging must never lose who saw it: a citation has to be makeable for each source separately.
        assert rows == [("europe_pmc", "https://ebi/one"), ("pubmed", "https://ncbi/two")]

    def test_a_pmid_alone_still_merges(self, db):
        harvest.save(db, "pubmed", paper(pmid="99"), "u1")
        harvest.save(db, "europe_pmc", paper(pmid="99", doi=None), "u2")
        assert db.execute("SELECT COUNT(*) FROM records").fetchone()[0] == 1

    def test_without_an_id_the_title_and_year_decide(self, db):
        assert harvest.record_key(None, None, "Amavata: a review", 2020) == harvest.record_key(None, None, "AMAVATA — A Review!", 2020)
        assert harvest.record_key(None, None, "Amavata: a review", 2020) != harvest.record_key(None, None, "Amavata: a review", 2021)

    def test_a_second_source_fills_a_gap_but_overwrites_nothing(self, db):
        harvest.save(db, "crossref", paper(doi="10.1/x", journal=None, year=None), "u1")
        harvest.save(db, "openalex", paper(doi="10.1/x", journal="Filled In", year=2019, title="A different title"), "u2")
        row = db.execute("SELECT title, journal, year FROM records").fetchone()
        assert row[1] == "Filled In" and row[2] == 2019, "an empty field is filled"
        assert row[0] == "Ayurvedic management of amavata", "a field already stored is left alone"


class TestLicence:
    def test_an_abstract_is_kept_only_under_an_open_licence(self, db):
        harvest.save(db, "europe_pmc", paper(doi="10.1/open", licence="CC BY 4.0", abstract="Open text."), "u")
        harvest.save(db, "europe_pmc", paper(doi="10.1/shut", licence="All rights reserved", abstract="Closed text."), "u")
        kept = db.execute("SELECT abstract, abstract_withheld FROM records WHERE doi = '10.1/open'").fetchone()
        held = db.execute("SELECT abstract, abstract_withheld FROM records WHERE doi = '10.1/shut'").fetchone()
        assert kept == ("Open text.", 0)
        assert held == (None, 1), "text that may not be kept is not kept, and the record says so"

    def test_no_licence_named_is_not_permission(self, db):
        harvest.save(db, "crossref", paper(doi="10.1/none", licence="", abstract="Some text."), "u")
        assert db.execute("SELECT abstract, abstract_withheld FROM records").fetchone() == (None, 1)

    def test_cc_by_sa_counts_as_open(self):
        # The classical editions are cleared under CC BY-SA 3.0; the pattern has to recognise it.
        assert harvest.OPEN_LICENCES.search("public educational prototype; attribution and CC BY-SA 3.0 notice shown")

    def test_a_source_that_may_not_keep_abstracts_keeps_none(self):
        pubmed = next(s for s in harvest.SOURCES if s["source_id"] == "pubmed")
        assert pubmed["may_store_abstract"] is False, "NLM terms do not clearly let a third party keep abstract text"


class TestClassicalEditions:
    def test_only_an_edition_cleared_for_redistribution_is_fetched(self, monkeypatch, tmp_path):
        registry = tmp_path / "classical.json"
        registry.write_text('''{"sources": [
          {"source_id": "yes", "work": "W", "url": "https://example.org/a.xml",
           "licence_lane": {"status": "cleared", "redistribution_allowed": true, "scope": "CC BY-SA 3.0 notice shown"}},
          {"source_id": "not_cleared", "work": "W", "url": "https://example.org/b.xml",
           "licence_lane": {"status": "pending", "redistribution_allowed": false}},
          {"source_id": "no_decision", "work": "W", "url": "https://example.org/c.xml"}
        ]}''', encoding="utf-8")
        asked = []

        def fake_get(url, accept="application/json", timeout=45, tries=3):
            asked.append(url)
            return 200, "<lg><l>one</l></lg>", ""

        monkeypatch.setattr(harvest, "CLASSICAL", str(registry))
        monkeypatch.setattr(harvest, "get", fake_get)
        items, _, note = harvest.fetch_classical(10, None)
        assert asked == ["https://example.org/a.xml"], "only the cleared edition is even requested"
        assert len(items) == 1
        assert "2 edition(s) left alone" in note, "and the report says how many were left alone"
        assert "CC BY-SA 3.0" in items[0]["licence"], "the notice travels with the record"


class TestWhatIsNotTouched:
    def test_ctri_is_registered_as_deliberately_not_automated(self):
        ctri = next(s for s in harvest.NOT_HARVESTED if s["source_id"] == "ctri")
        assert "csrf_token" in ctri["why"] and "__ncforminfo" in ctri["why"]
        assert "access control" in ctri["why"], "the reason must be the access control, not mere difficulty"

    def test_no_source_without_a_documented_api_has_a_fetcher(self):
        harvested = {s["source_id"] for s in harvest.SOURCES}
        refused = {s["source_id"] for s in harvest.NOT_HARVESTED}
        assert not harvested & refused, "a source cannot be both harvested and refused"
        for source in harvest.SOURCES:
            assert source["api_docs"], f"{source['source_id']} must name where its API is documented"
            assert source["licence"], f"{source['source_id']} must name the terms its records are kept under"

    def test_the_user_s_address_is_never_sent(self):
        # Crossref asks politely for a contact address; the user's own must not be it.
        assert "@" not in harvest.AGENT


class TestIncrementalUpdates:
    def _run(self, db, items, state_watermark=None):
        source = {"source_id": "s", "name": "S", "may_store_abstract": True,
                  "fetch": lambda limit, since: (items, "https://u", "")}
        if state_watermark:
            db.execute("INSERT OR REPLACE INTO harvest_state VALUES ('s','x',?,0,'working','')", (state_watermark,))
        return harvest.harvest(db, source, 10, None, lambda _m: None)

    def test_a_second_run_holds_what_it_already_has(self, db):
        first = self._run(db, [paper(doi="10.1/a"), paper(doi="10.1/b")])
        assert (first["new"], first["merged"]) == (2, 0)
        again = self._run(db, [paper(doi="10.1/a"), paper(doi="10.1/b")])
        assert (again["new"], again["merged"]) == (0, 2), "nothing is stored twice"
        assert db.execute("SELECT COUNT(*) FROM records").fetchone()[0] == 2

    def test_nothing_new_since_the_last_run_is_not_a_failure(self, db):
        out = self._run(db, [], state_watermark="2026-01-01")
        assert out["outcome"] == "up_to_date", "a source with nothing newer is working, not broken"

    def test_nothing_at_all_on_a_first_run_is_a_finding(self, db):
        out = self._run(db, [])
        assert out["outcome"] == "no_records"

    def test_a_run_records_where_it_got_to(self, db):
        self._run(db, [paper(doi="10.1/a")])
        row = db.execute("SELECT watermark, outcome FROM harvest_state WHERE source_id = 's'").fetchone()
        assert row[0] and row[1] == "working", "the next run needs a watermark to ask from"


class TestRateLimits:
    def test_a_429_is_waited_out_rather_than_called_a_dead_source(self, monkeypatch):
        import urllib.error

        tries = []

        class FakeResponse:
            status = 200

            def read(self):
                return b'{"ok": true}'

            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

        def fake_open(request, timeout=0):
            tries.append(request.full_url)
            if len(tries) == 1:
                raise urllib.error.HTTPError(request.full_url, 429, "Too Many Requests", {"Retry-After": "0"}, None)
            return FakeResponse()

        monkeypatch.setattr(harvest.urllib.request, "urlopen", fake_open)
        monkeypatch.setattr(harvest.time, "sleep", lambda _s: None)
        status, body, error = harvest.get("https://api.crossref.org/works")
        assert (status, error) == (200, ""), "it asks again instead of giving up"
        assert len(tries) == 2

    def test_an_edition_that_will_not_download_is_said_not_dropped(self, monkeypatch, tmp_path):
        registry = tmp_path / "classical.json"
        registry.write_text('''{"sources": [
          {"source_id": "ok", "work": "W", "url": "https://example.org/a.xml",
           "licence_lane": {"status": "cleared", "redistribution_allowed": true, "scope": "CC BY-SA 3.0"}},
          {"source_id": "gone", "work": "W", "url": "https://example.org/b.xml",
           "licence_lane": {"status": "cleared", "redistribution_allowed": true, "scope": "CC BY-SA 3.0"}}
        ]}''', encoding="utf-8")

        def fake_get(url, accept="application/json", timeout=45, tries=3):
            if url.endswith("b.xml"):
                return 404, "", "HTTP 404"
            return 200, "<lg><l>one</l></lg>", ""

        monkeypatch.setattr(harvest, "CLASSICAL", str(registry))
        monkeypatch.setattr(harvest, "get", fake_get)
        items, _, note = harvest.fetch_classical(10, None)
        assert len(items) == 1
        assert "1 edition(s) did not download" in note and "gone" in note, "silence would read as 'not in the corpus'"


class TestThingsNotPapers:
    """The eight named sources hold compounds, diseases, trials, taxa and texts. They are stored as things, with the
    identifier that is shared across sources deciding when two are one."""

    def thing(self, **over):
        base = {"name": "Curcumin", "external_id": "CID969516", "licence": "public domain"}
        base.update(over)
        return base

    def test_the_same_compound_from_three_sources_is_one_compound(self, db):
        key = "VFLDPWHFBUODDF-FCXRPNKRSA-N"
        harvest.save_entity(db, "chembl", "compound", self.thing(inchikey=key, chembl_id="CHEMBL288104", formula="C21H20O6"), "https://ebi/x")
        harvest.save_entity(db, "lotus", "compound", self.thing(inchikey=key), "https://lotus/y")
        harvest.save_entity(db, "pubchem", "compound", self.thing(inchikey=key, cid="969516"), "https://ncbi/z")
        assert db.execute("SELECT COUNT(*) FROM entities").fetchone()[0] == 1
        seen = [r[0] for r in db.execute("SELECT source_id FROM entity_sources ORDER BY source_id")]
        assert seen == ["chembl", "lotus", "pubchem"], "one compound, three citations"
        assert db.execute("SELECT formula FROM entities").fetchone()[0] == "C21H20O6", "a field only one source knew is kept"

    def test_the_inchikey_decides_before_a_source_accession(self):
        # Two sources, two accessions, one InChIKey: the same substance.
        a = harvest.entity_key("compound", {"inchikey": "ABC-1", "chembl_id": "CHEMBL1"})
        b = harvest.entity_key("compound", {"inchikey": "abc-1", "cid": "999"})
        assert a == b
        # No InChIKey from either: the accession has to do, and two accessions are two records. That is the honest
        # answer, not a guess that they are the same.
        assert harvest.entity_key("compound", {"chembl_id": "CHEMBL1"}) != harvest.entity_key("compound", {"cid": "999"})

    def test_everything_else_is_keyed_by_the_identifier_its_source_publishes(self):
        assert harvest.entity_key("disease", {"external_id": "MONDO:0005015"}) == "disease:mondo:0005015"
        assert harvest.entity_key("trial", {"external_id": "NCT04345549"}) == "trial:nct04345549"
        assert harvest.entity_key("taxon", {"external_id": "txid159465"}) == "taxon:txid159465"
        # A trial and a disease that happened to share a string are still two things.
        assert harvest.entity_key("trial", {"external_id": "X"}) != harvest.entity_key("disease", {"external_id": "X"})

    def test_a_second_run_holds_the_things_it_already_has(self, db):
        for _ in range(2):
            harvest.save_entity(db, "mondo", "disease", {"external_id": "MONDO:0005015", "name": "diabetes mellitus"}, "u")
        assert db.execute("SELECT COUNT(*) FROM entities").fetchone()[0] == 1
        assert db.execute("SELECT COUNT(*) FROM entity_sources").fetchone()[0] == 1

    def test_all_eight_named_sources_are_registered_with_a_licence_and_docs(self):
        named = {"open_targets", "mondo", "chembl", "lotus", "pubchem", "clinicaltrials_gov", "ncbi_taxonomy", "sarit"}
        registered = {s["source_id"] for s in harvest.SOURCES}
        assert named <= registered, f"not registered: {named - registered}"
        for source in harvest.SOURCES:
            if source["source_id"] in named:
                assert source.get("entities") is True, f"{source['source_id']} must be stored as a thing, not a paper"
                assert source["licence"] and source["api_docs"], source["source_id"]

    def test_pubchem_does_not_go_through_the_interface_that_refuses_every_request(self):
        # PUG REST answered HTTP 503 PUGREST.ServerBusy to every request from this container, so the fetcher uses
        # NCBI's E-utilities for the same database instead. A change back to PUG REST has to change this test.
        pubchem = next(s for s in harvest.SOURCES if s["source_id"] == "pubchem")
        assert "eutils" in pubchem["api_base"], "PubChem must be reached by the route that answers"
        assert "PUGREST.ServerBusy" in harvest.fetch_pubchem.__doc__, "and the reason must be written down"

    def test_lotus_is_asked_narrowly_because_its_search_is_not_paginated(self):
        assert "not paginated" in harvest.fetch_lotus.__doc__.lower()

    def test_the_trial_search_is_pinned_to_the_intervention_field(self):
        assert "AREA[InterventionName]" in harvest.fetch_clinicaltrials.__doc__, "why the field is pinned must be written down"
        source = next(s for s in harvest.SOURCES if s["source_id"] == "clinicaltrials_gov")
        assert source["api_base"].endswith("/api/v2")

    def test_sarit_takes_only_what_was_cleared(self, monkeypatch, tmp_path):
        registry = tmp_path / "c.json"
        registry.write_text('''{"sources": [
          {"source_id": "sarit_ok", "work": "Carakasaṃhitā", "repository": "sarit/SARIT-corpus",
           "url": "https://example.org/a.xml",
           "licence_lane": {"status": "cleared", "redistribution_allowed": true, "scope": "CC BY-SA"}},
          {"source_id": "sarit_pending", "work": "W", "repository": "sarit/SARIT-corpus",
           "url": "https://example.org/b.xml", "licence_lane": {"status": "pending", "redistribution_allowed": false}},
          {"source_id": "other_project", "work": "W", "repository": "sushrutaproject1/X",
           "url": "https://example.org/c.xml",
           "licence_lane": {"status": "cleared", "redistribution_allowed": true, "scope": "CC BY-SA"}}
        ]}''', encoding="utf-8")
        asked = []

        def fake_get(url, accept="application/json", timeout=45, tries=3):
            asked.append(url)
            return 200, "<lg><l>x</l></lg>", ""

        monkeypatch.setattr(harvest, "CLASSICAL", str(registry))
        monkeypatch.setattr(harvest, "get", fake_get)
        items, _, _note = harvest.fetch_sarit(10, None)
        assert asked == ["https://example.org/a.xml"], "only SARIT's own cleared edition"
        assert len(items) == 1 and items[0]["kind"] == "text"

    def test_a_run_of_an_entity_source_stores_things_and_not_papers(self, db):
        # Without this the wiring in harvest() was untested: removing it failed nothing, because every other test
        # here calls save_entity directly.
        source = {"source_id": "mondo", "name": "MONDO", "entities": True, "may_store_abstract": False,
                  "fetch": lambda limit, since: ([
                      {"kind": "disease", "external_id": "MONDO:0005015", "name": "diabetes mellitus"},
                      {"kind": "disease", "external_id": "MONDO:0008383", "name": "rheumatoid arthritis"},
                  ], "https://www.ebi.ac.uk/ols4/api/search", "")}
        out = harvest.harvest(db, source, 10, None, lambda _m: None)
        assert out["outcome"] == "working" and out["new"] == 2
        assert db.execute("SELECT COUNT(*) FROM entities").fetchone()[0] == 2, "they went into the things table"
        assert db.execute("SELECT COUNT(*) FROM records").fetchone()[0] == 0, "and not into the papers table"
        assert db.execute("SELECT COUNT(*) FROM entity_sources WHERE source_id = 'mondo'").fetchone()[0] == 2

    def test_a_paper_source_still_goes_to_the_papers_table(self, db):
        source = {"source_id": "europe_pmc", "name": "Europe PMC", "may_store_abstract": True,
                  "fetch": lambda limit, since: ([{"doi": "10.1/p", "title": "A paper", "year": 2024}], "https://u", "")}
        harvest.harvest(db, source, 10, None, lambda _m: None)
        assert db.execute("SELECT COUNT(*) FROM records").fetchone()[0] == 1
        assert db.execute("SELECT COUNT(*) FROM entities").fetchone()[0] == 0

    def test_the_export_carries_only_what_a_page_may_show(self, db, tmp_path):
        harvest.save_entity(db, "chembl", "compound",
                            {"external_id": "CHEMBL140", "name": "CURCUMIN", "formula": "C21H20O6",
                             "inchikey": "VFLD-1", "licence": "CC BY-SA 3.0",
                             "description": "x" * 900, "data": {"asked_for": "curcumin"}}, "https://ebi/x")
        harvest.save_entity(db, "clinicaltrials_gov", "trial",
                            {"external_id": "NCT01", "name": "A Trial of Ayurveda for Psoriasis",
                             "trial_status": "COMPLETED", "data": {"terms": ["Psoriasis"]}}, "https://ct/y")
        out = tmp_path / "index.json"
        count = harvest.export_for_site(db, str(out))
        body = json.loads(out.read_text(encoding="utf-8"))
        assert count == 2 and len(body["facts"]) == 2
        # What a thing IS and what it is ABOUT are kept apart: matching a phrase inside a title made a question
        # about one disease return a trial about another.
        assert "curcumin" in body["terms"], body["terms"]
        assert "psoriasis" in body["about"], body["about"]
        assert "a trial of ayurveda for psoriasis" not in body["about"], "a title is identity, never subject"
        # A long description is cut, so no abstract-length text reaches the deployed file.
        assert all(len(fact.get("detail") or "") <= 300 for fact in body["facts"])
        assert body["source_licences"]["chembl"]["licence"], "every source's licence travels with the export"
        for fact in body["facts"]:
            assert fact["sources"], "a fact with no source could not be cited"

    def test_a_long_chemical_name_never_becomes_a_search_term(self, db, tmp_path):
        iupac = "(1E,6E)-1,7-bis(4-hydroxy-3-methoxyphenyl)hepta-1,6-diene-3,5-dione-" + "x" * 240
        harvest.save_entity(db, "pubchem", "compound", {"external_id": "CID1", "name": iupac,
                                                        "data": {"asked_for": "curcumin"}}, "https://ncbi/z")
        out = tmp_path / "index.json"
        harvest.export_for_site(db, str(out))
        terms = json.loads(out.read_text(encoding="utf-8"))["terms"]
        assert "curcumin" in terms
        assert all(len(term) <= 60 for term in terms), "a 300-character IUPAC name is not a word a question uses"

    def test_a_later_run_can_add_to_what_a_record_already_holds(self, db):
        harvest.save_entity(db, "clinicaltrials_gov", "trial",
                            {"external_id": "NCT01", "name": "T", "data": {"study_type": "INTERVENTIONAL"}}, "u")
        harvest.save_entity(db, "clinicaltrials_gov", "trial",
                            {"external_id": "NCT01", "name": "T", "data": {"terms": ["Psoriasis"]}}, "u")
        blob = json.loads(db.execute("SELECT data FROM entities WHERE entity_key = 'trial:nct01'").fetchone()[0])
        # Without this an update could never add anything, and a run that fetched richer records changed nothing.
        assert blob["terms"] == ["Psoriasis"]
        assert blob["study_type"] == "INTERVENTIONAL", "and nothing already held is lost"

    def test_a_name_this_project_uses_is_mapped_to_the_name_ncbi_files(self):
        # Found by the harvest: 22 of 24 plants matched by scientific name, two did not.
        assert harvest.PLANT_SYNONYMS["Saussurea lappa"] == "Dolomiaea costus"
        assert harvest.PLANT_SYNONYMS["Picrorhiza kurroa"] == "Picrorhiza kurrooa"
        for classical in harvest.PLANT_SYNONYMS:
            assert classical in harvest.PLANTS, f"{classical} must stay the name a question would use"

    def test_a_name_that_matches_nothing_is_named_in_the_note(self, monkeypatch):
        def fake_get(url, accept="application/json", timeout=45, tries=3):
            if "esearch" in url:
                return 200, json.dumps({"esearchresult": {"idlist": []}}), ""
            return 200, json.dumps({"result": {}}), ""

        monkeypatch.setattr(harvest, "get", fake_get)
        monkeypatch.setattr(harvest, "PLANTS", ["Withania somnifera", "Curcuma longa"])
        items, _, note = harvest.fetch_ncbi_taxonomy(10, None)
        assert items == []
        assert "Withania somnifera" in note and "Curcuma longa" in note
        assert "not a dead source" in note, "a naming difference must not read as a broken source"
