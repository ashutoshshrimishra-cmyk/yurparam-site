#!/usr/bin/env python3
"""Build a hybrid FAISS + SQLite FTS5 Ayurveda literature index.

The initial corpus is fetched only from the Europe PMC REST API. Full text is
requested only for records that Europe PMC marks open access and that have a
PMCID; all other records use abstract metadata.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import logging
import os
import re
import sqlite3
import sys
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Iterator, Mapping, Sequence

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

EUROPE_PMC_API = "https://www.ebi.ac.uk/europepmc/webservices/rest"
DEFAULT_QUERY = "TITLE_ABS:(Ayurveda OR Ayurvedic OR Panchakarma OR Rasayana OR Prakriti)"
DEFAULT_MODEL = "intfloat/multilingual-e5-small"
DEFAULT_USER_AGENT = (
    "AyurParam-RAG/1.0 (+https://github.com/ashutoshshrimishra-cmyk/yurparam-site)"
)
# 1.1: chunk_aliases table, reuse_license / source_version / retrieved_at paper columns,
# licence-gated full text, pinned metadata fetched from arXiv instead of stored in JSON.
SCHEMA_VERSION = "1.1"
ARXIV_ATOM_API = "https://export.arxiv.org/api/query"
ARXIV_OAI_API = "https://oaipmh.arxiv.org/oai"
ARXIV_ID_RE = re.compile(r"^\d{4}\.\d{4,5}$")
ARXIV_VERSION_RE = re.compile(r"^v[1-9]\d*$")

# Commercial-deployment licence policy for indexing full text. Anything with
# non-commercial or no-derivatives terms, or with no recognisable licence, falls back
# to abstract metadata. Deny terms win even when an allowed phrase is also present.
LICENSE_DENY_RE = re.compile(
    r"non[\s-]?commercial|\bby[\s-]nc\b|\bnc[\s-]?(?:sa|nd)\b|no[\s-]?deriv|\bby[\s-]nd\b|/by-nc|/by-nd",
    re.IGNORECASE,
)
LICENSE_PATTERNS = (
    ("CC0-1.0", re.compile(r"\bcc[\s-]?0\b|\bcc[\s-]?zero\b|publicdomain/zero", re.IGNORECASE)),
    (
        "CC-BY-SA",
        re.compile(r"\bcc[\s-]*by[\s-]*sa\b|licenses/by-sa/|attribution[\s-]*share[\s-]*alike", re.IGNORECASE),
    ),
    ("CC-BY", re.compile(r"\bcc[\s-]*by\b|licenses/by/|creative commons attribution\b", re.IGNORECASE)),
)
EXCLUDED_JATS_TAGS = {
    "ack",
    "address",
    "aff",
    "author-notes",
    "bio",
    "contrib-group",
    "fn-group",
    "notes",
    "ref-list",
    "supplementary-material",
    "supplementary-materials",
    "table",
    "table-wrap",
    "table-wrap-group",
}

LOGGER = logging.getLogger("build_index")


@dataclass(frozen=True)
class Section:
    name: str
    text: str


@dataclass(frozen=True)
class Paper:
    paper_id: str
    source_url: str
    pmid: str | None
    pmcid: str | None
    doi: str | None
    title: str
    journal: str | None
    year: int | None
    author_string: str | None
    is_open_access: bool
    citation_count: int | None
    publication_type: str | None
    license: str | None
    content_source: str
    is_pinned: bool
    sections: list[Section]
    # Canonical licence ID when the licence permits commercial reuse, else None.
    reuse_license: str | None = None
    # Upstream version actually indexed (for example arXiv "v2") and when it was fetched.
    source_version: str | None = None
    retrieved_at: str | None = None


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    paper_id: str
    section: str
    text: str
    word_count: int
    # Other papers whose text produced exactly this chunk. The text is embedded once,
    # but every listed paper stays citable.
    alias_paper_ids: tuple[str, ...] = ()


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def clean_whitespace(value: str | None) -> str:
    if not value:
        return ""
    return re.sub(r"\s+", " ", html.unescape(value)).strip()


def strip_markup(value: str | None) -> str:
    if not value:
        return ""
    parser = _TextExtractor()
    try:
        parser.feed(value)
        parser.close()
        return clean_whitespace(" ".join(parser.parts))
    except Exception:
        return clean_whitespace(re.sub(r"<[^>]+>", " ", value))


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def safe_int(value: Any) -> int | None:
    try:
        return int(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def stable_paper_id(record: dict[str, Any]) -> str:
    identity = (
        record.get("pmcid")
        or record.get("pmid")
        or record.get("doi")
        or f"{record.get('source', 'MED')}:{record.get('id', '')}"
    )
    digest = hashlib.sha256(str(identity).strip().lower().encode("utf-8")).hexdigest()[:24]
    return f"paper_{digest}"


def make_source_url(record: dict[str, Any]) -> str:
    source = str(record.get("source") or "MED")
    identifier = str(record.get("id") or record.get("pmid") or record.get("pmcid") or "")
    return f"https://europepmc.org/article/{source}/{identifier}"


def publication_type(record: dict[str, Any]) -> str | None:
    pub_type_list = record.get("pubTypeList")
    values = pub_type_list.get("pubType", []) if isinstance(pub_type_list, dict) else []
    if isinstance(values, str):
        values = [values]
    if not values and record.get("pubType"):
        values = [record["pubType"]]
    cleaned = [clean_whitespace(str(item)) for item in values if clean_whitespace(str(item))]
    return "; ".join(cleaned) or None


def license_denied(*values: str | None) -> bool:
    """True when any licence text carries non-commercial or no-derivatives terms."""
    return any(value and LICENSE_DENY_RE.search(value) for value in values)


def classify_reuse_license(*values: str | None) -> str | None:
    """Return a canonical ID for a commercially reusable licence, else None.

    All supplied values (Europe PMC record licence, JATS licence, registry licence) are
    considered together. One denied value rejects the whole set. Unknown text is None.
    """
    present = [value for value in values if value and value.strip()]
    if not present or license_denied(*present):
        return None
    combined = " ".join(present)
    for license_id, pattern in LICENSE_PATTERNS:
        if pattern.search(combined):
            return license_id
    return None


def node_text(node: ET.Element) -> str:
    """Extract text while dropping excluded JATS subtrees."""
    parts: list[str] = []

    def walk(current: ET.Element) -> None:
        if local_name(current.tag) in EXCLUDED_JATS_TAGS:
            return
        if current.text:
            parts.append(current.text)
        for child in current:
            walk(child)
            if child.tail:
                parts.append(child.tail)

    walk(node)
    return clean_whitespace(" ".join(parts))


def child_title(node: ET.Element) -> str:
    for child in node:
        if local_name(child.tag) == "title":
            return node_text(child)
    return ""


def paragraph_texts_without_nested_sections(node: ET.Element) -> list[str]:
    paragraphs: list[str] = []

    def walk(current: ET.Element) -> None:
        tag = local_name(current.tag)
        if tag in EXCLUDED_JATS_TAGS or (current is not node and tag == "sec"):
            return
        if tag == "p":
            text = node_text(current)
            if text:
                paragraphs.append(text)
            return
        for child in current:
            walk(child)

    walk(node)
    return paragraphs


def extract_license(root: ET.Element) -> str | None:
    for node in root.iter():
        if local_name(node.tag) != "license":
            continue
        kind = clean_whitespace(node.attrib.get("license-type"))
        href = clean_whitespace(
            node.attrib.get("{http://www.w3.org/1999/xlink}href") or node.attrib.get("href")
        )
        text = node_text(node)
        parts = [part for part in (kind, href, text[:500]) if part]
        if parts:
            return " | ".join(dict.fromkeys(parts))
    return None


def parse_jats(xml_text: str) -> tuple[list[Section], str | None]:
    """Parse JATS with stdlib ElementTree and omit non-article material."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise ValueError(f"Europe PMC returned invalid JATS XML: {exc}") from exc

    sections: list[Section] = []
    abstract_number = 0
    for abstract in (node for node in root.iter() if local_name(node.tag) == "abstract"):
        abstract_number += 1
        label = child_title(abstract) or ("Abstract" if abstract_number == 1 else f"Abstract {abstract_number}")
        paragraphs = paragraph_texts_without_nested_sections(abstract)
        text = clean_whitespace(" ".join(paragraphs)) or node_text(abstract)
        if text:
            sections.append(Section(label, text))

    body = next((node for node in root.iter() if local_name(node.tag) == "body"), None)
    if body is not None:
        unnamed_counter = 0

        def visit(node: ET.Element, inherited_name: str = "Body") -> None:
            nonlocal unnamed_counter
            tag = local_name(node.tag)
            if tag in EXCLUDED_JATS_TAGS:
                return
            if tag == "sec":
                unnamed_counter += 1
                name = child_title(node) or f"{inherited_name} {unnamed_counter}"
                paragraphs = paragraph_texts_without_nested_sections(node)
                text = clean_whitespace(" ".join(paragraphs))
                if text:
                    sections.append(Section(name, text))
                for child in node:
                    if local_name(child.tag) == "sec":
                        visit(child, name)
                return
            if tag == "p":
                text = node_text(node)
                if text:
                    sections.append(Section(inherited_name, text))
                return
            for child in node:
                visit(child, inherited_name)

        for child in body:
            visit(child)

    # Remove exact section duplicates while preserving document order.
    unique: list[Section] = []
    seen: set[str] = set()
    for section in sections:
        digest = hashlib.sha256(section.text.lower().encode("utf-8")).hexdigest()
        if digest not in seen:
            seen.add(digest)
            unique.append(section)
    return unique, extract_license(root)


