#!/usr/bin/env python3
"""Fetch real records from every research source that publishes an API, and keep them in a database.

What this does and does not do
------------------------------
A source is harvested only where the publisher documents an API for reuse. A source whose only machine-readable
surface is its own web form is NOT harvested, however easy that would be: a search page is an interface, not an API.
A source that defends itself against automation (CTRI carries a csrf_token and an __ncforminfo token) is not touched
at all, because working around that is working around an access control.

Every record keeps the source it came from and the exact URL it was fetched from, so a citation can always be made.
Duplicates are merged on DOI, else PMID, else a normalised title and year -- and the merge keeps one row per source
in record_sources, so merging never loses who saw it.

Abstract text is stored only where the record's own licence allows it to be kept. Everything else keeps the metadata
and marks the abstract as withheld. Nothing here decides what a page may display; that is the page's own rule.

    python3 tools/harvest_sources.py --limit 25
    python3 tools/harvest_sources.py --source europe_pmc --limit 50
    python3 tools/harvest_sources.py --probe-only
    python3 tools/harvest_sources.py --report docs/SOURCE_HARVEST_REPORT.md
"""

import argparse
import hashlib
import json
import os
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_DEFAULT = os.path.join(HERE, "data", "anvesha_sources.db")
REGISTRY = os.path.join(HERE, "rag", "research_sources.json")
CLASSICAL = os.path.join(HERE, "rag", "classical_sources.json")

# A generic client name. The user's own address is never sent to an outside service, so no email goes in here even
# where an API asks politely for one.
AGENT = "anvesha-research-harvester/0.1 (+https://github.com/ashutoshshrimishra-cmyk/yurparam-site)"

# Licences under which an abstract may be kept as text. Anything else keeps metadata only.
OPEN_LICENCES = re.compile(r"\bcc[- ]?(by|0)\b|\bcc by-sa\b|public[- ]domain|^cc0", re.IGNORECASE)

QUERY = "ayurveda"


def now():
    return datetime.now(UTC).isoformat(timespec="seconds")


def get(url, accept="application/json", timeout=45, tries=3):
    """One GET. Returns (status, body_text, error). Never raises for an HTTP error: the status is the finding."""
    last = ""
    for attempt in range(1, tries + 1):
        request = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": accept})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.status, response.read().decode("utf-8", "replace"), ""
        except urllib.error.HTTPError as error:
            body = ""
            try:
                body = error.read().decode("utf-8", "replace")[:400]
            except Exception as read_error:        # noqa: BLE001 - the body is a nicety; the status is the finding
                body = f"(the error body could not be read: {type(read_error).__name__})"
            # Crossref rate-limits a client that gives no contact address, and this harvester gives none on purpose:
            # the user's own address is never sent to an outside service. So 429 is expected now and then, and is
            # waited out rather than reported as a dead source.
            if error.code in (429, 503) and attempt < tries:
                wait = float(error.headers.get("Retry-After") or 0) or 5.0 * attempt
                time.sleep(min(wait, 30.0))
                last = f"HTTP {error.code}"
                continue
            return error.code, body, f"HTTP {error.code}{': ' + body[:160] if body else ''}"
        except Exception as error:               # noqa: BLE001 - the kind of failure is the finding
            last = f"{type(error).__name__}: {error}"
            if attempt < tries:
                time.sleep(1.5 * attempt)
    return 0, "", last


# ---------------------------------------------------------------------------- the store

SCHEMA = """
CREATE TABLE IF NOT EXISTS sources (
  source_id TEXT PRIMARY KEY, name TEXT, api_base TEXT, api_docs TEXT,
  licence TEXT, licence_url TEXT, may_store_abstract INTEGER, status TEXT, checked_at TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS records (
  record_key TEXT PRIMARY KEY, kind TEXT, doi TEXT, pmid TEXT, title TEXT, authors TEXT,
  journal TEXT, year INTEGER, url TEXT, licence TEXT, abstract TEXT, abstract_withheld INTEGER,
  work TEXT, reference TEXT, first_seen TEXT, last_seen TEXT);
CREATE TABLE IF NOT EXISTS record_sources (
  record_key TEXT, source_id TEXT, source_record_id TEXT, fetched_from TEXT, fetched_at TEXT,
  PRIMARY KEY (record_key, source_id));
CREATE TABLE IF NOT EXISTS harvest_state (
  source_id TEXT PRIMARY KEY, last_run TEXT, watermark TEXT, records_seen INTEGER, outcome TEXT, detail TEXT);
CREATE INDEX IF NOT EXISTS records_doi ON records(doi);
CREATE INDEX IF NOT EXISTS records_pmid ON records(pmid);
"""


