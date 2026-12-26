"""The harvester: dedup, licence compliance, incremental updates, and what it refuses to touch.

No test here reaches the network. The fetchers are replaced; what is tested is the store and the rules.
"""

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