def parse_arxiv_html(document: str) -> list[Section]:
    """Extract useful sections from arXiv's LaTeXML HTML without references or author details."""
    try:
        from bs4 import BeautifulSoup
    except ImportError as exc:
        raise RuntimeError("beautifulsoup4 is required for pinned arXiv sources") from exc

    soup = BeautifulSoup(document, "html.parser")
    for selector in (
        "script", "style", "nav", "footer", "table", "figure", "math",
        ".ltx_authors", ".ltx_bibliography", ".ltx_acknowledgements",
        ".ltx_note", ".ltx_page_footer", ".ltx_dates",
    ):
        for node in soup.select(selector):
            node.decompose()

    sections: list[Section] = []
    abstract = soup.select_one(".ltx_abstract")
    if abstract is not None:
        text = clean_whitespace(" ".join(node.get_text(" ", strip=True) for node in abstract.find_all("p")))
        if text:
            sections.append(Section("Abstract", text))
        abstract.decompose()

    for node in soup.select("section"):
        heading = node.find(["h1", "h2", "h3", "h4", "h5", "h6"], recursive=False)
        name = clean_whitespace(heading.get_text(" ", strip=True) if heading else "Body")
        folded_name = name.casefold()
        if any(term in folded_name for term in ("reference", "bibliography", "acknowledg")):
            continue
        paragraphs = [
            paragraph.get_text(" ", strip=True)
            for paragraph in node.find_all("p")
            if paragraph.find_parent("section") is node
        ]
        text = clean_whitespace(" ".join(paragraphs))
        if text:
            sections.append(Section(name or "Body", text))

    unique: list[Section] = []
    seen: set[str] = set()
    for section in sections:
        digest = hashlib.sha256(section.text.casefold().encode("utf-8")).hexdigest()
        if digest not in seen:
            seen.add(digest)
            unique.append(section)
    return unique