def open_db(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    db = sqlite3.connect(path)
    db.executescript(SCHEMA)
    return db


def norm_title(title):
    return re.sub(r"[^a-z0-9]+", " ", (title or "").lower()).strip()


def record_key(doi, pmid, title, year):
    """Same work, same key -- whichever source brought it."""
    if doi:
        return "doi:" + doi.lower().strip()
    if pmid:
        return "pmid:" + re.sub(r"\D", "", str(pmid))
    return "t:" + hashlib.sha1(f"{norm_title(title)}|{year or ''}".encode()).hexdigest()


def save(db, source_id, item, fetched_from):
    """Upsert one record and remember that this source saw it. Returns 'new' or 'merged'."""
    key = record_key(item.get("doi"), item.get("pmid"), item.get("title"), item.get("year"))
    licence = (item.get("licence") or "").strip()
    keep_abstract = bool(item.get("abstract")) and bool(OPEN_LICENCES.search(licence))
    row = db.execute("SELECT record_key, abstract FROM records WHERE record_key = ?", (key,)).fetchone()
    stamp = now()
    if row is None:
        db.execute(
            "INSERT INTO records (record_key, kind, doi, pmid, title, authors, journal, year, url, licence,"
            " abstract, abstract_withheld, work, reference, first_seen, last_seen)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (key, item.get("kind", "study"), item.get("doi"), item.get("pmid"), item.get("title"),
             item.get("authors"), item.get("journal"), item.get("year"), item.get("url"), licence,
             item.get("abstract") if keep_abstract else None,
             0 if keep_abstract else (1 if item.get("abstract") else 0),
             item.get("work"), item.get("reference"), stamp, stamp))
        outcome = "new"
    else:
        # A field this source knows and the stored row does not is filled in; nothing already stored is overwritten.
        db.execute(
            "UPDATE records SET last_seen = ?, doi = COALESCE(doi, ?), pmid = COALESCE(pmid, ?),"
            " journal = COALESCE(journal, ?), year = COALESCE(year, ?), url = COALESCE(url, ?),"
            " licence = CASE WHEN licence IS NULL OR licence = '' THEN ? ELSE licence END,"
            " abstract = COALESCE(abstract, ?)"
            " WHERE record_key = ?",
            (stamp, item.get("doi"), item.get("pmid"), item.get("journal"), item.get("year"), item.get("url"),
             licence, item.get("abstract") if keep_abstract else None, key))
        outcome = "merged"
    db.execute(
        "INSERT OR REPLACE INTO record_sources (record_key, source_id, source_record_id, fetched_from, fetched_at)"
        " VALUES (?,?,?,?,?)",
        (key, source_id, str(item.get("source_record_id") or ""), fetched_from, stamp))
    return outcome


# ---------------------------------------------------------------------------- the fetchers
# Each returns (items, fetched_from, note). An empty list with a note is a finding, not a failure to hide.

def fetch_europe_pmc(limit, since):
    query = f'({QUERY}) AND (SRC:MED OR SRC:PMC)'
    if since:
        query += f' AND (FIRST_PDATE:[{since} TO 3000-01-01])'
    url = ("https://www.ebi.ac.uk/europepmc/webservices/rest/search?"
           + urllib.parse.urlencode({"query": query, "format": "json", "pageSize": min(limit, 100),
                                     "resultType": "core", "sort": "P_PDATE_D desc"}))
    status, body, error = get(url)
    if status != 200:
        return [], url, error or f"HTTP {status}"
    data = json.loads(body)
    items = []
    for hit in data.get("resultList", {}).get("result", []):
        items.append({
            "source_record_id": hit.get("id"),
            "doi": hit.get("doi"), "pmid": hit.get("pmid"),
            "title": hit.get("title"), "journal": (hit.get("journalInfo") or {}).get("journal", {}).get("title"),
            "authors": hit.get("authorString"), "year": int(hit["pubYear"]) if str(hit.get("pubYear", "")).isdigit() else None,
            "url": f"https://europepmc.org/abstract/{hit.get('source')}/{hit.get('id')}" if hit.get("id") else None,
            "licence": hit.get("license") or "", "abstract": hit.get("abstractText"),
        })
    return items, url, ""


