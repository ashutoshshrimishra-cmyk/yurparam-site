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
CREATE TABLE IF NOT EXISTS entities (
  entity_key TEXT PRIMARY KEY, kind TEXT, external_id TEXT, name TEXT, description TEXT,
  formula TEXT, smiles TEXT, inchikey TEXT, taxon_rank TEXT, lineage TEXT,
  trial_status TEXT, trial_phase TEXT, licence TEXT, first_seen TEXT, last_seen TEXT, data TEXT);
CREATE TABLE IF NOT EXISTS entity_sources (
  entity_key TEXT, source_id TEXT, source_record_id TEXT, fetched_from TEXT, fetched_at TEXT,
  PRIMARY KEY (entity_key, source_id));
CREATE INDEX IF NOT EXISTS entities_inchikey ON entities(inchikey);
CREATE INDEX IF NOT EXISTS entities_kind ON entities(kind);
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


# A compound reached from four sources is one compound. The InChIKey is the standard identifier for exactly that, so
# it decides; where a source gives none, its own accession does, and a name is the last resort. For everything else
# the source's own identifier IS the shared one -- a MONDO id, an NCT number, an NCBI taxid.
def entity_key(kind, item):
    if kind == "compound":
        for prefix, field in (("inchikey", "inchikey"), ("chembl", "chembl_id"), ("cid", "cid"), ("wikidata", "wikidata")):
            value = str(item.get(field) or "").strip()
            if value:
                return f"{prefix}:{value.lower()}"
        return "compound-name:" + norm_title(item.get("name"))
    external = str(item.get("external_id") or "").strip()
    if external:
        return f"{kind}:{external.lower()}"
    return f"{kind}-name:" + norm_title(item.get("name"))


def save_entity(db, source_id, kind, item, fetched_from):
    """Upsert one entity and remember that this source saw it. Returns 'new' or 'merged'."""
    key = entity_key(kind, item)
    stamp = now()
    row = db.execute("SELECT entity_key FROM entities WHERE entity_key = ?", (key,)).fetchone()
    payload = json.dumps(item.get("data") or {}, ensure_ascii=False)[:4000]
    if row is None:
        db.execute(
            "INSERT INTO entities (entity_key, kind, external_id, name, description, formula, smiles, inchikey,"
            " taxon_rank, lineage, trial_status, trial_phase, licence, first_seen, last_seen, data)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (key, kind, item.get("external_id"), item.get("name"), item.get("description"), item.get("formula"),
             item.get("smiles"), item.get("inchikey"), item.get("taxon_rank"), item.get("lineage"),
             item.get("trial_status"), item.get("trial_phase"), item.get("licence"), stamp, stamp, payload))
        outcome = "new"
    else:
        # What this source knows and the stored row does not is filled in; nothing already stored is overwritten.
        db.execute(
            "UPDATE entities SET last_seen = ?, external_id = COALESCE(external_id, ?), name = COALESCE(name, ?),"
            " description = COALESCE(description, ?), formula = COALESCE(formula, ?), smiles = COALESCE(smiles, ?),"
            " inchikey = COALESCE(inchikey, ?), taxon_rank = COALESCE(taxon_rank, ?), lineage = COALESCE(lineage, ?),"
            " trial_status = COALESCE(trial_status, ?), trial_phase = COALESCE(trial_phase, ?),"
            " licence = CASE WHEN licence IS NULL OR licence = '' THEN ? ELSE licence END"
            " WHERE entity_key = ?",
            (stamp, item.get("external_id"), item.get("name"), item.get("description"), item.get("formula"),
             item.get("smiles"), item.get("inchikey"), item.get("taxon_rank"), item.get("lineage"),
             item.get("trial_status"), item.get("trial_phase"), item.get("licence"), key))
        # The stored fields are identity and are never overwritten. The data blob is different: it is what this
        # source sent on this run, and a later run may send more -- a trial's conditions, say, which the first run
        # did not carry. So its keys are merged over the stored ones. Without this an update can never add anything,
        # which is how a run that fetched richer records changed nothing at all.
        held = db.execute("SELECT data FROM entities WHERE entity_key = ?", (key,)).fetchone()[0]
        try:
            blob = json.loads(held or "{}")
        except ValueError:
            blob = {}
        blob.update(item.get("data") or {})
        db.execute("UPDATE entities SET data = ? WHERE entity_key = ?",
                   (json.dumps(blob, ensure_ascii=False)[:4000], key))
        outcome = "merged"
    db.execute(
        "INSERT OR REPLACE INTO entity_sources (entity_key, source_id, source_record_id, fetched_from, fetched_at)"
        " VALUES (?,?,?,?,?)",
        (key, source_id, str(item.get("source_record_id") or item.get("external_id") or ""), fetched_from, stamp))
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