ATOM_NS = {"atom": "http://www.w3.org/2005/Atom"}


def parse_xml_document(text: str, what: str) -> ET.Element:
    try:
        return ET.fromstring(text)
    except ET.ParseError as exc:
        raise ValueError(f"{what} is not valid XML: {exc}") from exc


def fetch_arxiv_metadata(
    session: requests.Session, arxiv_id: str, version: str, timeout: float
) -> dict[str, Any]:
    """Fetch bibliographic facts for one exact arXiv version.

    Title, authors and dates come from the arXiv Atom API for ``{id}{version}``. The
    licence comes from arXiv OAI-PMH. Nothing is filled in from local data, so a
    failed lookup is an error rather than a silent fallback.
    """
    versioned = f"{arxiv_id}{version}"
    response = session.get(
        ARXIV_ATOM_API,
        params={"id_list": versioned},
        timeout=timeout,
        headers={"Accept": "application/atom+xml"},
    )
    response.raise_for_status()
    root = parse_xml_document(response.text, f"arXiv Atom response for {versioned}")
    entries = root.findall("atom:entry", ATOM_NS)
    if len(entries) != 1:
        raise ValueError(f"arXiv returned {len(entries)} entries for {versioned}")
    entry = entries[0]
    entry_id = clean_whitespace(entry.findtext("atom:id", "", ATOM_NS))
    if not entry_id.endswith(f"/abs/{versioned}"):
        raise ValueError(f"arXiv returned {entry_id or 'no id'} instead of {versioned}")
    title = clean_whitespace(entry.findtext("atom:title", "", ATOM_NS))
    authors = [
        clean_whitespace(node.text)
        for node in entry.findall("atom:author/atom:name", ATOM_NS)
        if clean_whitespace(node.text)
    ]
    summary = clean_whitespace(entry.findtext("atom:summary", "", ATOM_NS)) or None
    published = clean_whitespace(entry.findtext("atom:published", "", ATOM_NS)) or None
    updated = clean_whitespace(entry.findtext("atom:updated", "", ATOM_NS)) or None
    if not title or not authors:
        raise ValueError(f"arXiv metadata for {versioned} has no title or authors")

    oai = session.get(
        ARXIV_OAI_API,
        params={
            "verb": "GetRecord",
            "identifier": f"oai:arXiv.org:{arxiv_id}",
            "metadataPrefix": "arXiv",
        },
        timeout=timeout,
        headers={"Accept": "application/xml"},
    )
    oai.raise_for_status()
    oai_root = parse_xml_document(oai.text, f"arXiv OAI-PMH record for {arxiv_id}")
    license_url = next(
        (
            clean_whitespace(node.text)
            for node in oai_root.iter()
            if local_name(node.tag) == "license" and clean_whitespace(node.text)
        ),
        None,
    )
    return {
        "title": title,
        "authors": authors,
        "summary": summary,
        "published": published,
        "updated": updated,
        "license": license_url,
        "abs_url": f"https://arxiv.org/abs/{versioned}",
        "html_url": f"https://arxiv.org/html/{versioned}",
        "doi": f"10.48550/arXiv.{arxiv_id}",
    }