def fetch_pubmed(limit, since):
    """esearch for the ids, then esummary for the metadata. efetch is not used: it returns abstract text that NLM's
    terms do not clearly let a third party keep, and the metadata is what the page shows anyway."""
    params = {"db": "pubmed", "term": f"{QUERY}[tiab]", "retmax": min(limit, 100), "retmode": "json",
              "sort": "date"}
    if since:
        params.update({"datetype": "edat", "mindate": since.replace("-", "/"), "maxdate": "3000/01/01"})
    search = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi?" + urllib.parse.urlencode(params)
    status, body, error = get(search)
    if status != 200:
        return [], search, error or f"HTTP {status}"
    ids = json.loads(body).get("esearchresult", {}).get("idlist", [])
    if not ids:
        return [], search, "no ids returned"
    summary = ("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi?"
               + urllib.parse.urlencode({"db": "pubmed", "id": ",".join(ids), "retmode": "json"}))
    status, body, error = get(summary)
    if status != 200:
        return [], summary, error or f"HTTP {status}"
    result = json.loads(body).get("result", {})
    items = []
    for pmid in ids:
        hit = result.get(pmid) or {}
        doi = next((x.get("value") for x in hit.get("articleids", []) if x.get("idtype") == "doi"), None)
        year = (hit.get("pubdate") or "")[:4]
        items.append({
            "source_record_id": pmid, "pmid": pmid, "doi": doi,
            "title": hit.get("title"), "journal": hit.get("fulljournalname") or hit.get("source"),
            "authors": ", ".join(a.get("name", "") for a in hit.get("authors", [])[:6]),
            "year": int(year) if year.isdigit() else None,
            "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
            "licence": "", "abstract": None,              # not fetched, so nothing to withhold
        })
    return items, summary, ""


def fetch_crossref(limit, since):
    params = {"query": QUERY, "rows": min(limit, 100), "sort": "indexed", "order": "desc",
              "select": "DOI,title,container-title,author,issued,URL,license,abstract"}
    if since:
        params["filter"] = f"from-index-date:{since}"
    url = "https://api.crossref.org/works?" + urllib.parse.urlencode(params)
    status, body, error = get(url)
    if status != 200:
        return [], url, error or f"HTTP {status}"
    items = []
    for hit in json.loads(body).get("message", {}).get("items", []):
        issued = (hit.get("issued") or {}).get("date-parts") or [[None]]
        licences = [(l.get("URL") or "") for l in (hit.get("license") or [])]
        items.append({
            "source_record_id": hit.get("DOI"), "doi": hit.get("DOI"), "pmid": None,
            "title": (hit.get("title") or [None])[0],
            "journal": (hit.get("container-title") or [None])[0],
            "authors": ", ".join(f"{a.get('given','')} {a.get('family','')}".strip() for a in (hit.get("author") or [])[:6]),
            "year": issued[0][0] if issued and issued[0] else None,
            "url": hit.get("URL"), "licence": "; ".join(x for x in licences if x),
            "abstract": re.sub(r"<[^>]+>", " ", hit["abstract"]).strip() if hit.get("abstract") else None,
        })
    return items, url, ""


