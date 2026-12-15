"""Clients for four literature databases: PubMed, Europe PMC, Crossref and OpenAlex.

Each client reads one query page by page and returns plain records. All network access goes
through one injectable ``fetch(url, params, kind, timeout)`` function, so tests use canned
responses and never touch the network.

Europe PMC follows the public ``/search`` contract (``resultType=core``, ``pageSize``,
``cursorMark``). PubMed uses E-utilities (esearch, then efetch XML). Crossref pages with
``offset``; OpenAlex with ``page``.

Politeness: no contact address is built in. Set ``ANVESHA_CONTACT_EMAIL`` (sent as ``mailto``
and in the User-Agent) and ``NCBI_API_KEY`` in the environment of the server if you have them.
"""

from __future__ import annotations

import html
import os
import re
import threading
import time
import xml.etree.ElementTree as ET
from typing import Any, Callable, Mapping, Sequence

Fetcher = Callable[..., Any]

EPMC_URL = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
PUBMED_SEARCH = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
PUBMED_FETCH = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
CROSSREF_URL = "https://api.crossref.org/works"
OPENALEX_URL = "https://api.openalex.org/works"
RETRY_STATUS = {429, 500, 502, 503, 504}


class SourceError(RuntimeError):
    """A database could not be read (network, status code, or unreadable body)."""


class Throttle:
    """At most one request per ``interval`` seconds for one database (NCBI allows 3 per second without a key)."""

    def __init__(self, interval: float) -> None:
        self.interval = interval
        self._lock = threading.Lock()
        self._next = 0.0

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            delay = self._next - now
            self._next = max(now, self._next) + self.interval
        if delay > 0:
            time.sleep(delay)


def contact_email() -> str | None:
    return (os.environ.get("ANVESHA_CONTACT_EMAIL") or "").strip() or None


def http_fetch(url: str, params: Mapping[str, Any], kind: str = "json", timeout: float = 14.0, retries: int = 1) -> Any:
    """GET with one retry on 429 / 5xx. ``kind`` is ``json`` or ``text``."""
    import requests

    email = contact_email()
    agent = "anvesha-literature/1.0 (research prototype" + (f"; mailto:{email}" if email else "") + ")"
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            response = requests.get(url, params=dict(params), headers={"User-Agent": agent}, timeout=timeout)
        except requests.RequestException as error:
            last = SourceError(f"{type(error).__name__}")
        else:
            if response.status_code in RETRY_STATUS and attempt < retries:
                try:
                    wait = float(response.headers.get("Retry-After", "1"))
                except ValueError:
                    wait = 1.0
                time.sleep(min(max(wait, 0.2), 2.0))
                last = SourceError(f"HTTP {response.status_code}")
                continue
            if response.status_code != 200:
                raise SourceError(f"HTTP {response.status_code}")
            try:
                return response.json() if kind == "json" else response.text
            except ValueError as error:
                raise SourceError("unreadable response body") from error
        if attempt < retries:
            time.sleep(0.5)
    raise last or SourceError("request failed")


# ---- small helpers -------------------------------------------------------------------------------


def blank_record(source: str) -> dict[str, Any]:
    return {
        "title": None, "year": None, "journal": None, "authors": None, "doi": None, "pmid": None, "pmcid": None,
        "url": None, "abstract": None, "publication_types": [], "mesh": [], "keywords": [], "open_access": None,
        "language": None, "sources": [source], "queries": [],
    }


def clean_text(value: Any) -> str | None:
    if value is None:
        return None
    text = re.sub(r"<[^>]+>", " ", html.unescape(str(value)))
    text = " ".join(text.split())
    return text or None


def normalise_doi(value: Any) -> str | None:
    text = str(value or "").strip()
    text = re.sub(r"^(https?://)?(dx\.)?doi\.org/", "", text, flags=re.IGNORECASE).strip().lower()
    return text if re.fullmatch(r"10\.\d{4,9}/\S+", text) else None