# The eight sources below are asked about Ayurveda's own materia medica, not about "ayurveda" as a word: a chemical
# database has no such field. These are the plants and the compounds the classical texts name, so the question put to
# each source is one it can actually answer.
# The plants are the dravyas the classical texts name, by the binomial each source indexes them under. The list is
# what decides how large this harvest is: these sources are asked per name, so adding a name adds records.
PLANTS = ["Withania somnifera", "Curcuma longa", "Tinospora cordifolia", "Bacopa monnieri",
          "Azadirachta indica", "Ocimum tenuiflorum", "Asparagus racemosus", "Terminalia chebula",
          "Emblica officinalis", "Terminalia bellirica", "Commiphora wightii", "Boerhavia diffusa",
          "Phyllanthus niruri", "Glycyrrhiza glabra", "Piper longum", "Zingiber officinale",
          "Acorus calamus", "Saussurea lappa", "Aloe vera", "Centella asiatica",
          "Cyperus rotundus", "Picrorhiza kurroa", "Rubia cordifolia", "Trigonella foenum-graecum"]
# Two of those names are not what NCBI files the plant under, and the harvest found it: asked by scientific name,
# "Saussurea lappa" and "Picrorhiza kurroa" matched nothing while 22 of 24 did. NCBI holds the first as Dolomiaea
# costus (txid324593) and spells the second with two o's (txid195120). The classical name is kept as the name a
# question would use; the taxonomy source is asked under the name it actually files.
PLANT_SYNONYMS = {"Saussurea lappa": "Dolomiaea costus", "Picrorhiza kurroa": "Picrorhiza kurrooa"}

COMPOUNDS = ["withaferin A", "curcumin", "bacoside A", "azadirachtin", "piperine", "guggulsterone",
             "asiaticoside", "glycyrrhizin", "gingerol", "berberine", "andrographolide", "boswellic acid",
             "picroside I", "gallic acid", "ellagic acid", "quercetin"]
DISEASES = ["rheumatoid arthritis", "diabetes mellitus", "psoriasis", "bronchial asthma",
            "osteoarthritis", "irritable bowel syndrome", "non-alcoholic fatty liver disease",
            "generalized anxiety disorder", "iron deficiency anemia", "chronic kidney disease"]


