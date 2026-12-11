#!/usr/bin/env python3
"""License-gated TEI ingestion for the AyurParam classical library."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import re
import sys
import tempfile
import time
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator, Mapping, Sequence
from urllib.parse import urlparse
import xml.etree.ElementTree as ET

import requests

SCHEMA_VERSION = "1.0"
# Commercial-deployment policy: non-commercial or no-derivatives terms reject a file even
# when its availability text also contains an allowlisted phrase.
LICENSE_DENY_RE = re.compile(
    r"non[\s-]?commercial|\bby[\s-]nc\b|\bnc[\s-]?(?:sa|nd)\b|no[\s-]?deriv|\bby[\s-]nd\b|/by-nc|/by-nd",
    re.IGNORECASE,
)
DEFAULT_USER_AGENT = (
    "AyurParam-Classical-Ingest/1.0 "
    "(+https://github.com/ashutoshshrimishra-cmyk/yurparam-site)"
)
XML_ID = "{http://www.w3.org/XML/1998/namespace}id"
XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"
TRANSIENT_HTTP_STATUSES = {408, 425, 429, 500, 502, 503, 504}
SOURCE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{2,100}$")
AH_REFERENCE_RE = re.compile(r"^(Ah\.\d+\.\d+\.\d+)[A-Za-z]$")
EXCLUDED_INLINE_TAGS = {
    "anchor",
    "app",
    "back",
    "fw",
    "head",
    "label",
    "note",
    "pb",
    "rdg",
    "rdggrp",
    "trailer",
    "variant",
    "witdetail",
}

LOGGER = logging.getLogger("classical_ingest")


class IngestError(RuntimeError):
    """Base exception for ingestion failures."""


class SourceRejectedError(IngestError):
    """A source that must not contribute passages."""


class LicenseRejectedError(SourceRejectedError):
    """A TEI file whose own header has no allowlisted reusable license."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def normalize_whitespace(value: str | None) -> str:
    """Collapse Unicode whitespace without changing Sanskrit characters."""
    return " ".join((value or "").split())


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].casefold()


def normalized_type(value: str | None) -> str:
    value = unicodedata.normalize("NFKD", value or "")
    return "".join(character for character in value if not unicodedata.combining(character)).casefold()


def direct_children(element: ET.Element, name: str | None = None) -> Iterator[ET.Element]:
    wanted = name.casefold() if name else None
    for child in element:
        if wanted is None or local_name(child.tag) == wanted:
            yield child


def descendants(element: ET.Element, name: str) -> Iterator[ET.Element]:
    wanted = name.casefold()
    for child in element.iter():
        if local_name(child.tag) == wanted:
            yield child


def text_without(element: ET.Element, excluded: set[str] | None = None) -> str:
    excluded = EXCLUDED_INLINE_TAGS if excluded is None else excluded
    parts: list[str] = []

    def visit(node: ET.Element) -> None:
        if node.text:
            parts.append(node.text)
        for child in node:
            if local_name(child.tag) not in excluded:
                visit(child)
            if child.tail:
                parts.append(child.tail)

    visit(element)
    return normalize_whitespace("".join(parts))


def direct_head_texts(element: ET.Element) -> list[str]:
    return [text for child in direct_children(element, "head") if (text := text_without(child))]


def heading_name(headings: Sequence[str], generic_prefix: str) -> str | None:
    generic = generic_prefix.casefold()
    for heading in reversed(headings):
        cleaned = heading.strip("[] ")
        if cleaned and not cleaned.casefold().startswith(generic):
            return cleaned
    if headings:
        return headings[-1].strip("[] ") or None
    return None


def sha256_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def stable_id(prefix: str, *parts: str) -> str:
    digest = hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()[:24]
    return f"{prefix}_{digest}"