def year_of(value: Any) -> int | None:
    match = re.search(r"(1[5-9]\d\d|20\d\d)", str(value or ""))
    return int(match.group(1)) if match else None


def author_string(names: Sequence[str], limit: int = 6) -> str | None:
    names = [n for n in names if n]
    if not names:
        return None
    return ", ".join(names[:limit]) + (" et al." if len(names) > limit else "")


def as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else ([] if value in (None, "") else [value])


# ---- Europe PMC ----------------------------------------------------------------------------------


def parse_europepmc(item: Mapping[str, Any]) -> dict[str, Any]:
    record = blank_record("Europe PMC")
    journal = item.get("journalTitle") or ((item.get("journalInfo") or {}).get("journal") or {}).get("title")
    record.update(
        title=clean_text(item.get("title")), year=year_of(item.get("pubYear") or item.get("firstPublicationDate")),
        journal=clean_text(journal), authors=clean_text(item.get("authorString")), doi=normalise_doi(item.get("doi")),
        pmid=str(item["pmid"]) if item.get("pmid") else None, pmcid=item.get("pmcid") or None,
        abstract=clean_text(item.get("abstractText")), open_access=(item.get("isOpenAccess") == "Y") if item.get("isOpenAccess") else None,
        language=item.get("language"),
        publication_types=[clean_text(t) for t in as_list((item.get("pubTypeList") or {}).get("pubType")) if clean_text(t)],
        mesh=[clean_text(m.get("descriptorName")) for m in as_list((item.get("meshHeadingList") or {}).get("meshHeading"))
              if isinstance(m, dict) and clean_text(m.get("descriptorName"))],
        keywords=[clean_text(k) for k in as_list((item.get("keywordList") or {}).get("keyword")) if clean_text(k)],
    )
    if record["pmid"]:
        record["url"] = f"https://pubmed.ncbi.nlm.nih.gov/{record['pmid']}/"
    elif record["doi"]:
        record["url"] = f"https://doi.org/{record['doi']}"
    elif item.get("id") and item.get("source"):
        record["url"] = f"https://europepmc.org/article/{item['source']}/{item['id']}"
    return record


def search_europepmc(fetch: Fetcher, query: str, page_size: int, max_pages: int, timeout: float,
                     deadline: float, on_page: Callable[[], None] | None = None) -> dict[str, Any]:
    records: list[dict[str, Any]] = []
    cursor, total, pages, exhausted = "*", None, 0, False
    while pages < max_pages and time.monotonic() < deadline:
        params = {"query": query, "format": "json", "resultType": "core", "pageSize": page_size, "cursorMark": cursor}
        body = fetch(EPMC_URL, params, kind="json", timeout=timeout)
        pages += 1
        total = int(body.get("hitCount") or 0)
        items = as_list((body.get("resultList") or {}).get("result"))
        records += [parse_europepmc(item) for item in items if isinstance(item, dict)]
        next_cursor = body.get("nextCursorMark")
        if not items or not next_cursor or next_cursor == cursor or len(records) >= total:
            exhausted = True
            break
        cursor = next_cursor
    return {"records": records, "total": total, "pages": pages, "exhausted": exhausted}


# ---- PubMed --------------------------------------------------------------------------------------


def _text(element: ET.Element | None) -> str | None:
    return clean_text("".join(element.itertext())) if element is not None else None