def fetch_openalex(limit, since):
    params = {"search": QUERY, "per-page": min(limit, 100), "sort": "publication_date:desc"}
    if since:
        # from_updated_date is a paid filter: OpenAlex answers "Plan upgrade required ... part of daily sync, which
        # comes with the Member+ and Partner plans". from_publication_date is free and is what the free tier offers.
        params["filter"] = f"from_publication_date:{since}"
    url = "https://api.openalex.org/works?" + urllib.parse.urlencode(params)
    status, body, error = get(url)
    if status != 200:
        return [], url, error or f"HTTP {status}"
    items = []
    for hit in json.loads(body).get("results", []):
        ids = hit.get("ids") or {}
        pmid = (ids.get("pmid") or "").rsplit("/", 1)[-1] or None
        host = (hit.get("primary_location") or {}).get("source") or {}
        items.append({
            "source_record_id": hit.get("id"), "doi": (hit.get("doi") or "").replace("https://doi.org/", "") or None,
            "pmid": pmid, "title": hit.get("title"), "journal": host.get("display_name"),
            "authors": ", ".join((a.get("author") or {}).get("display_name", "") for a in (hit.get("authorships") or [])[:6]),
            "year": hit.get("publication_year"), "url": hit.get("doi") or hit.get("id"),
            "licence": (hit.get("primary_location") or {}).get("license") or "", "abstract": None,
        })
    return items, url, ""


def fetch_classical(limit, since):
    """The TEI editions named in rag/classical_sources.json, fetched from the publisher's own repository. Each file
    is one record: the edition, not a verse. The licence and the attribution come from that file, unchanged."""
    with open(CLASSICAL, encoding="utf-8") as handle:
        registry = json.load(handle)
    items = []
    last_url = ""
    skipped = 0
    failed = []
    for source in registry.get("sources", [])[:limit]:
        # The repository records a decision per edition in licence_lane. An edition is fetched only where that
        # decision is "cleared" AND redistribution is allowed. One that is not cleared, or that carries no decision
        # at all, is left alone -- the absence of a decision is not permission.
        lane = source.get("licence_lane") or {}
        if lane.get("status") != "cleared" or not lane.get("redistribution_allowed"):
            skipped += 1
            continue
        # The notice that must travel with every passage, kept with the record so a page can show it.
        licence = str(lane.get("scope") or "").strip() or "cleared; see rag/classical_sources.json"
        url = source.get("url")
        if not url:
            continue
        last_url = url
        status, body, error = get(url, accept="application/xml")
        if status != 200:
            # An edition that would not download must be said, not dropped: silence here would read as "this edition
            # is not in the corpus" when the truth is "it did not answer today".
            failed.append(f"{source.get('source_id')}: {error or f'HTTP {status}'}")
            continue
        verses = len(re.findall(r"<lg\b|<l\b", body))
        items.append({
            "kind": "classical_edition", "source_record_id": source.get("source_id"),
            "title": f"{source.get('work')} — {source.get('sthana_name') or ''} ({source.get('file_path')})".strip(),
            "work": source.get("work"), "reference": source.get("sthana_name"),
            "authors": source.get("attribution"), "journal": source.get("repository"),
            "year": None, "url": url, "licence": licence,
            "abstract": f"{verses} verse lines in this file." if verses else None,
            "doi": None, "pmid": None,
        })
    note = "" if items else "no edition could be fetched"
    if skipped:
        note = (note + "; " if note else "") + f"{skipped} edition(s) left alone: not cleared for redistribution"
    if failed:
        note = (note + "; " if note else "") + f"{len(failed)} edition(s) did not download ({'; '.join(failed[:3])})"
    return items, last_url, note


# ---------------------------------------------------------------------------- what each source is