def load_pinned_papers(
    path: Path, session: requests.Session, timeout: float
) -> list[Paper]:
    """Fetch trusted OA sources that must be present even when the Europe PMC query changes.

    The registry stores only identifiers and the reviewed role of each source. Every
    bibliographic fact and all indexed text are fetched for the pinned version at build
    time, together with ``retrieved_at``. Any failure stops the build.
    """
    if not path.exists():
        raise FileNotFoundError(f"Pinned-source file not found: {path}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("schema_version") != SCHEMA_VERSION:
        raise ValueError(
            f"{path.name} schema {payload.get('schema_version')!r} is not supported; expected {SCHEMA_VERSION}"
        )
    specs = payload.get("sources", [])
    if not isinstance(specs, list):
        raise ValueError("pinned_sources.json must contain a sources list")

    papers: list[Paper] = []
    for spec in specs:
        if not isinstance(spec, dict):
            raise ValueError("Each pinned source must be an object")
        paper_id = clean_whitespace(spec.get("paper_id"))
        arxiv_id = clean_whitespace(spec.get("arxiv_id"))
        version = clean_whitespace(spec.get("arxiv_version"))
        if not paper_id:
            raise ValueError("Each pinned source needs a paper_id")
        if not ARXIV_ID_RE.fullmatch(arxiv_id) or not ARXIV_VERSION_RE.fullmatch(version):
            raise ValueError(f"Pinned source {paper_id} needs arxiv_id like 2511.02374 and arxiv_version like v2")
        versioned = f"{arxiv_id}{version}"
        try:
            metadata = fetch_arxiv_metadata(session, arxiv_id, version, timeout)
            reuse_license = classify_reuse_license(metadata["license"])
            if not reuse_license:
                raise ValueError(f"licence {metadata['license']!r} is not commercially reusable")
            response = session.get(metadata["html_url"], timeout=timeout, headers={"Accept": "text/html"})
            response.raise_for_status()
            sections = parse_arxiv_html(response.text)
            # Some arXiv HTML renderings (including 2511.02374v2) have no .ltx_abstract
            # element. The abstract returned by the API for the same version is used instead.
            has_abstract = any(section.name.casefold() == "abstract" for section in sections)
            if not has_abstract and metadata["summary"]:
                sections.insert(0, Section("Abstract", metadata["summary"]))
            if not sections:
                raise ValueError(f"no usable sections in {metadata['html_url']}")
        except (requests.RequestException, ValueError) as exc:
            raise RuntimeError(
                f"Pinned source arXiv:{versioned} could not be loaded ({exc}). "
                "Restore network access or rerun with --no-pinned-sources."
            ) from exc
        retrieved_at = utc_now()
        published = metadata["published"]
        papers.append(
            Paper(
                paper_id=paper_id,
                source_url=metadata["abs_url"],
                pmid=None,
                pmcid=None,
                doi=metadata["doi"],
                title=metadata["title"],
                journal="arXiv",
                year=safe_int(published[:4]) if published else None,
                author_string=", ".join(metadata["authors"]),
                is_open_access=True,
                citation_count=None,
                publication_type=clean_whitespace(spec.get("publication_type")) or None,
                license=metadata["license"],
                content_source="arxiv_oa_html",
                is_pinned=True,
                sections=sections,
                reuse_license=reuse_license,
                source_version=version,
                retrieved_at=retrieved_at,
            )
        )
        LOGGER.info("Pinned arXiv:%s with %d sections", versioned, len(sections))
    return papers


def build_session(user_agent: str, retries: int, backoff: float) -> requests.Session:
    retry = Retry(
        total=retries,
        connect=retries,
        read=retries,
        status=retries,
        backoff_factor=backoff,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=frozenset({"GET"}),
        respect_retry_after_header=True,
        raise_on_status=False,
    )
    adapter = HTTPAdapter(max_retries=retry)
    session = requests.Session()
    session.headers.update({"User-Agent": user_agent, "Accept": "application/json, application/xml"})
    session.mount("https://", adapter)
    return session


def get_json(session: requests.Session, url: str, params: dict[str, Any], timeout: float) -> dict[str, Any]:
    response = session.get(url, params=params, timeout=timeout)
    response.raise_for_status()
    try:
        return response.json()
    except requests.JSONDecodeError as exc:
        raise RuntimeError(f"Europe PMC returned non-JSON content from {response.url}") from exc


def get_full_text_xml(
    session: requests.Session, pmcid: str, timeout: float
) -> str:
    url = f"{EUROPE_PMC_API}/{pmcid}/fullTextXML"
    response = session.get(url, timeout=timeout, headers={"Accept": "application/xml"})
    response.raise_for_status()
    return response.text


def extract_journal(record: dict[str, Any]) -> str | None:
    """Journal name from a Europe PMC record.

    Lite results carry ``journalTitle``; ``resultType=core`` results carry it under
    ``journalInfo.journal.title`` instead. Prefer the former, fall back to the latter.
    """
    direct = clean_whitespace(record.get("journalTitle"))
    if direct:
        return direct
    info = record.get("journalInfo")
    journal = info.get("journal") if isinstance(info, dict) else None
    nested = journal.get("title") if isinstance(journal, dict) else None
    return clean_whitespace(nested) or None


def record_to_paper(
    record: dict[str, Any], session: requests.Session, timeout: float
) -> Paper:
    pmcid = clean_whitespace(record.get("pmcid")) or None
    pmid = clean_whitespace(record.get("pmid")) or None
    doi = clean_whitespace(record.get("doi")) or None
    title = strip_markup(record.get("title")) or "Untitled"
    abstract = strip_markup(record.get("abstractText"))
    oa_flag = str(record.get("isOpenAccess") or "").strip().upper() in {"Y", "YES", "TRUE", "1"}
    sections: list[Section] = []
    record_license = clean_whitespace(record.get("license")) or None
    license_value = record_license
    reuse_license = classify_reuse_license(record_license)
    content_source = "abstract_metadata"

    # Full-text gate: Europe PMC OA status, a PMCID, and a licence that permits commercial
    # reuse without NC/ND terms. Records already marked NC/ND are not downloaded at all.
    if oa_flag and pmcid and license_denied(record_license):
        LOGGER.info("Skipping full text for %s: licence %r is NC/ND", pmcid, record_license)
    elif oa_flag and pmcid:
        try:
            xml_text = get_full_text_xml(session, pmcid, timeout)
            parsed_sections, xml_license = parse_jats(xml_text)
            license_value = xml_license or record_license
            reuse_license = classify_reuse_license(xml_license, record_license)
            if parsed_sections and reuse_license:
                sections = parsed_sections
                content_source = "europe_pmc_oa_fulltext_xml"
            elif parsed_sections:
                LOGGER.info(
                    "Discarding full text for %s: licence %r is not commercially reusable",
                    pmcid,
                    license_value,
                )
        except (requests.RequestException, ValueError) as exc:
            LOGGER.warning("Full text unavailable for %s; using abstract: %s", pmcid, exc)

    if not sections and abstract:
        sections = [Section("Abstract", abstract)]
    if not sections:
        sections = [Section("Metadata", title)]

    return Paper(
        paper_id=stable_paper_id(record),
        source_url=make_source_url(record),
        pmid=pmid,
        pmcid=pmcid,
        doi=doi,
        title=title,
        journal=extract_journal(record),
        year=safe_int(record.get("pubYear")),
        author_string=clean_whitespace(record.get("authorString")) or None,
        is_open_access=oa_flag,
        citation_count=safe_int(record.get("citedByCount")),
        publication_type=publication_type(record),
        license=license_value,
        content_source=content_source,
        is_pinned=False,
        sections=sections,
        reuse_license=reuse_license,
        retrieved_at=utc_now(),
    )


def atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def load_corpus(path: Path) -> list[Paper]:
    if not path.exists():
        return []
    papers: list[Paper] = []
    invalid_line = False
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                payload = json.loads(line)
                payload.setdefault("is_pinned", False)
                payload["sections"] = [Section(**item) for item in payload.get("sections", [])]
                papers.append(Paper(**payload))
            except (json.JSONDecodeError, TypeError) as exc:
                invalid_line = True
                LOGGER.warning("Ignoring invalid corpus line %d: %s", line_number, exc)
    if invalid_line:
        write_corpus(path, papers)
    return papers


def write_corpus(path: Path, papers: Sequence[Paper]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        for paper in papers:
            handle.write(json.dumps(asdict(paper), ensure_ascii=False) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    temporary.replace(path)


def fetch_corpus(
    output_dir: Path,
    query: str,
    max_papers: int,
    page_size: int,
    session: requests.Session,
    timeout: float,
    fresh: bool,
    reuse: Mapping[str, Paper] | None = None,
) -> list[Paper]:
    """``reuse``: papers fetched earlier (same paper_id) are taken as they are instead of
    downloading their full text again."""
    corpus_path = output_dir / "corpus.jsonl"
    checkpoint_path = output_dir / "checkpoint.json"
    if fresh:
        corpus_path.unlink(missing_ok=True)
        checkpoint_path.unlink(missing_ok=True)

    papers = load_corpus(corpus_path)
    known_ids = {paper.paper_id for paper in papers}
    cursor = "*"
    complete = False
    if checkpoint_path.exists():
        checkpoint = json.loads(checkpoint_path.read_text(encoding="utf-8"))
        if checkpoint.get("schema_version") != SCHEMA_VERSION:
            raise ValueError(
                f"Existing checkpoint has schema {checkpoint.get('schema_version')!r}, expected "
                f"{SCHEMA_VERSION}. Its corpus predates the licence gate; rerun with --fresh."
            )
        if checkpoint.get("query") != query:
            raise ValueError(
                "Existing checkpoint uses a different query. Choose another output directory or pass --fresh."
            )
        cursor = str(checkpoint.get("next_cursor_mark") or "*")
        complete = bool(checkpoint.get("complete", False))
        LOGGER.info("Resuming at %d papers", len(papers))

    while len(papers) < max_papers and not complete:
        remaining = max_papers - len(papers)
        requested_page_size = min(page_size, remaining)
        data = get_json(
            session,
            f"{EUROPE_PMC_API}/search",
            {
                "query": query,
                "format": "json",
                "pageSize": requested_page_size,
                "cursorMark": cursor,
                "resultType": "core",
            },
            timeout,
        )
        records = data.get("resultList", {}).get("result", [])
        next_cursor = data.get("nextCursorMark")
        if not records:
            complete = True
        for record in records:
            candidate_id = stable_paper_id(record)
            if candidate_id in known_ids:
                continue
            paper = reuse[candidate_id] if reuse and candidate_id in reuse else record_to_paper(record, session, timeout)
            papers.append(paper)
            known_ids.add(paper.paper_id)
            if len(papers) >= max_papers:
                break

        if not next_cursor or next_cursor == cursor:
            complete = True
        else:
            cursor = str(next_cursor)
        write_corpus(corpus_path, papers)
        atomic_write_json(
            checkpoint_path,
            {
                "schema_version": SCHEMA_VERSION,
                "query": query,
                "next_cursor_mark": cursor,
                "fetched_count": len(papers),
                "complete": complete,
                "updated_at": utc_now(),
            },
        )
        LOGGER.info("Fetched %d/%d papers", len(papers), max_papers)

    return papers[:max_papers]


def chunk_papers(
    papers: Sequence[Paper], target_words: int, overlap_words: int, min_words: int
) -> list[Chunk]:
    if not 0 <= overlap_words < target_words:
        raise ValueError("overlap_words must be >= 0 and smaller than target_words")
    if min_words <= 0 or min_words > target_words:
        raise ValueError("min_words must be between 1 and target_words")

    chunks: list[Chunk] = []
    # Text digest -> position of the canonical chunk in ``chunks``.
    seen_text: dict[str, int] = {}
    step = target_words - overlap_words
    for paper in sorted(papers, key=lambda item: item.paper_id):
        for section_index, section in enumerate(paper.sections):
            words = section.text.split()
            if len(words) < min_words:
                continue
            starts = [0] if len(words) <= target_words else list(range(0, len(words), step))
            for start in starts:
                window = words[start : start + target_words]
                if len(window) < min_words:
                    continue
                text = clean_whitespace(" ".join(window))
                text_digest = hashlib.sha256(text.casefold().encode("utf-8")).hexdigest()
                if text_digest in seen_text:
                    # Identical text is embedded once. A different paper is recorded as an
                    # alias so it can still be cited; repeats inside one paper are dropped.
                    position = seen_text[text_digest]
                    canonical = chunks[position]
                    if paper.paper_id != canonical.paper_id and paper.paper_id not in canonical.alias_paper_ids:
                        chunks[position] = replace(
                            canonical,
                            alias_paper_ids=tuple(sorted((*canonical.alias_paper_ids, paper.paper_id))),
                        )
                    continue
                seen_text[text_digest] = len(chunks)
                identity = f"{paper.paper_id}|{section_index}|{start}|{text_digest}"
                chunk_id = "chunk_" + hashlib.sha256(identity.encode("utf-8")).hexdigest()[:28]
                chunks.append(
                    Chunk(
                        chunk_id=chunk_id,
                        paper_id=paper.paper_id,
                        section=section.name,
                        text=text,
                        word_count=len(window),
                    )
                )
    return sorted(chunks, key=lambda item: item.chunk_id)


def create_sqlite(path: Path, papers: Sequence[Paper], chunks: Sequence[Chunk]) -> None:
    if path.exists():
        path.unlink()
    connection = sqlite3.connect(path)
    try:
        connection.executescript(
            """
            PRAGMA journal_mode=DELETE;
            PRAGMA synchronous=FULL;
            CREATE TABLE papers (
                paper_id TEXT PRIMARY KEY,
                source_url TEXT NOT NULL,
                pmid TEXT,
                pmcid TEXT,
                doi TEXT,
                title TEXT NOT NULL,
                journal TEXT,
                year INTEGER,
                author_string TEXT,
                is_open_access INTEGER NOT NULL,
                citation_count INTEGER,
                publication_type TEXT,
                license TEXT,
                content_source TEXT NOT NULL,
                is_pinned INTEGER NOT NULL,
                reuse_license TEXT,
                source_version TEXT,
                retrieved_at TEXT
            );
            CREATE TABLE chunks (
                chunk_id TEXT PRIMARY KEY,
                paper_id TEXT NOT NULL REFERENCES papers(paper_id),
                section TEXT NOT NULL,
                text TEXT NOT NULL,
                word_count INTEGER NOT NULL
            );
            CREATE INDEX chunks_paper_id_idx ON chunks(paper_id);
            CREATE TABLE chunk_aliases (
                chunk_id TEXT NOT NULL REFERENCES chunks(chunk_id),
                paper_id TEXT NOT NULL REFERENCES papers(paper_id),
                PRIMARY KEY (chunk_id, paper_id)
            );
            CREATE VIRTUAL TABLE chunk_fts USING fts5(
                chunk_id UNINDEXED,
                title,
                section,
                text,
                tokenize='unicode61 remove_diacritics 2'
            );
            """
        )
        connection.executemany(
            """
            INSERT INTO papers VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    paper.paper_id,
                    paper.source_url,
                    paper.pmid,
                    paper.pmcid,
                    paper.doi,
                    paper.title,
                    paper.journal,
                    paper.year,
                    paper.author_string,
                    int(paper.is_open_access),
                    paper.citation_count,
                    paper.publication_type,
                    paper.license,
                    paper.content_source,
                    int(paper.is_pinned),
                    paper.reuse_license,
                    paper.source_version,
                    paper.retrieved_at,
                )
                for paper in sorted(papers, key=lambda item: item.paper_id)
            ],
        )
        titles = {paper.paper_id: paper.title for paper in papers}
        connection.executemany(
            "INSERT INTO chunks VALUES (?, ?, ?, ?, ?)",
            [(c.chunk_id, c.paper_id, c.section, c.text, c.word_count) for c in chunks],
        )
        connection.executemany(
            "INSERT INTO chunk_aliases VALUES (?, ?)",
            [(c.chunk_id, alias) for c in chunks for alias in c.alias_paper_ids],
        )
        connection.executemany(
            "INSERT INTO chunk_fts(chunk_id, title, section, text) VALUES (?, ?, ?, ?)",
            [(c.chunk_id, titles[c.paper_id], c.section, c.text) for c in chunks],
        )
        connection.commit()
    except sqlite3.Error:
        connection.rollback()
        raise
    finally:
        connection.close()


def batched(values: Sequence[str], size: int) -> Iterator[Sequence[str]]:
    for start in range(0, len(values), size):
        yield values[start : start + size]


def build_dense_index(
    output_dir: Path,
    papers: Sequence[Paper],
    chunks: Sequence[Chunk],
    model_name: str,
    batch_size: int,
) -> int:
    try:
        import faiss
        import numpy as np
        from sentence_transformers import SentenceTransformer
    except ImportError as exc:
        raise RuntimeError("Install requirements.txt before building the index") from exc

    model = SentenceTransformer(model_name)
    dimension = model.get_sentence_embedding_dimension()
    if not dimension:
        raise RuntimeError(f"Could not determine embedding dimension for {model_name}")
    index = faiss.IndexFlatIP(int(dimension))
    titles = {paper.paper_id: paper.title for paper in papers}
    for chunk_batch in batched(list(chunks), batch_size):
        passages = [
            f"passage: {titles[chunk.paper_id]}\n{chunk.section}\n{chunk.text}"
            for chunk in chunk_batch
        ]
        embeddings = model.encode(
            passages,
            batch_size=batch_size,
            convert_to_numpy=True,
            normalize_embeddings=True,
            show_progress_bar=False,
        ).astype(np.float32, copy=False)
        if embeddings.ndim != 2 or embeddings.shape[1] != dimension:
            raise RuntimeError(f"Unexpected embedding shape: {embeddings.shape}")
        index.add(np.ascontiguousarray(embeddings))

    faiss.write_index(index, str(output_dir / "index.faiss"))
    np.save(output_dir / "chunk_ids.npy", np.asarray([c.chunk_id for c in chunks], dtype=str))
    return int(dimension)


def push_to_hub(output_dir: Path, repo_id: str) -> None:
    token = os.environ.get("HF_TOKEN")
    if not token:
        raise RuntimeError("--push-to-hub requires a WRITE-capable HF_TOKEN environment variable")
    try:
        from huggingface_hub import HfApi
    except ImportError as exc:
        raise RuntimeError("huggingface-hub is required for --push-to-hub") from exc
    LOGGER.info("Uploading index artifacts to Hugging Face dataset %s", repo_id)
    HfApi(token=token).upload_folder(
        repo_id=repo_id,
        repo_type="dataset",
        folder_path=str(output_dir),
        commit_message="Upload Ayurveda literature RAG index",
    )


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--query", default=DEFAULT_QUERY, help="Europe PMC query")
    parser.add_argument("--max-papers", type=int, default=500)
    parser.add_argument("--output-dir", type=Path, default=Path("index_output"))
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--batch-size", type=int, default=64)
    parser.add_argument("--page-size", type=int, default=100, choices=range(1, 1001), metavar="1..1000")
    parser.add_argument("--timeout", type=float, default=45.0)
    parser.add_argument("--retries", type=int, default=5)
    parser.add_argument("--backoff", type=float, default=1.0)
    parser.add_argument("--user-agent", default=DEFAULT_USER_AGENT)
    parser.add_argument("--chunk-words", type=int, default=220)
    parser.add_argument("--chunk-overlap", type=int, default=40)
    parser.add_argument("--min-chunk-words", type=int, default=50)
    parser.add_argument("--fresh", action="store_true", help="Discard corpus checkpoint and refetch")
    parser.add_argument("--push-to-hub", action="store_true")
    parser.add_argument("--repo-id", default="ashutoshshrimishra/Anvesha")
    parser.add_argument(
        "--pinned-sources",
        type=Path,
        default=Path(__file__).with_name("pinned_sources.json"),
        help="Trusted non-Europe-PMC sources that are always added to the index",
    )
    parser.add_argument("--no-pinned-sources", action="store_true")
    parser.add_argument("--log-level", choices=("DEBUG", "INFO", "WARNING", "ERROR"), default="INFO")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(
        level=getattr(logging, args.log_level),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    if args.max_papers <= 0 or args.batch_size <= 0 or args.timeout <= 0:
        raise ValueError("max-papers, batch-size, and timeout must be positive")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    started_at = utc_now()
    session = build_session(args.user_agent, args.retries, args.backoff)
    pinned_papers: list[Paper] = []
    try:
        papers = fetch_corpus(
            output_dir=args.output_dir,
            query=args.query,
            max_papers=args.max_papers,
            page_size=args.page_size,
            session=session,
            timeout=args.timeout,
            fresh=args.fresh,
        )
        if not args.no_pinned_sources:
            pinned_papers = load_pinned_papers(args.pinned_sources, session, args.timeout)
    finally:
        session.close()

    # Pinned papers are saved beside corpus.jsonl so the index can be rebuilt (or reused by
    # unified_index.py) from this directory alone.
    write_corpus(args.output_dir / "pinned_papers.jsonl", pinned_papers)
    # Pinned records win on a deliberate ID collision, and remain independent of max-papers.
    papers_by_id = {paper.paper_id: paper for paper in papers}
    papers_by_id.update({paper.paper_id: paper for paper in pinned_papers})
    papers = sorted(papers_by_id.values(), key=lambda paper: paper.paper_id)

    chunks = chunk_papers(
        papers,
        target_words=args.chunk_words,
        overlap_words=args.chunk_overlap,
        min_words=args.min_chunk_words,
    )
    if not chunks:
        raise RuntimeError("No chunks were produced; inspect corpus.jsonl or lower --min-chunk-words")
    create_sqlite(args.output_dir / "metadata.sqlite3", papers, chunks)
    dimension = build_dense_index(args.output_dir, papers, chunks, args.model, args.batch_size)
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "source": "Europe PMC REST API plus trusted pinned sources",
        "query": args.query,
        "pinned_sources_file": None if args.no_pinned_sources else str(args.pinned_sources),
        "embedding_model": args.model,
        "embedding_dimension": dimension,
        "embedding_normalized": True,
        "dense_index": "IndexFlatIP",
        "paper_count": len(papers),
        "pinned_source_count": sum(p.is_pinned for p in papers),
        "open_access_paper_count": sum(p.is_open_access for p in papers),
        "full_text_paper_count": sum(
            p.content_source in {"europe_pmc_oa_fulltext_xml", "arxiv_oa_html"} for p in papers
        ),
        "chunk_count": len(chunks),
        "chunk_alias_count": sum(len(c.alias_paper_ids) for c in chunks),
        "fulltext_license_policy": "full text only for CC0, CC BY or CC BY-SA without NC/ND terms",
        "chunk_words": args.chunk_words,
        "chunk_overlap": args.chunk_overlap,
        "min_chunk_words": args.min_chunk_words,
        "started_at": started_at,
        "built_at": utc_now(),
        "artifacts": ["index.faiss", "chunk_ids.npy", "metadata.sqlite3", "corpus.jsonl", "pinned_papers.jsonl"],
    }
    atomic_write_json(args.output_dir / "manifest.json", manifest)
    LOGGER.info("Built %d papers and %d chunks (%d dimensions)", len(papers), len(chunks), dimension)

    if args.push_to_hub:
        push_to_hub(args.output_dir, args.repo_id)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, RuntimeError, requests.RequestException, sqlite3.Error) as exc:
        LOGGER.error("Build failed: %s", exc)
        sys.exit(1)