def parse_pubmed_xml(xml_text: str) -> list[dict[str, Any]]:
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as error:
        raise SourceError("unreadable PubMed XML") from error
    out = []
    for article in root.iter("PubmedArticle"):
        record = blank_record("PubMed")
        medline = article.find("MedlineCitation")
        if medline is None:
            continue
        pmid = _text(medline.find("PMID"))
        data = medline.find("Article")
        if data is None:
            continue
        parts = [clean_text("".join(node.itertext())) for node in data.findall("Abstract/AbstractText")]
        names = []
        for author in data.findall("AuthorList/Author"):
            last, initials = _text(author.find("LastName")), _text(author.find("Initials"))
            if last:
                names.append(f"{last} {initials}".strip() if initials else last)
        doi = next((_text(node) for node in article.findall("PubmedData/ArticleIdList/ArticleId") if node.get("IdType") == "doi"), None)
        pubdate = data.find("Journal/JournalIssue/PubDate")
        year = year_of(_text(pubdate.find("Year")) if pubdate is not None and pubdate.find("Year") is not None
                       else _text(pubdate.find("MedlineDate")) if pubdate is not None else None)
        record.update(
            title=_text(data.find("ArticleTitle")), year=year, journal=_text(data.find("Journal/Title")),
            authors=author_string(names), doi=normalise_doi(doi), pmid=pmid,
            abstract=" ".join(p for p in parts if p) or None,
            publication_types=[t for t in (_text(n) for n in data.findall("PublicationTypeList/PublicationType")) if t],
            mesh=[t for t in (_text(n) for n in medline.findall("MeshHeadingList/MeshHeading/DescriptorName")) if t],
            keywords=[t for t in (_text(n) for n in medline.findall("KeywordList/Keyword")) if t],
            language=_text(data.find("Language")),
        )
        if pmid:
            record["url"] = f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/"
        out.append(record)
    return out


def search_pubmed(fetch: Fetcher, query: str, page_size: int, max_pages: int, timeout: float, deadline: float,
                  throttle: Throttle | None = None) -> dict[str, Any]:
    records: list[dict[str, Any]] = []
    total, pages, exhausted, start = None, 0, False, 0
    extra = {"api_key": os.environ["NCBI_API_KEY"]} if os.environ.get("NCBI_API_KEY") else {}
    email = contact_email()
    if email:
        extra["email"] = email
    while pages < max_pages and time.monotonic() < deadline:
        if throttle:
            throttle.wait()
        found = fetch(PUBMED_SEARCH, {"db": "pubmed", "term": query, "retmode": "json", "retmax": page_size, "retstart": start,
                                      "sort": "relevance", **extra}, kind="json", timeout=timeout)
        result = (found or {}).get("esearchresult") or {}
        total = int(result.get("count") or 0)
        ids = [str(i) for i in as_list(result.get("idlist"))]
        pages += 1
        if ids:
            if throttle:
                throttle.wait()
            xml_text = fetch(PUBMED_FETCH, {"db": "pubmed", "id": ",".join(ids), "retmode": "xml", **extra}, kind="text", timeout=timeout)
            records += parse_pubmed_xml(xml_text)
        start += len(ids)
        if not ids or start >= total:
            exhausted = True
            break
    return {"records": records, "total": total, "pages": pages, "exhausted": exhausted}


# ---- Crossref ------------------------------------------------------------------------------------


def parse_crossref(item: Mapping[str, Any]) -> dict[str, Any]:
    record = blank_record("Crossref")
    issued = ((item.get("issued") or item.get("published-print") or item.get("published-online") or {}).get("date-parts") or [[None]])[0]
    names = [f"{a.get('family', '')} {''.join(p[0] for p in str(a.get('given', '')).split())}".strip()
             for a in as_list(item.get("author")) if isinstance(a, dict) and (a.get("family") or a.get("name"))]
    doi = normalise_doi(item.get("DOI"))
    record.update(
        title=clean_text((as_list(item.get("title")) or [None])[0]), year=year_of(issued[0] if issued else None),
        journal=clean_text((as_list(item.get("container-title")) or [None])[0]), authors=author_string(names), doi=doi,
        abstract=clean_text(item.get("abstract")), keywords=[s for s in as_list(item.get("subject")) if isinstance(s, str)],
        publication_types=[str(item["type"])] if item.get("type") else [],
    )
    record["url"] = f"https://doi.org/{doi}" if doi else (item.get("URL") if str(item.get("URL") or "").startswith("https://") else None)
    return record