# may_store_abstract says whether this source's licence lets abstract TEXT be kept at all. Where it is true, each
# record is still judged on its own licence (OPEN_LICENCES); where it is false, no abstract is kept whatever a record
# says. Nothing here decides what a page may show.
SOURCES = [
    {"source_id": "europe_pmc", "name": "Europe PMC", "fetch": fetch_europe_pmc,
     "api_base": "https://www.ebi.ac.uk/europepmc/webservices/rest",
     "api_docs": "https://europepmc.org/RestfulWebService",
     "licence": "Metadata free to use; each record's own licence governs its abstract",
     "licence_url": "https://europepmc.org/Copyright", "may_store_abstract": True},
    {"source_id": "pubmed", "name": "PubMed (NCBI E-utilities)", "fetch": fetch_pubmed,
     "api_base": "https://eutils.ncbi.nlm.nih.gov/entrez/eutils",
     "api_docs": "https://www.ncbi.nlm.nih.gov/books/NBK25501/",
     "licence": "NLM: metadata may be used with attribution; abstract text not redistributed by this harvester",
     "licence_url": "https://www.ncbi.nlm.nih.gov/home/about/policies/", "may_store_abstract": False},
    {"source_id": "crossref", "name": "Crossref", "fetch": fetch_crossref,
     "api_base": "https://api.crossref.org", "api_docs": "https://api.crossref.org/swagger-ui/index.html",
     "licence": "Metadata open (CC0); abstracts only where the record names an open licence",
     "licence_url": "https://www.crossref.org/documentation/retrieve-metadata/rest-api/", "may_store_abstract": True},
    {"source_id": "openalex", "name": "OpenAlex", "fetch": fetch_openalex,
     "api_base": "https://api.openalex.org", "api_docs": "https://docs.openalex.org/",
     "licence": "Metadata CC0", "licence_url": "https://openalex.org/about", "may_store_abstract": False},
    {"source_id": "classical_tei", "name": "Classical TEI editions (publishers' own repositories)", "fetch": fetch_classical,
     "api_base": "https://raw.githubusercontent.com", "api_docs": "rag/classical_sources.json",
     "licence": "Per edition, from rag/classical_sources.json; only the cleared licences are fetched",
     "licence_url": "https://creativecommons.org/licenses/", "may_store_abstract": True},
]

# Reachable, but nothing may be harvested. Each is probed so the report rests on today's evidence, not on memory.
# A probe asks for the landing page only. No form is submitted and no internal endpoint is called.
NOT_HARVESTED = [
    {"source_id": "ayush_research_portal", "name": "AYUSH Research Portal", "probe": "https://arp.ayush.gov.in/",
     "why": "No published API. The site's advance-search form and its own scripts expose internal endpoints, but a "
            "search page is an interface, not an API: calling it would be reuse the Ministry has not offered. "
            "Asked for, not taken.",
     "next_step": "Ask the Ministry of AYUSH for an API or bulk metadata for research reuse."},
    {"source_id": "namaste", "name": "NAMASTE terminology portal", "probe": "https://namaste.ayush.gov.in/",
     "why": "No published API: /api, /api-docs and /swagger-ui.html all redirect. Whether the terminology list may "
            "be reused is not stated on the site.",
     "next_step": "Ask whether the NAMASTE terminology may be reused, and under what terms."},
    {"source_id": "ctri", "name": "Clinical Trials Registry - India", "probe": "https://ctri.nic.in/Clinicaltrials/login.php",
     "why": "Deliberately NOT automated. The advance-search form carries a csrf_token and an __ncforminfo "
            "anti-automation token; getting past those is getting past an access control. A CTRI number found in a "
            "publication may be linked to; the registry is not harvested.",
     "next_step": "Ask CTRI whether registry metadata is available for research reuse."},
    {"source_id": "echarak", "name": "e-Charak", "probe": "https://echarak.ayush.gov.in/",
     "why": "A trading and sector portal for medicinal plants, not a source of research evidence. Out of scope rather "
            "than blocked.", "next_step": "None. Keep out of the evidence lanes."},
    {"source_id": "ccras", "name": "CCRAS", "probe": "https://ccras.nic.in/",
     "why": "Not reachable from this container; TLS verification was not disabled to get past it.",
     "next_step": "Ask CCRAS for the clinical and literary research project lists in a machine-readable form."},
    {"source_id": "dravya", "name": "CCRAS DRAVYA", "probe": "https://dravya.ccras.res.in/",
     "why": "Not reachable from this container.", "next_step": "Ask CCRAS for the DRAVYA plant data."},
]


def probe(entry):
    status, _body, error = get(entry["probe"], accept="text/html", tries=2)
    if status == 0:
        return "unreachable", error or "connection failed"
    return "reachable_no_api", f"HTTP {status} on the landing page"


# ---------------------------------------------------------------------------- the run