def fetch_opentargets(limit, since):
    """Open Targets Platform, GraphQL. Asked which drugs, targets and diseases it knows for each plant and compound."""
    url = "https://api.platform.opentargets.org/api/v4/graphql"
    query = ("query Find($q: String!, $n: Int!) { search(queryString: $q, entityNames: [\"drug\", \"target\", "
             "\"disease\"], page: {index: 0, size: $n}) { hits { id name entity description } } }")
    items = []
    asked = 0
    for term in (COMPOUNDS + PLANTS):
        if len(items) >= limit:
            break
        body = json.dumps({"query": query, "variables": {"q": term, "n": 5}}).encode()
        request = urllib.request.Request(url, data=body, headers={
            "User-Agent": AGENT, "Content-Type": "application/json", "Accept": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=45) as response:
                data = json.loads(response.read().decode("utf-8", "replace"))
        except Exception as error:                     # noqa: BLE001
            return items, url, f"{type(error).__name__}: {error}"
        asked += 1
        for hit in (data.get("data", {}).get("search", {}) or {}).get("hits", []):
            items.append({"kind": hit.get("entity") or "target", "external_id": hit.get("id"),
                          "name": hit.get("name"), "description": hit.get("description"),
                          "chembl_id": hit.get("id") if str(hit.get("id", "")).startswith("CHEMBL") else None,
                          "source_record_id": hit.get("id"), "licence": "CC0 1.0",
                          "data": {"asked_for": term, "entity": hit.get("entity")}})
    return items[:limit], url, "" if items else f"{asked} term(s) asked, nothing matched"


def fetch_mondo(limit, since):
    """MONDO disease ontology, through the EBI's Ontology Lookup Service. MONDO itself is CC BY 4.0."""
    items = []
    last = ""
    for term in DISEASES:
        if len(items) >= limit:
            break
        last = ("https://www.ebi.ac.uk/ols4/api/search?"
                + urllib.parse.urlencode({"q": term, "ontology": "mondo", "rows": 5, "exact": "false"}))
        status, body, error = get(last)
        if status != 200:
            return items, last, error or f"HTTP {status}"
        for doc in json.loads(body).get("response", {}).get("docs", []):
            items.append({"kind": "disease", "external_id": doc.get("obo_id") or doc.get("short_form"),
                          "name": doc.get("label"), "description": "; ".join(doc.get("description") or [])[:900],
                          "source_record_id": doc.get("obo_id"), "licence": "CC BY 4.0",
                          "data": {"asked_for": term, "iri": doc.get("iri")}})
    return items[:limit], last, "" if items else "nothing matched"


def fetch_chembl(limit, since):
    """ChEMBL, at the EBI. Molecules looked up by the names the compounds are known under."""
    items = []
    last = ""
    for name in COMPOUNDS:
        if len(items) >= limit:
            break
        last = ("https://www.ebi.ac.uk/chembl/api/data/molecule/search.json?"
                + urllib.parse.urlencode({"q": name, "limit": 3}))
        status, body, error = get(last)
        if status != 200:
            return items, last, error or f"HTTP {status}"
        for mol in json.loads(body).get("molecules", []):
            structures = mol.get("molecule_structures") or {}
            properties = mol.get("molecule_properties") or {}
            items.append({"kind": "compound", "external_id": mol.get("molecule_chembl_id"),
                          "chembl_id": mol.get("molecule_chembl_id"), "name": mol.get("pref_name") or name,
                          "inchikey": structures.get("standard_inchi_key"),
                          "smiles": structures.get("canonical_smiles"),
                          "formula": properties.get("full_molformula"),
                          "description": f"Max phase {mol.get('max_phase')}" if mol.get("max_phase") is not None else None,
                          "source_record_id": mol.get("molecule_chembl_id"), "licence": "CC BY-SA 3.0",
                          "data": {"asked_for": name, "max_phase": mol.get("max_phase")}})
    return items[:limit], last, "" if items else "nothing matched"


def fetch_pubchem(limit, since):
    """PubChem, through NCBI's own E-utilities (db=pccompound), not PUG REST.

    PUG REST answers HTTP 503 PUGREST.ServerBusy to every request from this container -- by name, by CID, fast or
    slow, three tries apart -- while PubChem's other interfaces answer 200. So the name-to-CID lookup goes through
    E-utilities instead, which is NCBI's own documented API for the same database and returns more in one call:
    esearch on "<name>"[CompleteSynonym] for the exact compound, then esummary for its identifiers. The bare
    [synonym] field returns 141 loosely related compounds for curcumin; [CompleteSynonym] returns the one.
    """
    items = []
    last = ""
    missing = []
    for name in COMPOUNDS:
        if len(items) >= limit:
            break
        search = ("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi?"
                  + urllib.parse.urlencode({"db": "pccompound", "term": f'"{name}"[CompleteSynonym]',
                                            "retmax": 2, "retmode": "json"}))
        status, body, error = get(search)
        if status != 200:
            return items, search, error or f"HTTP {status}"
        ids = json.loads(body).get("esearchresult", {}).get("idlist", [])
        if not ids:
            missing.append(name)
            continue
        last = ("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi?"
                + urllib.parse.urlencode({"db": "pccompound", "id": ",".join(ids), "retmode": "json"}))
        status, body, error = get(last)
        if status != 200:
            return items, last, error or f"HTTP {status}"
        result = json.loads(body).get("result", {})
        for cid in ids:
            hit = result.get(cid) or {}
            if not hit:
                continue
            items.append({"kind": "compound", "external_id": f"CID{cid}", "cid": cid,
                          "name": name, "inchikey": hit.get("inchikey"),
                          "smiles": hit.get("canonicalsmiles"), "formula": hit.get("molecularformula"),
                          "description": f"Molecular weight {hit.get('molecularweight')}" if hit.get("molecularweight") else None,
                          "source_record_id": cid,
                          "licence": "PubChem data is in the public domain; depositor-supplied data may differ",
                          "data": {"asked_for": name, "molecular_weight": hit.get("molecularweight"),
                                   "iupac_name": hit.get("iupacname")}})
    note = "" if items else "no compound matched an exact synonym"
    if missing:
        note = (note + "; " if note else "") + f"{len(missing)} not found by exact synonym ({', '.join(missing[:4])})"
    return items[:limit], last, note


def fetch_lotus(limit, since):
    """LOTUS natural products. Its simple search is NOT paginated -- a broad word returns tens of megabytes -- so it
    is asked by compound name, which returns a small answer."""
    items = []
    last = ""
    for name in COMPOUNDS:
        if len(items) >= limit:
            break
        last = "https://lotus.naturalproducts.net/api/search/simple?" + urllib.parse.urlencode({"query": name})
        status, body, error = get(last, timeout=90)
        if status != 200:
            return items, last, error or f"HTTP {status}"
        data = json.loads(body)
        for product in (data.get("naturalProducts") or [])[:3]:
            items.append({"kind": "compound", "external_id": product.get("identifier") or product.get("inchikey"),
                          "wikidata": product.get("wikidata_id") or product.get("wikidata"),
                          "name": product.get("name") or name, "inchikey": product.get("inchikey"),
                          "smiles": product.get("canonical_smiles") or product.get("smiles"),
                          "formula": product.get("molecular_formula"),
                          "description": None, "source_record_id": product.get("identifier"),
                          "licence": "CC0 1.0", "data": {"asked_for": name, "total_for_query": data.get("totalCount")}})
    return items[:limit], last, "" if items else "nothing matched"


def fetch_clinicaltrials(limit, since):
    """ClinicalTrials.gov API v2. A plain term search returns studies that only mention the word, so the search is
    pinned to the intervention field with AREA[InterventionName]."""
    params = {"query.term": "AREA[InterventionName]ayurveda", "pageSize": min(limit, 50),
              "fields": "NCTId,BriefTitle,OverallStatus,Phase,StudyType,Condition,InterventionName,StartDate"}
    url = "https://clinicaltrials.gov/api/v2/studies?" + urllib.parse.urlencode(params)
    status, body, error = get(url)
    if status != 200:
        return [], url, error or f"HTTP {status}"
    items = []
    for study in json.loads(body).get("studies", []):
        section = study.get("protocolSection", {})
        ident = section.get("identificationModule", {})
        design = section.get("designModule", {})
        items.append({
            "kind": "trial", "external_id": ident.get("nctId"), "name": ident.get("briefTitle"),
            "description": "; ".join((section.get("conditionsModule") or {}).get("conditions") or [])[:900] or None,
            "trial_status": (section.get("statusModule") or {}).get("overallStatus"),
            "trial_phase": ", ".join(design.get("phases") or []) or design.get("studyType"),
            "source_record_id": ident.get("nctId"),
            "licence": "ClinicalTrials.gov: free to use with attribution to the NLM",
            "data": {"study_type": design.get("studyType"),
                     # A reader asks "any trial for psoriasis?", not the trial's own title, so the conditions it
                     # studies are what must reach it.
                     "terms": (section.get("conditionsModule") or {}).get("conditions") or []}})
    return items, url, "" if items else "nothing matched"


def fetch_ncbi_taxonomy(limit, since):
    """NCBI Taxonomy, through the same E-utilities used for PubMed: esearch for the taxid, esummary for the record."""
    items = []
    last = ""
    unmatched = []
    for plant in PLANTS:
        if len(items) >= limit:
            break
        filed_as = PLANT_SYNONYMS.get(plant, plant)
        search = ("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi?"
                  + urllib.parse.urlencode({"db": "taxonomy", "term": f'"{filed_as}"[Scientific Name]', "retmode": "json"}))
        status, body, error = get(search)
        if status != 200:
            return items, search, error or f"HTTP {status}"
        ids = json.loads(body).get("esearchresult", {}).get("idlist", [])
        if not ids:
            # Not a failure of the source: the name this project uses is not the name NCBI files. Say which.
            unmatched.append(plant)
            continue
        last = ("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi?"
                + urllib.parse.urlencode({"db": "taxonomy", "id": ",".join(ids[:3]), "retmode": "json"}))
        status, body, error = get(last)
        if status != 200:
            return items, last, error or f"HTTP {status}"
        result = json.loads(body).get("result", {})
        for taxid in ids[:3]:
            hit = result.get(taxid) or {}
            items.append({"kind": "taxon", "external_id": f"txid{taxid}", "name": hit.get("scientificname") or plant,
                          "description": hit.get("commonname") or None, "taxon_rank": hit.get("rank"),
                          "lineage": hit.get("division"), "source_record_id": taxid,
                          "licence": "NCBI: public domain, with attribution requested",
                          "data": {"asked_for": plant, "genus": hit.get("genus"), "species": hit.get("species"),
                                   "terms": [plant, filed_as] if filed_as != plant else [plant],
                                   "filed_as": filed_as if filed_as != plant else None}})
    note = "" if items else "no plant matched a scientific name"
    if unmatched:
        note = ((note + "; ") if note else "") + (
            f"{len(unmatched)} name(s) matched no scientific name at NCBI ({', '.join(unmatched)}); "
            "that is a naming difference, not a dead source")
    return items[:limit], last, note


def fetch_sarit(limit, since):
    """SARIT, the Search and Retrieval of Indic Texts corpus: TEI editions from the project's own repository.
    Only the two editions this repository has already cleared are fetched; the corpus holds more, and taking them
    needs the same licence decision the others got, not a guess."""
    cleared = []
    with open(CLASSICAL, encoding="utf-8") as handle:
        for source in json.load(handle).get("sources", []):
            lane = source.get("licence_lane") or {}
            if "SARIT" in str(source.get("repository") or "") and lane.get("status") == "cleared" and lane.get("redistribution_allowed"):
                cleared.append(source)
    items = []
    last = ""
    failed = []
    for source in cleared[:limit]:
        last = source["url"]
        status, body, error = get(last, accept="application/xml", timeout=90)
        if status != 200:
            failed.append(f"{source['source_id']}: {error or f'HTTP {status}'}")
            continue
        items.append({"kind": "text", "external_id": source["source_id"], "name": f"{source.get('work')} (SARIT)",
                      "description": f"{len(re.findall(r'<lg\b|<l\b', body))} verse lines; {len(body)} bytes of TEI",
                      "source_record_id": source["source_id"],
                      "licence": str((source.get("licence_lane") or {}).get("scope") or "cleared"),
                      "data": {"repository": source.get("repository"), "attribution": source.get("attribution")}})
    note = "" if items else "no SARIT edition could be fetched"
    if failed:
        note = (note + "; " if note else "") + f"{len(failed)} did not download ({'; '.join(failed[:3])})"
    return items, last, note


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

    # The eight named sources. These hold entities -- compounds, diseases, targets, trials, taxa, texts -- not papers,
    # so they are stored in the entities table and merged on the identifier that is shared across sources.
    {"source_id": "open_targets", "name": "Open Targets Platform", "fetch": fetch_opentargets, "entities": True,
     "api_base": "https://api.platform.opentargets.org/api/v4/graphql",
     "api_docs": "https://platform-docs.opentargets.org/data-access/graphql-api",
     "licence": "CC0 1.0", "licence_url": "https://platform-docs.opentargets.org/licence",
     "may_store_abstract": False},
    {"source_id": "mondo", "name": "MONDO disease ontology (via EBI OLS)", "fetch": fetch_mondo, "entities": True,
     "api_base": "https://www.ebi.ac.uk/ols4/api", "api_docs": "https://www.ebi.ac.uk/ols4/help",
     "licence": "CC BY 4.0", "licence_url": "https://mondo.monarchinitiative.org/", "may_store_abstract": False},
    {"source_id": "chembl", "name": "ChEMBL", "fetch": fetch_chembl, "entities": True,
     "api_base": "https://www.ebi.ac.uk/chembl/api/data",
     "api_docs": "https://chembl.gitbook.io/chembl-interface-documentation/web-services",
     "licence": "CC BY-SA 3.0", "licence_url": "https://chembl.gitbook.io/chembl-interface-documentation/about",
     "may_store_abstract": False},
    {"source_id": "lotus", "name": "LOTUS natural products", "fetch": fetch_lotus, "entities": True,
     "api_base": "https://lotus.naturalproducts.net/api", "api_docs": "https://lotus.naturalproducts.net/",
     "licence": "CC0 1.0", "licence_url": "https://lotus.naturalproducts.net/", "may_store_abstract": False},
    {"source_id": "pubchem", "name": "PubChem (via NCBI E-utilities, db=pccompound)", "fetch": fetch_pubchem, "entities": True,
     "api_base": "https://eutils.ncbi.nlm.nih.gov/entrez/eutils",
     "api_docs": "https://www.ncbi.nlm.nih.gov/books/NBK25501/",
     "licence": "Public domain; depositor-supplied data may carry its own terms",
     "licence_url": "https://www.ncbi.nlm.nih.gov/home/about/policies/", "may_store_abstract": False},
    {"source_id": "clinicaltrials_gov", "name": "ClinicalTrials.gov", "fetch": fetch_clinicaltrials, "entities": True,
     "api_base": "https://clinicaltrials.gov/api/v2", "api_docs": "https://clinicaltrials.gov/data-api/api",
     "licence": "Free to use with attribution to the NLM",
     "licence_url": "https://clinicaltrials.gov/about-site/terms-conditions", "may_store_abstract": False},
    {"source_id": "ncbi_taxonomy", "name": "NCBI Taxonomy", "fetch": fetch_ncbi_taxonomy, "entities": True,
     "api_base": "https://eutils.ncbi.nlm.nih.gov/entrez/eutils",
     "api_docs": "https://www.ncbi.nlm.nih.gov/books/NBK25501/",
     "licence": "Public domain, with attribution requested",
     "licence_url": "https://www.ncbi.nlm.nih.gov/home/about/policies/", "may_store_abstract": False},
    {"source_id": "sarit", "name": "SARIT (Search and Retrieval of Indic Texts)", "fetch": fetch_sarit, "entities": True,
     "api_base": "https://raw.githubusercontent.com/sarit/SARIT-corpus",
     "api_docs": "rag/classical_sources.json", "licence": "Per edition, from licence_lane in rag/classical_sources.json",
     "licence_url": "https://creativecommons.org/licenses/", "may_store_abstract": False},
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
        if source.get("entities"):
            counts[save_entity(db, source["source_id"], item.get("kind", "entity"), item, fetched_from)] += 1
            continue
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
    kinds = db.execute("SELECT kind, COUNT(*) FROM entities GROUP BY kind ORDER BY 2 DESC").fetchall()
    things = db.execute("SELECT COUNT(*) FROM entities").fetchone()[0]
    thing_links = db.execute("SELECT COUNT(*) FROM entity_sources").fetchone()[0]
    thing_shared = db.execute("SELECT COUNT(*) FROM (SELECT entity_key FROM entity_sources GROUP BY entity_key HAVING COUNT(*) > 1)").fetchone()[0]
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
    if things:
        lines += ["", "## What was stored besides papers", "",
                  f"The compound, disease, target, trial, taxon and text sources hold **{things} things**, reached by",
                  f"**{thing_links}** source-to-thing links, of which **{thing_shared}** were seen by more than one source.", "",
                  "| Kind | Stored |", "|---|---|"]
        lines += [f"| {kind} | {count} |" for kind, count in kinds]
        merged = db.execute(
            "SELECT e.name, e.formula, GROUP_CONCAT(s.source_id, ', ') FROM entities e"
            " JOIN entity_sources s USING(entity_key) GROUP BY e.entity_key HAVING COUNT(*) > 1"
            " ORDER BY COUNT(*) DESC, e.name").fetchall()
        if merged:
            lines += ["", "A compound reached from several sources is **one** compound. The InChIKey decides, which is",
                      "what that identifier is for; the citation for each source is kept beside it.", "",
                      "| Compound | Formula | Seen by |", "|---|---|---|"]
            lines += [f"| {name} | `{formula or ''}` | {sources} |" for name, formula, sources in merged]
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


# ---------------------------------------------------------------------------- the deployable export
# A serverless function cannot read the database: it is not deployed, and the filesystem it would sit on is read-only.
# So the harvest is exported to one bounded JSON file that ships with the deployment and that api/harvest_lane.mjs
# reads. Only what a page may show goes in: a name, an identifier, a licence and a link. No abstract text.

EXPORT_MAX = 2000


def export_for_site(db, path, limit=EXPORT_MAX):
    """Write the facts the answer lanes may cite. Returns how many went in."""
    terms = {}
    about = {}
    facts = []
    rows = db.execute(
        "SELECT e.entity_key, e.kind, e.external_id, e.name, e.description, e.formula, e.inchikey, e.taxon_rank,"
        " e.trial_status, e.trial_phase, e.licence, e.data FROM entities e ORDER BY e.kind, e.name LIMIT ?",
        (limit,)).fetchall()
    for (key, kind, external_id, name, description, formula, inchikey, rank, status, phase, licence, data) in rows:
        try:
            payload = json.loads(data or "{}")
        except ValueError:
            payload = {}
        sources = db.execute(
            "SELECT source_id, source_record_id FROM entity_sources WHERE entity_key = ? ORDER BY source_id", (key,)
        ).fetchall()
        fact = {
            "kind": kind, "id": external_id, "name": name,
            "detail": (description or "")[:300] or None,
            "formula": formula, "inchikey": inchikey, "rank": rank,
            "status": status, "phase": phase, "licence": licence,
            "sources": [{"source": source_id, "record": record} for source_id, record in sources],
        }
        at = len(facts)
        facts.append({k: v for k, v in fact.items() if v})
        # The words a question would have to use to reach this fact: what the source was asked for, and the name.
        # Two maps, kept apart on purpose. "terms" is what the thing IS -- the name, and the word the source was
        # asked for; a question has to contain it. "about" is what a record is ABOUT -- a trial's conditions as the
        # registry writes them, "type 2 diabetes mellitus (t2dm)", which a question asking about "type 2 diabetes"
        # does not contain, so there a phrase of the question is looked for inside the term instead.
        # They must not be merged: a trial's TITLE contains "trial of ayurveda", and matching a phrase inside titles
        # made a question about psoriasis return a coronary artery disease trial.
        for word in {str(payload.get("asked_for") or ""), str(name or "")}:
            word = word.strip().lower()
            # A 300-character IUPAC name is not a word any question uses, and it would bloat the file for nothing.
            if 2 < len(word) <= 60:
                terms.setdefault(word, []).append(at)
        for word in (payload.get("terms") or [])[:12]:
            word = str(word).strip().lower()
            if 2 < len(word) <= 80:
                about.setdefault(word, []).append(at)
    body = {
        "note": "Facts harvested by tools/harvest_sources.py and exported for the answer lanes. A name, an identifier, "
                "a licence and the sources that hold it -- never abstract text. Rebuilt by the harvest; do not edit by hand.",
        "generated": now(),
        "source_licences": {
            source["source_id"]: {"name": source["name"], "licence": source["licence"], "docs": source["api_docs"]}
            for source in SOURCES
        },
        "terms": {word: sorted(set(at)) for word, at in sorted(terms.items())},
        "about": {word: sorted(set(at)) for word, at in sorted(about.items())},
        "facts": facts,
    }
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(body, handle, ensure_ascii=False, indent=1, sort_keys=False)
        handle.write("\n")
    return len(facts)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--db", default=DB_DEFAULT)
    parser.add_argument("--source", action="append", help="only this source id; may be repeated")
    parser.add_argument("--limit", type=int, default=25, help="records per source in this run")
    parser.add_argument("--since", help="YYYY-MM-DD; overrides the stored watermark")
    parser.add_argument("--probe-only", action="store_true", help="probe the sources that are not harvested, fetch nothing")
    parser.add_argument("--report", help="write a Markdown report here")
    parser.add_argument("--export", help="write the deployable facts file here, e.g. api/data/harvest_index.json")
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

    if args.export:
        count = export_for_site(db, args.export)
        log(f"Exported {count} fact(s) for the answer lanes: {args.export}")
    if args.report:
        rows, links, shared = write_report(db, args.report, results, probes)
        log(f"Report written: {args.report} ({rows} records, {links} links, {shared} merged)")
    db.commit()
    db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