def search_crossref(fetch: Fetcher, query: str, page_size: int, max_pages: int, timeout: float, deadline: float) -> dict[str, Any]:
    records: list[dict[str, Any]] = []
    total, pages, exhausted, offset = None, 0, False, 0
    email = contact_email()
    while pages < max_pages and time.monotonic() < deadline:
        params = {"query.bibliographic": query, "rows": page_size, "offset": offset,
                  "select": "DOI,title,container-title,issued,author,abstract,type,subject,URL"}
        if email:
            params["mailto"] = email
        body = fetch(CROSSREF_URL, params, kind="json", timeout=timeout)
        message = (body or {}).get("message") or {}
        items = as_list(message.get("items"))
        total = int(message.get("total-results") or 0)
        pages += 1
        records += [parse_crossref(item) for item in items if isinstance(item, dict)]
        offset += len(items)
        if not items or offset >= total:
            exhausted = True
            break
    return {"records": records, "total": total, "pages": pages, "exhausted": exhausted}


# ---- OpenAlex ------------------------------------------------------------------------------------


def _inverted_abstract(index: Any) -> str | None:
    if not isinstance(index, dict) or not index:
        return None
    slots: dict[int, str] = {}
    for word, positions in index.items():
        for position in as_list(positions):
            if isinstance(position, int):
                slots[position] = word
    return " ".join(slots[i] for i in sorted(slots)) or None


def parse_openalex(item: Mapping[str, Any]) -> dict[str, Any]:
    record = blank_record("OpenAlex")
    location = item.get("primary_location") or {}
    names = [(a.get("author") or {}).get("display_name") for a in as_list(item.get("authorships")) if isinstance(a, dict)]
    pmid = re.search(r"(\d+)\s*$", str((item.get("ids") or {}).get("pmid") or ""))
    doi = normalise_doi(item.get("doi"))
    kinds = [str(item["type"])] if item.get("type") else []
    record.update(
        title=clean_text(item.get("title") or item.get("display_name")), year=year_of(item.get("publication_year")),
        journal=clean_text((location.get("source") or {}).get("display_name")), authors=author_string([n for n in names if n]),
        doi=doi, pmid=pmid.group(1) if pmid else None, abstract=_inverted_abstract(item.get("abstract_inverted_index")),
        publication_types=kinds, language=item.get("language"),
        keywords=[k.get("display_name") for k in as_list(item.get("keywords")) if isinstance(k, dict) and k.get("display_name")],
    )
    record["url"] = (f"https://pubmed.ncbi.nlm.nih.gov/{record['pmid']}/" if record["pmid"]
                     else f"https://doi.org/{doi}" if doi else None)
    return record


def search_openalex(fetch: Fetcher, expression: str, page_size: int, max_pages: int, timeout: float, deadline: float) -> dict[str, Any]:
    records: list[dict[str, Any]] = []
    total, pages, exhausted = None, 0, False
    email = contact_email()
    select = "id,doi,title,display_name,publication_year,type,primary_location,authorships,abstract_inverted_index,ids,keywords,language"
    while pages < max_pages and time.monotonic() < deadline:
        params = {"filter": f"title_and_abstract.search:{expression}", "per-page": page_size, "page": pages + 1,
                  "select": select, "sort": "relevance_score:desc"}
        if email:
            params["mailto"] = email
        body = fetch(OPENALEX_URL, params, kind="json", timeout=timeout)
        items = as_list((body or {}).get("results"))
        total = int(((body or {}).get("meta") or {}).get("count") or 0)
        pages += 1
        records += [parse_openalex(item) for item in items if isinstance(item, dict)]
        if not items or len(records) >= total:
            exhausted = True
            break
    return {"records": records, "total": total, "pages": pages, "exhausted": exhausted}