def harvest(db, source, limit, since, log):
    state = db.execute("SELECT watermark FROM harvest_state WHERE source_id = ?", (source["source_id"],)).fetchone()
    # An automatic update asks only for what is new since the last run, unless a date was given on the command line.
    watermark = since or (state[0] if state and state[0] else None)
    started = now()
    try:
        items, fetched_from, note = source["fetch"](limit, watermark)
    except Exception as error:                 # noqa: BLE001
        db.execute("INSERT OR REPLACE INTO harvest_state VALUES (?,?,?,?,?,?)",
                   (source["source_id"], started, watermark, 0, "failed", f"{type(error).__name__}: {error}"))
        log(f"  {source['name']}: failed, {type(error).__name__}: {error}")
        return {"outcome": "failed", "new": 0, "merged": 0, "detail": str(error)}
    if not items:
        # A source asked "what is new since the last run" and told to answer nothing is UP TO DATE, which is the
        # system working. A source asked from scratch and answering nothing is a finding. They are not the same thing
        # and must not read the same in the report.
        outcome = "up_to_date" if (state and state[0]) else "no_records"
        detail = note or ("nothing published since the last run" if outcome == "up_to_date" else "the API answered with no records")
        db.execute("INSERT OR REPLACE INTO harvest_state VALUES (?,?,?,?,?,?)",
                   (source["source_id"], started, watermark, 0, outcome, detail))
        log(f"  {source['name']}: {'up to date' if outcome == 'up_to_date' else 'no records'} ({detail})")
        return {"outcome": outcome, "new": 0, "merged": 0, "detail": detail}
    counts = {"new": 0, "merged": 0}
    for item in items:
        if not source["may_store_abstract"]:
            item["abstract"] = None
        counts[save(db, source["source_id"], item, fetched_from)] += 1
    # The fetcher's note travels even on a successful run. Without this, a source that returned six records and failed
    # on seven others reported only "6 new" -- and seven editions that would not download disappeared from the report.
    detail = f"{counts['new']} new, {counts['merged']} already held"
    if note:
        detail += f"; {note}"
    db.execute("INSERT OR REPLACE INTO harvest_state VALUES (?,?,?,?,?,?)",
               (source["source_id"], started, datetime.now(UTC).date().isoformat(), len(items), "working", detail))
    db.commit()
    log(f"  {source['name']}: {len(items)} fetched, {counts['new']} new, {counts['merged']} already held")
    return {"outcome": "working", "new": counts["new"], "merged": counts["merged"], "detail": fetched_from, "note": note}