def atomic_write_bytes(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def atomic_write_json(path: Path, payload: Any) -> None:
    content = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    atomic_write_bytes(path, content)


def atomic_write_jsonl(path: Path, records: Iterable[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            for record in records:
                handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True))
                handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def load_sources_manifest(path: Path) -> tuple[dict[str, Any], str]:
    raw = path.read_bytes()
    try:
        manifest = json.loads(raw)
    except json.JSONDecodeError as error:
        raise IngestError(f"Invalid JSON in source manifest {path}: {error}") from error
    if manifest.get("schema_version") != SCHEMA_VERSION:
        raise IngestError(
            f"Unsupported source manifest schema {manifest.get('schema_version')!r}; expected {SCHEMA_VERSION}"
        )
    allowlist = manifest.get("license_allowlist")
    sources = manifest.get("sources")
    if not isinstance(allowlist, list) or not allowlist:
        raise IngestError("Source manifest must contain a non-empty license_allowlist")
    if not isinstance(sources, list) or not sources:
        raise IngestError("Source manifest must contain a non-empty sources list")

    seen: set[str] = set()
    for entry in allowlist:
        if not isinstance(entry, dict) or not entry.get("license_id"):
            raise IngestError("Every license allowlist entry needs license_id")
        phrases = entry.get("required_phrases")
        if not isinstance(phrases, list) or not any(normalize_whitespace(str(item)) for item in phrases):
            raise IngestError(f"License {entry.get('license_id')} needs required_phrases")
    for source in sources:
        validate_source_config(source)
        source_id = source["source_id"]
        if source_id in seen:
            raise IngestError(f"Duplicate source_id: {source_id}")
        seen.add(source_id)
    return manifest, sha256_bytes(raw)


def validate_source_config(source: Any) -> None:
    if not isinstance(source, dict):
        raise IngestError("Every source entry must be an object")
    required = {
        "source_id",
        "parser",
        "work",
        "repository",
        "ref",
        "file_path",
        "url",
        "language",
        "edition_status",
        "attribution",
    }
    missing = sorted(required - source.keys())
    if missing:
        raise IngestError(f"Source entry is missing fields: {', '.join(missing)}")
    if not SOURCE_ID_RE.fullmatch(str(source["source_id"])):
        raise IngestError(f"Unsafe source_id: {source['source_id']!r}")
    if source["parser"] not in {"sushruta", "astangahrdaya"}:
        raise IngestError(f"Unsupported parser for {source['source_id']}: {source['parser']}")
    parsed_url = urlparse(str(source["url"]))
    if parsed_url.scheme != "https" or parsed_url.hostname != "raw.githubusercontent.com":
        raise IngestError(f"Source URL must be HTTPS raw.githubusercontent.com: {source['url']}")
    expected_path = f"/{source['repository']}/{source['ref']}/{source['file_path']}"
    if parsed_url.path != expected_path:
        raise IngestError(f"Source URL does not match repository/ref/file_path for {source['source_id']}")
    if source["parser"] == "sushruta" and source["edition_status"] != "provisional":
        raise IngestError(f"Suśruta registry status must be exactly 'provisional': {source['source_id']}")


def retry_delay(response: requests.Response | None, backoff: float, attempt: int) -> float:
    if response is not None:
        retry_after = response.headers.get("Retry-After")
        if retry_after:
            try:
                return min(float(retry_after), 120.0)
            except ValueError:
                pass
    return backoff * (2**attempt)


def download_source(
    session: requests.Session,
    source: Mapping[str, Any],
    timeout: float,
    retries: int,
    backoff: float,
) -> bytes:
    url = str(source["url"])
    last_error: Exception | None = None
    for attempt in range(retries + 1):
        response: requests.Response | None = None
        try:
            response = session.get(url, timeout=timeout)
            if response.status_code == 200:
                if not response.content:
                    raise SourceRejectedError(f"Downloaded empty XML from {url}")
                return response.content
            if response.status_code not in TRANSIENT_HTTP_STATUSES:
                raise SourceRejectedError(f"HTTP {response.status_code} fetching {url}")
            last_error = IngestError(f"HTTP {response.status_code} fetching {url}")
        except requests.RequestException as error:
            last_error = error
        if attempt < retries:
            delay = retry_delay(response, backoff, attempt)
            LOGGER.warning(
                "Fetch failed for %s (attempt %d/%d); retrying in %.1fs: %s",
                source["source_id"],
                attempt + 1,
                retries + 1,
                delay,
                last_error,
            )
            time.sleep(delay)
    raise SourceRejectedError(f"Failed to fetch {url} after {retries + 1} attempts: {last_error}")


def read_or_fetch_source(
    session: requests.Session,
    source: Mapping[str, Any],
    raw_dir: Path,
    refresh: bool,
    timeout: float,
    retries: int,
    backoff: float,
) -> tuple[bytes, dict[str, str]]:
    source_id = str(source["source_id"])
    raw_path = raw_dir / f"{source_id}.xml"
    metadata_path = raw_dir / f"{source_id}.metadata.json"

    if raw_path.exists() and not refresh:
        content = raw_path.read_bytes()
        digest = sha256_bytes(content)
        if metadata_path.exists():
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            if metadata.get("url") != source["url"]:
                raise SourceRejectedError(
                    f"Cached URL differs for {source_id}; rerun with --refresh to replace it"
                )
            if metadata.get("sha256") != digest:
                raise SourceRejectedError(
                    f"Cached SHA-256 mismatch for {source_id}; rerun with --refresh"
                )
            fetched_at = str(metadata.get("fetched_at") or "")
        else:
            fetched_at = datetime.fromtimestamp(raw_path.stat().st_mtime, timezone.utc).isoformat().replace(
                "+00:00", "Z"
            )
            atomic_write_json(
                metadata_path,
                {"source_id": source_id, "url": source["url"], "sha256": digest, "fetched_at": fetched_at},
            )
        LOGGER.info("Using cached XML for %s", source_id)
        return content, {"sha256": digest, "fetched_at": fetched_at}

    LOGGER.info("Fetching %s", source["url"])
    content = download_source(session, source, timeout, retries, backoff)
    digest = sha256_bytes(content)
    fetched_at = utc_now()
    atomic_write_bytes(raw_path, content)
    atomic_write_json(
        metadata_path,
        {"source_id": source_id, "url": source["url"], "sha256": digest, "fetched_at": fetched_at},
    )
    return content, {"sha256": digest, "fetched_at": fetched_at}


def parse_tei(content: bytes, source_id: str) -> ET.Element:
    prefix = content[:65536].upper()
    if b"<!DOCTYPE" in prefix or b"<!ENTITY" in prefix:
        raise SourceRejectedError(f"DTD/entity declarations are not accepted in {source_id}")
    try:
        root = ET.fromstring(content)
    except ET.ParseError as error:
        raise SourceRejectedError(f"Invalid XML in {source_id}: {error}") from error
    if local_name(root.tag) != "tei":
        raise SourceRejectedError(f"Root element is not TEI in {source_id}")
    return root


def find_tei_header(root: ET.Element, source_id: str) -> ET.Element:
    for child in root:
        if local_name(child.tag) == "teiheader":
            return child
    raise LicenseRejectedError(f"No teiHeader in {source_id}")


def validate_tei_license(
    root: ET.Element,
    source_id: str,
    allowlist: Sequence[Mapping[str, Any]],
) -> dict[str, str]:
    header = find_tei_header(root, source_id)
    availability_elements = list(descendants(header, "availability"))
    if not availability_elements:
        raise LicenseRejectedError(f"No teiHeader availability text in {source_id}")
    license_text = normalize_whitespace(
        " ".join("".join(element.itertext()) for element in availability_elements)
    )
    if not license_text:
        raise LicenseRejectedError(f"Empty teiHeader availability text in {source_id}")
    # Licence URLs often live only in ref/@target, so attributes are checked as well as text.
    targets = " ".join(
        value
        for element in availability_elements
        for node in element.iter()
        for value in node.attrib.values()
    )
    denied = LICENSE_DENY_RE.search(f"{license_text} {targets}")
    if denied:
        raise LicenseRejectedError(
            f"teiHeader availability for {source_id} has non-commercial or no-derivatives terms "
            f"({denied.group(0)!r})"
        )
    availability_status = next(
        (str(element.attrib["status"]) for element in availability_elements if element.attrib.get("status")),
        None,
    )
    folded = license_text.casefold()
    for allowed in allowlist:
        phrases = [normalize_whitespace(str(item)).casefold() for item in allowed["required_phrases"]]
        matched = next((phrase for phrase in phrases if phrase and phrase in folded), None)
        if matched:
            return {
                "license_id": str(allowed["license_id"]),
                "license_name": str(allowed.get("name") or allowed["license_id"]),
                "matched_phrase": matched,
                "availability_text": license_text,
                # TEI availability/@status (SARIT and Saktumiva 2 say "restricted"). Recorded
                # for human licence review; it does not by itself reject the file.
                "availability_status": availability_status,
            }
    raise LicenseRejectedError(
        f"teiHeader availability for {source_id} has no allowlisted reusable license"
    )


def header_attribution(root: ET.Element) -> dict[str, list[str]]:
    header = next((element for element in root if local_name(element.tag) == "teiheader"), None)
    if header is None:
        return {"authors": [], "editors": [], "authorities": [], "publishers": []}

    def values(name: str) -> list[str]:
        found: list[str] = []
        for element in descendants(header, name):
            text = normalize_whitespace("".join(element.itertext()))
            if text and text not in found:
                found.append(text)
        return found

    return {
        "authors": values("author"),
        "editors": values("editor"),
        "authorities": values("authority"),
        "publishers": values("publisher"),
    }


def explicit_sushruta_status(root: ET.Element) -> tuple[str, str | None]:
    """Keep provisional unless editionStmt explicitly says final or verified."""
    header = next((element for element in root if local_name(element.tag) == "teiheader"), None)
    if header is None:
        return "provisional", None
    statements = [
        normalize_whitespace("".join(element.itertext()))
        for element in descendants(header, "editionstmt")
    ]
    statement = normalize_whitespace(" ".join(filter(None, statements))) or None
    if statement and re.search(
        r"\b(?:final|verified)\s+(?:edition|text)\b|"
        r"\b(?:edition|text)\s+(?:is\s+)?(?:final|verified)\b|"
        r"\bstatus\s*[:=]\s*(?:final|verified)\b",
        statement,
        flags=re.IGNORECASE,
    ):
        return statement, statement
    return "provisional", statement


def source_metadata(
    source: Mapping[str, Any],
    integrity: Mapping[str, str],
    license_info: Mapping[str, str],
    header_credit: Mapping[str, list[str]],
) -> dict[str, Any]:
    return {
        "source_id": source["source_id"],
        "url": source["url"],
        "repository": source["repository"],
        "ref": source["ref"],
        "file_path": source["file_path"],
        "sha256": integrity["sha256"],
        "fetched_at": integrity["fetched_at"],
        "attribution": source["attribution"],
        "tei_header_credit": dict(header_credit),
        "license": dict(license_info),
    }


def base_passage(
    source: Mapping[str, Any],
    source_info: Mapping[str, Any],
    canonical_reference: str,
    text: str,
    edition_status: str,
) -> dict[str, Any]:
    passage_id = stable_id("classical", str(source["source_id"]), canonical_reference)
    return {
        "schema_version": SCHEMA_VERSION,
        "passage_id": passage_id,
        "corpus_type": "classical_ayurveda",
        "evidence_category": "classical_tradition",
        "work": source["work"],
        "canonical_reference": canonical_reference,
        "text": text,
        "language": source["language"],
        "edition_status": edition_status,
        "source": dict(source_info),
    }


def parse_sushruta(
    root: ET.Element,
    source: Mapping[str, Any],
    source_info: Mapping[str, Any],
) -> list[dict[str, Any]]:
    edition_status, edition_statement = explicit_sushruta_status(root)
    passages: list[dict[str, Any]] = []
    sthana_divisions = [
        element
        for element in root.iter()
        if local_name(element.tag) == "div" and normalized_type(element.get("type")) == "sthana"
    ]
    if not sthana_divisions:
        raise SourceRejectedError(f"No sthāna divisions found in {source['source_id']}")

    for sthana in sthana_divisions:
        sthana_number = str(sthana.get("n") or source.get("sthana_number") or "") or None
        sthana_headings = direct_head_texts(sthana)
        sthana_name = str(source.get("sthana_name") or heading_name(sthana_headings, "sthāna") or "") or None
        chapters = [
            element
            for element in direct_children(sthana, "div")
            if normalized_type(element.get("type")) == "adhyaya"
        ]
        for chapter in chapters:
            adhyaya_number = str(chapter.get("n") or "") or None
            chapter_headings = direct_head_texts(chapter)
            adhyaya_name = heading_name(chapter_headings, "adhyāya")
            for stanza in descendants(chapter, "lg"):
                xml_id = stanza.get(XML_ID) or stanza.get("id")
                if not xml_id or not xml_id.startswith("SS"):
                    continue
                lines = [text_without(line) for line in descendants(stanza, "l")]
                text = normalize_whitespace(" ".join(line for line in lines if line))
                if not text:
                    LOGGER.warning("Skipping empty Suśruta passage %s", xml_id)
                    continue
                passage = base_passage(source, source_info, xml_id, text, edition_status)
                passage.update(
                    {
                        "xml_id": xml_id,
                        "line_ids": [],
                        "sthana": {
                            "number": sthana_number,
                            "name": sthana_name,
                            "headings": sthana_headings,
                        },
                        "adhyaya": {
                            "number": adhyaya_number,
                            "name": adhyaya_name,
                            "headings": chapter_headings,
                        },
                        "edition_statement": edition_statement,
                    }
                )
                passages.append(passage)
    if not passages:
        raise SourceRejectedError(f"No Suśruta passages found in {source['source_id']}")
    return passages


def canonical_ah_reference(line_ids: Sequence[str]) -> str:
    references: list[str] = []
    for line_id in line_ids:
        match = AH_REFERENCE_RE.match(line_id)
        references.append(match.group(1) if match else line_id)
    unique = list(dict.fromkeys(references))
    if len(unique) != 1:
        raise SourceRejectedError(f"Aṣṭāṅgahṛdaya stanza has inconsistent line IDs: {line_ids}")
    return unique[0]


def parse_astangahrdaya(
    root: ET.Element,
    source: Mapping[str, Any],
    source_info: Mapping[str, Any],
) -> list[dict[str, Any]]:
    passages: list[dict[str, Any]] = []
    parts = [
        element
        for element in root.iter()
        if local_name(element.tag) == "div" and normalized_type(element.get("type")) == "part"
    ]
    if not parts:
        raise SourceRejectedError(f"No part divisions found in {source['source_id']}")

    for part in parts:
        part_number = str(part.get("n") or "") or None
        part_headings = direct_head_texts(part)
        part_name = heading_name(part_headings, "part")
        chapters = [
            element
            for element in direct_children(part, "div")
            if normalized_type(element.get("type")) == "chapter"
        ]
        for chapter in chapters:
            chapter_number = str(chapter.get("n") or "") or None
            chapter_headings = direct_head_texts(chapter)
            chapter_name = heading_name(chapter_headings, "chapter")
            for stanza in descendants(chapter, "lg"):
                if normalized_type(stanza.get("type")) != "stanza":
                    continue
                line_elements = list(descendants(stanza, "l"))
                line_ids = [line.get(XML_ID) or line.get("id") or "" for line in line_elements]
                if not line_ids or any(not line_id for line_id in line_ids):
                    raise SourceRejectedError(
                        f"Aṣṭāṅgahṛdaya stanza without complete line IDs in part {part_number}, chapter {chapter_number}"
                    )
                canonical_reference = canonical_ah_reference(line_ids)
                line_texts = [text_without(line) for line in line_elements]
                text = normalize_whitespace(" ".join(line for line in line_texts if line))
                if not text:
                    LOGGER.warning("Skipping empty Aṣṭāṅgahṛdaya stanza %s", canonical_reference)
                    continue
                passage = base_passage(
                    source,
                    source_info,
                    canonical_reference,
                    text,
                    str(source["edition_status"]),
                )
                passage.update(
                    {
                        "xml_id": None,
                        "line_ids": line_ids,
                        "part": {
                            "number": part_number,
                            "name": part_name,
                            "headings": part_headings,
                        },
                        "chapter": {
                            "number": chapter_number,
                            "name": chapter_name,
                            "headings": chapter_headings,
                        },
                        "sthana": {
                            "number": part_number,
                            "name": part_name,
                            "headings": part_headings,
                        },
                        "adhyaya": {
                            "number": chapter_number,
                            "name": chapter_name,
                            "headings": chapter_headings,
                        },
                    }
                )
                passages.append(passage)
    if not passages:
        raise SourceRejectedError(f"No Aṣṭāṅgahṛdaya stanzas found in {source['source_id']}")
    return passages


def parse_source(
    content: bytes,
    source: Mapping[str, Any],
    integrity: Mapping[str, str],
    allowlist: Sequence[Mapping[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    root = parse_tei(content, str(source["source_id"]))
    license_info = validate_tei_license(root, str(source["source_id"]), allowlist)
    credits = header_attribution(root)
    metadata = source_metadata(source, integrity, license_info, credits)
    if source["parser"] == "sushruta":
        passages = parse_sushruta(root, source, metadata)
    else:
        passages = parse_astangahrdaya(root, source, metadata)
    return passages, metadata


def natural_reference_key(reference: str) -> tuple[Any, ...]:
    return tuple(int(part) if part.isdigit() else part.casefold() for part in re.split(r"(\d+)", reference))


def deduplicate_and_sort(passages: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    unique: dict[str, dict[str, Any]] = {}
    for passage in passages:
        passage_id = passage["passage_id"]
        existing = unique.get(passage_id)
        if existing is None:
            unique[passage_id] = passage
        elif existing != passage:
            raise IngestError(f"Conflicting records generated for deterministic ID {passage_id}")
        else:
            LOGGER.info("Removed exact duplicate passage %s", passage_id)
    return sorted(
        unique.values(),
        key=lambda item: (
            item["source"]["source_id"],
            natural_reference_key(item["canonical_reference"]),
            item["passage_id"],
        ),
    )


def passages_to_retrieval_documents(passages: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Group passages by work + sthāna + adhyāya while retaining every citation."""
    grouped: dict[tuple[str, str, str, str, str], list[Mapping[str, Any]]] = defaultdict(list)
    for passage in passages:
        sthana = passage.get("sthana") or {}
        adhyaya = passage.get("adhyaya") or {}
        key = (
            str(passage.get("work") or ""),
            str(sthana.get("number") or ""),
            str(sthana.get("name") or ""),
            str(adhyaya.get("number") or ""),
            str(adhyaya.get("name") or ""),
        )
        grouped[key].append(passage)

    documents: list[dict[str, Any]] = []
    for key in sorted(grouped):
        work, sthana_number, sthana_name, adhyaya_number, adhyaya_name = key
        members = sorted(
            grouped[key], key=lambda item: natural_reference_key(str(item["canonical_reference"]))
        )
        source_ids = sorted({str(item["source"]["source_id"]) for item in members})
        grouping_identity = "\x1f".join((*key, *source_ids))
        references = [
            {
                "passage_id": item["passage_id"],
                "canonical_reference": item["canonical_reference"],
                "xml_id": item.get("xml_id"),
                "line_ids": list(item.get("line_ids") or []),
            }
            for item in members
        ]
        text = "\n".join(
            f"[{item['canonical_reference']}] {item['text']}" for item in members
        )
        documents.append(
            {
                "schema_version": SCHEMA_VERSION,
                "document_id": stable_id("classical_document", grouping_identity),
                "corpus_type": "classical_ayurveda",
                "evidence_category": "classical_tradition",
                "work": work,
                "sthana": {"number": sthana_number or None, "name": sthana_name or None},
                "adhyaya": {"number": adhyaya_number or None, "name": adhyaya_name or None},
                "language": sorted({str(item["language"]) for item in members}),
                "edition_status": sorted({str(item["edition_status"]) for item in members}),
                "source_ids": source_ids,
                "passage_count": len(members),
                "references": references,
                "text": text,
            }
        )
    return documents


def write_retrieval_documents(passages: Sequence[Mapping[str, Any]], path: Path) -> int:
    documents = passages_to_retrieval_documents(passages)
    atomic_write_jsonl(path, documents)
    return len(documents)


def build_manifest(
    source_manifest_path: Path,
    source_manifest_sha256: str,
    started_at: str,
    completed_at: str,
    configured_count: int,
    accepted: Sequence[Mapping[str, Any]],
    rejected: Sequence[Mapping[str, str]],
    passages: Sequence[Mapping[str, Any]],
    document_count: int | None,
) -> dict[str, Any]:
    by_work = Counter(str(passage["work"]) for passage in passages)
    by_source = Counter(str(passage["source"]["source_id"]) for passage in passages)
    licenses = [
        {
            "source_id": item["source_id"],
            "license_id": item["license"]["license_id"],
            "license_name": item["license"]["license_name"],
            "availability_text": item["license"]["availability_text"],
        }
        for item in accepted
    ]
    return {
        "schema_version": SCHEMA_VERSION,
        "build_started_at": started_at,
        "build_completed_at": completed_at,
        "sources_manifest": str(source_manifest_path),
        "sources_manifest_sha256": source_manifest_sha256,
        "source_counts": {
            "configured": configured_count,
            "accepted": len(accepted),
            "rejected": len(rejected),
        },
        "passage_counts": {
            "total": len(passages),
            "by_work": dict(sorted(by_work.items())),
            "by_source": dict(sorted(by_source.items())),
        },
        "retrieval_document_count": document_count,
        "licenses": licenses,
        "sources": list(accepted),
        "rejected_sources": list(rejected),
        "outputs": {
            "passages": "classical_passages.jsonl",
            "retrieval_documents": "classical_documents.jsonl" if document_count is not None else None,
            "raw_directory": "raw",
        },
    }


def ingest(args: argparse.Namespace) -> int:
    started_at = utc_now()
    source_manifest_path = args.sources_manifest.resolve()
    registry, registry_sha = load_sources_manifest(source_manifest_path)
    sources: list[Mapping[str, Any]] = registry["sources"]
    allowlist: list[Mapping[str, Any]] = registry["license_allowlist"]
    output_dir = args.output_dir.resolve()
    raw_dir = output_dir / "raw"
    output_dir.mkdir(parents=True, exist_ok=True)
    raw_dir.mkdir(parents=True, exist_ok=True)

    session = requests.Session()
    session.headers.update({"User-Agent": DEFAULT_USER_AGENT, "Accept": "application/xml,text/xml;q=0.9,*/*;q=0.1"})

    all_passages: list[dict[str, Any]] = []
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, str]] = []
    try:
        for source in sources:
            source_id = str(source["source_id"])
            try:
                content, integrity = read_or_fetch_source(
                    session,
                    source,
                    raw_dir,
                    args.refresh,
                    args.timeout,
                    args.retries,
                    args.backoff,
                )
                passages, metadata = parse_source(content, source, integrity, allowlist)
                all_passages.extend(passages)
                accepted.append(
                    {
                        **metadata,
                        "work": source["work"],
                        "parser": source["parser"],
                        "edition_status": passages[0]["edition_status"],
                        "passage_count": len(passages),
                    }
                )
                LOGGER.info("Accepted %s: %d passages", source_id, len(passages))
            except (SourceRejectedError, OSError, json.JSONDecodeError) as error:
                LOGGER.error("Rejected %s: %s", source_id, error)
                rejected.append({"source_id": source_id, "reason": str(error)})
    finally:
        session.close()

    passages = deduplicate_and_sort(all_passages)
    atomic_write_jsonl(output_dir / "classical_passages.jsonl", passages)
    document_count: int | None = None
    if args.write_documents:
        document_count = write_retrieval_documents(passages, output_dir / "classical_documents.jsonl")
    manifest = build_manifest(
        source_manifest_path,
        registry_sha,
        started_at,
        utc_now(),
        len(sources),
        accepted,
        rejected,
        passages,
        document_count,
    )
    atomic_write_json(output_dir / "classical_manifest.json", manifest)
    LOGGER.info(
        "Wrote %d passages from %d accepted sources (%d rejected) to %s",
        len(passages),
        len(accepted),
        len(rejected),
        output_dir,
    )
    if rejected:
        LOGGER.error("Ingestion completed with rejected sources; returning failure status")
        return 2
    return 0


def positive_float(value: str) -> float:
    parsed = float(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("value must be greater than zero")
    return parsed


def nonnegative_int(value: str) -> int:
    parsed = int(value)
    if parsed < 0:
        raise argparse.ArgumentTypeError("value must be zero or greater")
    return parsed


def build_argument_parser() -> argparse.ArgumentParser:
    default_manifest = Path(__file__).with_name("classical_sources.json")
    parser = argparse.ArgumentParser(
        description="Download, license-check, and parse approved classical Ayurveda TEI sources."
    )
    parser.add_argument("--sources-manifest", type=Path, default=default_manifest)
    parser.add_argument("--output-dir", type=Path, default=Path("classical_output"))
    parser.add_argument("--refresh", action="store_true", help="Refetch XML even when a raw checkpoint exists")
    parser.add_argument("--timeout", type=positive_float, default=45.0, help="HTTP timeout in seconds")
    parser.add_argument("--retries", type=nonnegative_int, default=3, help="Retries after the first HTTP attempt")
    parser.add_argument("--backoff", type=positive_float, default=1.0, help="Initial exponential backoff in seconds")
    parser.add_argument(
        "--log-level",
        choices=("DEBUG", "INFO", "WARNING", "ERROR"),
        default="INFO",
    )
    parser.add_argument(
        "--write-documents",
        action="store_true",
        help="Also write chapter-grouped classical_documents.jsonl for later RAG merging",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_argument_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=getattr(logging, args.log_level),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    try:
        return ingest(args)
    except (IngestError, OSError, ValueError) as error:
        LOGGER.error("Ingestion failed: %s", error)
        return 2


if __name__ == "__main__":
    sys.exit(main())