def write_report(db, path, results, probes):
    rows = db.execute("SELECT COUNT(*) FROM records").fetchone()[0]
    links = db.execute("SELECT COUNT(*) FROM record_sources").fetchone()[0]
    shared = db.execute("SELECT COUNT(*) FROM (SELECT record_key FROM record_sources GROUP BY record_key HAVING COUNT(*) > 1)").fetchone()[0]
    withheld = db.execute("SELECT COUNT(*) FROM records WHERE abstract_withheld = 1").fetchone()[0]
    kept = db.execute("SELECT COUNT(*) FROM records WHERE abstract IS NOT NULL AND abstract != ''").fetchone()[0]
    lines = [
        "# Research sources: what was actually fetched",
        "",
        f"Run from this cloud container on {now()}. Written by `tools/harvest_sources.py`; every number below is counted",
        "from the database that run produced, not written by hand.",
        "",
        f"**{rows} distinct records**, reached by **{links}** source-to-record links, of which **{shared}** records were",
        f"seen by more than one source and merged. Abstract text kept for **{kept}** records; withheld for **{withheld}**",
        "where the licence does not clearly allow a third party to keep it.",
        "",
        "## Sources that are working",
        "",
        "A source is called working only where a real fetch returned records and they were stored. \"Up to date\" means it",
        "was asked what is new since the last run and answered nothing, which is the system working, not a failure.",
        "",
        "| Source | Outcome | New | Already held | API |",
        "|---|---|---|---|---|",
    ]
    trouble = []
    for source in SOURCES:
        got = results.get(source["source_id"], {})
        mark = {"working": "**working**", "up_to_date": "**working** (up to date)", "no_records": "no records",
                "failed": "failed", "skipped": "not run"}.get(got.get("outcome", "skipped"))
        lines.append(f"| {source['name']} | {mark} | {got.get('new', 0)} | {got.get('merged', 0)} | `{source['api_base']}` |")
        if got.get("note"):
            trouble.append(f"- **{source['name']}** — {got['note']}")
    if trouble:
        lines += ["", "### What went wrong inside a working source", "",
                  "A source can answer and still fail on part of what was asked. That is said here, not hidden behind",
                  "the count above.", "", *trouble]
    lines += ["", "## Sources that are not harvested, and why", "",
              "Each was probed in this run. None is called integrated, and none is harvested.", "",
              "| Source | Probed | Why not |", "|---|---|---|"]
    for entry in NOT_HARVESTED:
        state, detail = probes.get(entry["source_id"], ("not probed", ""))
        lines.append(f"| {entry['name']} | {state} ({detail}) | {entry['why']} |")
    lines += ["", "## What is still to be asked for", ""]
    for entry in NOT_HARVESTED:
        if entry["next_step"] != "None. Keep out of the evidence lanes.":
            lines.append(f"- **{entry['name']}** — {entry['next_step']}")
    lines += ["", "## How a record is kept", "",
              "- **Duplicates** merge on DOI, else PMID, else a normalised title and year. The merge keeps one row per",
              "  source in `record_sources`, so merging never loses which source saw it or the URL it came from.",
              "- **Updates** are incremental: each source's last run is stored in `harvest_state`, and the next run asks",
              "  only for what is new since then. Re-running does not refetch what is already held.",
              "- **Citation**: every record carries its source, that source's own record id, and the exact API URL.",
              "- **Licence**: abstract text is kept only where the source's terms allow it AND the record itself names",
              "  an open licence. Everything else keeps metadata and is marked `abstract_withheld`.",
              "", "## What this does not claim", "",
              "- Nothing here is wired into the answer lanes yet. This harvests and stores; the page still reads the",
              "  pilot index and the live PubMed call.",
              "- A source that answered in this run may still rate-limit or change. The outcome above is this run's.",
              "- `ccras.nic.in` and `dravya.ccras.res.in` failed from **this** container. That is evidence about this",
              "  network path, not proof that the sites are down.", ""]
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines))
    return rows, links, shared


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--db", default=DB_DEFAULT)
    parser.add_argument("--source", action="append", help="only this source id; may be repeated")
    parser.add_argument("--limit", type=int, default=25, help="records per source in this run")
    parser.add_argument("--since", help="YYYY-MM-DD; overrides the stored watermark")
    parser.add_argument("--probe-only", action="store_true", help="probe the sources that are not harvested, fetch nothing")
    parser.add_argument("--report", help="write a Markdown report here")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    def log(message):
        if not args.quiet:
            print(message, file=sys.stderr)

    db = open_db(args.db)
    for source in SOURCES:
        db.execute("INSERT OR REPLACE INTO sources VALUES (?,?,?,?,?,?,?,?,?,?)",
                   (source["source_id"], source["name"], source["api_base"], source["api_docs"], source["licence"],
                    source["licence_url"], int(source["may_store_abstract"]), "documented_public_api", now(), ""))

    log("Probing the sources that are not harvested:")
    probes = {}
    for entry in NOT_HARVESTED:
        state, detail = probe(entry)
        probes[entry["source_id"]] = (state, detail)
        db.execute("INSERT OR REPLACE INTO sources VALUES (?,?,?,?,?,?,?,?,?,?)",
                   (entry["source_id"], entry["name"], None, None, None, None, 0, state, now(), entry["why"]))
        log(f"  {entry['name']}: {state} ({detail})")
    db.commit()

    results = {}
    if not args.probe_only:
        log("Fetching:")
        for source in SOURCES:
            if args.source and source["source_id"] not in args.source:
                results[source["source_id"]] = {"outcome": "skipped", "new": 0, "merged": 0}
                continue
            results[source["source_id"]] = harvest(db, source, args.limit, args.since, log)

    if args.report:
        rows, links, shared = write_report(db, args.report, results, probes)
        log(f"Report written: {args.report} ({rows} records, {links} links, {shared} merged)")
    db.commit()
    db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
