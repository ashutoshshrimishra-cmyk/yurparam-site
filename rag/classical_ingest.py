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

SCHEMA_VERSION = "1.0"  # registry (classical_sources.json) schema
# 1.1: internal_reference / canonical_reference split, reference_kind, display_reference,
# header-derived edition and attribution, per-source diagnostics.
PASSAGE_SCHEMA_VERSION = "1.1"
REFERENCE_KINDS = ("verse", "unnumbered", "uncertain")
# MASTER_PLAN §3 licence lane. Only "cleared" and "review" may be parsed into the local
# index; "pending" and "blocked" are never downloaded. Public export needs cleared +
# redistribution_allowed.
LICENCE_STATUSES = ("cleared", "review", "pending", "blocked")
INGESTABLE_STATUSES = {"cleared", "review"}
DEFAULT_CANDIDATES_FILE = Path(__file__).with_name("source_candidates.json")
DEFAULT_DISPLAY_CONFIG = Path(__file__).with_name("classical_display.json")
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
# The only line-ID scheme the AH teiHeader documents: Ah.<part>.<chapter>.<verse><line>,
# e.g. Ah.1.9.019a. Two-letter "ab" (a joined line pair, printed "55ab") is the same scheme.
AH_REGULAR_LINE_RE = re.compile(r"^(Ah\.(\d+)\.(\d+)\.(\d+))([a-f]{1,2})$")
# The edition's own verse number printed at the end of a stanza: "… || 29+(1) ||".
AH_PRINTED_NUMBER_RE = re.compile(r"\|\|\s*([^|]*?)\s*\|\|\s*$")
AH_EDITORIAL_LABEL_RE = re.compile(r"^sic\s*\?$", re.IGNORECASE)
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
    if source["parser"] not in {"sushruta", "astangahrdaya", "caraka"}:
        raise IngestError(f"Unsupported parser for {source['source_id']}: {source['parser']}")
    parsed_url = urlparse(str(source["url"]))
    if parsed_url.scheme != "https" or parsed_url.hostname != "raw.githubusercontent.com":
        raise IngestError(f"Source URL must be HTTPS raw.githubusercontent.com: {source['url']}")
    expected_path = f"/{source['repository']}/{source['ref']}/{source['file_path']}"
    if parsed_url.path != expected_path:
        raise IngestError(f"Source URL does not match repository/ref/file_path for {source['source_id']}")
    validate_licence_lane(source.get("licence_lane"), str(source["source_id"]))
    if source["parser"] == "sushruta" and source["edition_status"] != "provisional":
        raise IngestError(f"Suśruta registry status must be exactly 'provisional': {source['source_id']}")


def validate_licence_lane(lane: Any, source_id: str) -> None:
    if not isinstance(lane, dict):
        raise IngestError(f"Source {source_id} needs a licence_lane object")
    status = lane.get("status")
    if status not in LICENCE_STATUSES:
        raise IngestError(f"Source {source_id} has invalid licence_lane.status {status!r}")
    if not isinstance(lane.get("redistribution_allowed"), bool):
        raise IngestError(f"Source {source_id} licence_lane.redistribution_allowed must be true or false")
    if lane["redistribution_allowed"] and status != "cleared":
        raise IngestError(f"Source {source_id}: redistribution_allowed requires status 'cleared'")


def load_source_candidates(path: Path = DEFAULT_CANDIDATES_FILE) -> list[dict[str, Any]]:
    """Pending, review (owner-set, local only) and blocked candidates. Validated, never fetched."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    candidates = payload.get("candidates")
    if not isinstance(candidates, list):
        raise IngestError(f"{path.name} needs a candidates list")
    seen: set[str] = set()
    for candidate in candidates:
        source_id = str(candidate.get("source_id") or "")
        if not SOURCE_ID_RE.fullmatch(source_id) or source_id in seen:
            raise IngestError(f"Invalid or duplicate candidate source_id {source_id!r}")
        seen.add(source_id)
        validate_licence_lane(candidate.get("licence_lane"), source_id)
        lane = candidate["licence_lane"]
        if lane["status"] not in {"pending", "blocked", "review"}:
            raise IngestError(f"Candidate {source_id} must be pending, review or blocked; move cleared sources to the registry")
        if lane["status"] == "review" and not (lane.get("decided_by") and "local" in str(lane.get("scope", ""))):
            raise IngestError(f"Candidate {source_id}: a review lane needs decided_by and a local-only scope")
    return candidates


def permission_files_present(candidates: Sequence[Mapping[str, Any]], repo_root: Path) -> dict[str, bool]:
    """Which pending candidates now have an owner permission file (docs/permissions/<id>.md)."""
    return {
        str(item["source_id"]): (repo_root / str(item["permission_file"])).is_file()
        for item in candidates
        if item["licence_lane"]["status"] == "pending" and item.get("permission_file")
    }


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
    # The visible text and the licence link must name the same licence. SARIT's
    # Āyurvedadīpikā says "ShareAlike 4.0 Unported" but links to by-sa/3.0; such a file
    # must not be silently classified by whichever phrase happens to match first.
    folded_targets = targets.casefold()
    text_ids = {
        str(entry["license_id"])
        for entry in allowlist
        for phrase in entry["required_phrases"]
        if (phrase_folded := normalize_whitespace(str(phrase)).casefold()) and phrase_folded in folded
    }
    target_ids = {
        str(entry["license_id"])
        for entry in allowlist
        for phrase in entry["required_phrases"]
        if "/" in str(phrase)
        and (phrase_folded := normalize_whitespace(str(phrase)).casefold())
        and phrase_folded in folded_targets
    }
    if text_ids and target_ids and not (text_ids & target_ids):
        raise LicenseRejectedError(
            f"teiHeader availability for {source_id} is contradictory: text names "
            f"{sorted(text_ids)} but the licence link names {sorted(target_ids)}"
        )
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


def _element_text(element: ET.Element | None) -> str | None:
    if element is None:
        return None
    return normalize_whitespace("".join(element.itertext())) or None


def header_source_edition(root: ET.Element) -> dict[str, Any] | None:
    """Return the first <sourceDesc>/<bibl> as recorded in the TEI header, field by field."""
    header = next((element for element in root if local_name(element.tag) == "teiheader"), None)
    source_desc = next(descendants(header, "sourcedesc"), None) if header is not None else None
    bibl = next(direct_children(source_desc, "bibl"), None) if source_desc is not None else None
    if bibl is None:
        return None

    def first(name: str) -> str | None:
        return _element_text(next(direct_children(bibl, name), None))

    return {
        "title": first("title"),
        "authors": [text for item in direct_children(bibl, "author") if (text := _element_text(item))],
        "editors": [text for item in direct_children(bibl, "editor") if (text := _element_text(item))],
        "publisher": first("publisher"),
        "pub_place": first("pubplace"),
        "date": first("date"),
        "notes": [
            text
            for item in direct_children(bibl, "note")
            if not any(local_name(child.tag) == "code" for child in item) and (text := _element_text(item))
        ],
        "source": "teiHeader/fileDesc/sourceDesc/bibl",
    }


def header_responsibilities(root: ET.Element) -> list[dict[str, Any]]:
    """Every <respStmt> in the header as {resp, names}, in header order."""
    header = next((element for element in root if local_name(element.tag) == "teiheader"), None)
    if header is None:
        return []
    statements: list[dict[str, Any]] = []
    for statement in descendants(header, "respstmt"):
        resp = _element_text(next(direct_children(statement, "resp"), None))
        names = [
            text
            for child in statement
            if local_name(child.tag) in {"persname", "name", "orgname"} and (text := _element_text(child))
        ]
        if resp or names:
            statements.append({"resp": resp, "names": names})
    return statements


def attribution_statement(
    responsibilities: Sequence[Mapping[str, Any]], license_info: Mapping[str, Any], distributor: str | None
) -> str:
    """Human attribution line built only from header fields and the matched licence."""
    parts = [
        f"{statement['resp'].rstrip('.') if statement.get('resp') else 'Contributors'}: {', '.join(statement['names'])}"
        for statement in responsibilities
        if statement.get("names")
    ]
    if distributor:
        parts.append(f"distributed by {distributor}")
    parts.append(str(license_info.get("license_name") or license_info.get("license_id")))
    return "; ".join(parts)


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
    header_info: Mapping[str, Any] | None = None,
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
        "edition": header_info.get("edition") if header_info else None,
        "responsibilities": list(header_info.get("responsibilities", [])) if header_info else [],
        "attribution_statement": header_info.get("attribution_statement") if header_info else None,
        "license": dict(license_info),
        # Licence lane from the registry (MASTER_PLAN §3).
        "licence_lane": dict(source["licence_lane"]),
    }


def base_passage(
    source: Mapping[str, Any],
    source_info: Mapping[str, Any],
    internal_reference: str,
    text: str,
    edition_status: str,
    reference_kind: str = "verse",
    uncertainty_reasons: Sequence[str] = (),
) -> dict[str, Any]:
    """Common passage fields.

    ``internal_reference`` is always set and unique within a source; it drives the
    deterministic passage ID and ordering. ``canonical_reference`` is set only when the
    source itself gives a verse reference (``reference_kind == "verse"``). Unnumbered text
    and passages whose source ID has no documented meaning have no canonical reference
    and must not be cited as a verse number.
    """
    if reference_kind not in REFERENCE_KINDS:
        raise ValueError(f"Unknown reference kind {reference_kind!r}")
    passage_id = stable_id("classical", str(source["source_id"]), internal_reference)
    return {
        "schema_version": PASSAGE_SCHEMA_VERSION,
        "passage_id": passage_id,
        "corpus_type": "classical_ayurveda",
        "evidence_category": "classical_tradition",
        "work": source["work"],
        "internal_reference": internal_reference,
        "canonical_reference": internal_reference if reference_kind == "verse" else None,
        "reference_kind": reference_kind,
        "reference_uncertain": reference_kind == "uncertain",
        "citable_as_verse": reference_kind == "verse",
        "uncertainty_reasons": list(uncertainty_reasons),
        "text": text,
        "language": source["language"],
        "edition_status": edition_status,
        "source": dict(source_info),
    }


def parse_sushruta(
    root: ET.Element,
    source: Mapping[str, Any],
    source_info: Mapping[str, Any],
    diagnostics: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    diagnostics = {} if diagnostics is None else diagnostics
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
                    # Saktumiva 2 has many <lg xml:id> holding only an empty <l/>; one summary
                    # line is logged per source instead of a warning per stanza (audit A-19).
                    diagnostics.setdefault("skipped_empty_stanza_ids", []).append(xml_id)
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


def ah_line_content(line: ET.Element, line_id: str) -> dict[str, Any]:
    """Split one AH <l> into text, variant notes, page references and editorial remarks."""
    parts: list[str] = []
    found: dict[str, list[dict[str, Any]]] = {
        "variants": [], "page_refs": [], "remarks": [], "inline_labels": []
    }

    def visit(node: ET.Element) -> None:
        if node.text:
            parts.append(node.text)
        for child in node:
            name = local_name(child.tag)
            if name == "label":
                label = normalize_whitespace("".join(child.itertext()))
                if label == line_id:
                    pass  # the verse-number label repeats the xml:id
                elif AH_EDITORIAL_LABEL_RE.fullmatch(label):
                    found["remarks"].append({"remark": label, "line_id": line_id})
                elif label:
                    # Two lines wrap Sanskrit syllables in <label> ("rasāñja<label>na</label>").
                    # Dropping them would delete text, so they stay inline and are logged.
                    parts.append(label)
                    found["inline_labels"].append({"text": label, "line_id": line_id})
            elif name == "note":
                note_text = normalize_whitespace("".join(child.itertext()))
                if normalized_type(child.get("type")) == "variants":
                    found["variants"].append(
                        {"type": "note", "reading": note_text, "resp": child.get("resp"), "line_id": line_id}
                    )
                elif note_text:
                    found["page_refs"].append(
                        {
                            "text": note_text,
                            "crefs": [ref.get("cRef") for ref in descendants(child, "ref") if ref.get("cRef")],
                            "line_id": line_id,
                        }
                    )
            elif name not in EXCLUDED_INLINE_TAGS:
                visit(child)
            if child.tail:
                parts.append(child.tail)

    visit(line)
    return {"text": normalize_whitespace("".join(parts)), **found}


def ah_reference_check(
    line_ids: Sequence[str],
    part_number: str | None,
    chapter_number: str | None,
    printed_number: str | None,
    remarks: Sequence[Mapping[str, Any]],
) -> tuple[str | None, list[str]]:
    """Return (verse reference or None, reasons the reference is uncertain)."""
    matches = [AH_REGULAR_LINE_RE.fullmatch(line_id) for line_id in line_ids]
    if not line_ids:
        return None, ["stanza has no line IDs"]
    if not all(matches):
        irregular = [line_id for line_id, match in zip(line_ids, matches, strict=True) if not match]
        return None, [
            "line ID pattern not documented in the TEI header "
            f"(documented: Ah.<part>.<chapter>.<verse><line>): {', '.join(irregular)}"
        ]
    bases = sorted({match.group(1) for match in matches if match})
    if len(bases) != 1:
        return None, [f"lines name different verses: {', '.join(bases)}"]
    match = matches[0]
    assert match is not None
    reasons: list[str] = []
    if (str(int(match.group(2))), str(int(match.group(3)))) != (str(part_number), str(chapter_number)):
        reasons.append(f"ID part/chapter {match.group(2)}.{match.group(3)} differs from its division {part_number}.{chapter_number}")
    verse = int(match.group(4))
    if printed_number is not None and not re.fullmatch(
        rf"0*{verse}(?:[a-f]{{1,2}})?", printed_number.replace(" ", "")
    ):
        reasons.append(f"printed verse number {printed_number!r} differs from ID verse {verse}")
    if remarks:
        reasons.append("editor marked the stanza: " + "; ".join(str(item["remark"]) for item in remarks))
    return bases[0], reasons


def parse_astangahrdaya(
    root: ET.Element,
    source: Mapping[str, Any],
    source_info: Mapping[str, Any],
    diagnostics: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Parse SARIT's Aṣṭāṅgahṛdaya. Only duplicate IDs or references reject the file.

    A stanza gets a canonical verse reference only when every line ID follows the scheme
    the header documents and agrees with its division and printed verse number. Every
    other stanza is kept with its source-native line IDs and ``reference_uncertain``.
    """
    diagnostics = {} if diagnostics is None else diagnostics
    passages: list[dict[str, Any]] = []
    parts = [
        element
        for element in root.iter()
        if local_name(element.tag) == "div" and normalized_type(element.get("type")) == "part"
    ]
    if not parts:
        raise SourceRejectedError(f"No part divisions found in {source['source_id']}")

    seen_ids: set[str] = set()
    seen_references: set[str] = set()
    for part in parts:
        part_number = str(part.get("n") or "") or None
        part_headings = direct_head_texts(part)
        part_name = heading_name(part_headings, "part")
        part_page_refs = [
            {
                "text": normalize_whitespace("".join(note.itertext())),
                "crefs": [ref.get("cRef") for ref in descendants(note, "ref") if ref.get("cRef")],
            }
            for note in direct_children(part, "note")
        ]
        chapters = [
            element
            for element in direct_children(part, "div")
            if normalized_type(element.get("type")) == "chapter"
        ]
        for chapter in chapters:
            chapter_number = str(chapter.get("n") or "") or None
            chapter_headings = direct_head_texts(chapter)
            chapter_name = heading_name(chapter_headings, "chapter")
            chapter_page_refs = [
                {
                    "text": normalize_whitespace("".join(note.itertext())),
                    "crefs": [ref.get("cRef") for ref in descendants(note, "ref") if ref.get("cRef")],
                }
                for note in direct_children(chapter, "note")
            ]
            for stanza in descendants(chapter, "lg"):
                if normalized_type(stanza.get("type")) != "stanza":
                    continue
                line_elements = list(descendants(stanza, "l"))
                line_ids = [str(line.get(XML_ID) or line.get("id") or "").strip() for line in line_elements]
                for line_id in line_ids:
                    if not line_id:
                        continue
                    if line_id in seen_ids:
                        raise SourceRejectedError(f"Aṣṭāṅgahṛdaya xml:id {line_id} occurs twice")
                    seen_ids.add(line_id)
                contents = [
                    ah_line_content(line, line_id) for line, line_id in zip(line_elements, line_ids, strict=True)
                ]
                text = normalize_whitespace(" ".join(item["text"] for item in contents if item["text"]))
                if not text:
                    diagnostics.setdefault("skipped_empty_stanza_ids", []).append(line_ids[0] if line_ids else "?")
                    continue
                printed = AH_PRINTED_NUMBER_RE.search(contents[-1]["text"]) if contents else None
                printed_number = normalize_whitespace(printed.group(1)) if printed else None
                remarks = [remark for item in contents for remark in item["remarks"]]
                reference, reasons = ah_reference_check(
                    [line_id for line_id in line_ids if line_id], part_number, chapter_number, printed_number, remarks
                )
                if any(not line_id for line_id in line_ids):
                    reasons.append("a line in this stanza has no xml:id")
                kind = "verse" if reference and not reasons else "uncertain"
                # Uncertain stanzas are keyed "uncertain:<first native line ID>". The prefix keeps
                # them apart from verse references: the live file has a stray line ID
                # "Ah.1.3.002" (printed "58ū̆") spelled like the real verse Ah.1.3.002.
                internal_reference = (
                    reference if kind == "verse" else "uncertain:" + next(line_id for line_id in line_ids if line_id)
                )
                if internal_reference in seen_references:
                    raise SourceRejectedError(f"Aṣṭāṅgahṛdaya reference {internal_reference} occurs twice")
                seen_references.add(internal_reference)
                passage = base_passage(
                    source,
                    source_info,
                    internal_reference,
                    text,
                    str(source["edition_status"]),
                    reference_kind=kind,
                    uncertainty_reasons=reasons,
                )
                part_info = {
                    "number": part_number,
                    "name": part_name,
                    "headings": part_headings,
                    "edition_page_references": part_page_refs,
                }
                chapter_info = {
                    "number": chapter_number,
                    "name": chapter_name,
                    "headings": chapter_headings,
                    # Margin notes under the chapter div: page references to the Kuṇṭe & Navare
                    # (K edn) and Vogel (V edn) editions.
                    "edition_page_references": chapter_page_refs,
                }
                passage.update(
                    {
                        "xml_id": None,
                        "line_ids": line_ids,
                        "printed_number": printed_number,
                        "part": part_info,
                        "chapter": chapter_info,
                        "sthana": dict(part_info),
                        "adhyaya": dict(chapter_info),
                        "variant_readings": [v for item in contents for v in item["variants"]],
                        "edition_page_references": [r for item in contents for r in item["page_refs"]],
                        "editorial_remarks": remarks,
                        "label_text_kept_inline": [x for item in contents for x in item["inline_labels"]],
                    }
                )
                passages.append(passage)
    if not passages:
        raise SourceRejectedError(f"No Aṣṭāṅgahṛdaya stanzas found in {source['source_id']}")
    for sequence, passage in enumerate(passages):
        passage["sequence"] = sequence
    return passages


# SARIT carakasamhita.xml IDs: Ca.<sthāna>.<adhyāya>[.<pāda>].<verse>[.<sub>][-<part>][ab|cd|ef|a|b]
CA_ID_RE = re.compile(r"^Ca((?:\.\d+)+)(-\d+)?([a-f]{1,2})?$")
# Visible label form of sub-numbered verses, e.g. "Ca.2.7.7,(1)" for Ca.2.7.7.1.
CA_LABEL_SUBNUMBER_RE = re.compile(r"^(Ca(?:\.\d+)+),\((\d+)\)$")
# "(&…)" marks text of a printed-edition footnote placed in the e-text (see the TEI header).
CA_FOOTNOTE_SPAN_RE = re.compile(r"\(&([^()]*?)&?\)")
CA_COLOPHON_NAME_RE = re.compile(r"(\S+)\s+nāma\b")
# Inline variant written as "{<siglum>.<reading>}", e.g. "{ṅ.okasātmyaṃ}" (11 in the live file).
CA_BRACE_VARIANT_RE = re.compile(r"\{\s*([^{}.\s]+)\.\s*([^{}]*?)\s*\}")
# Keep <lem> (the edition's reading); <rdg>, <note>, <label>, <head> and <trailer> stay excluded.
CARAKA_EXCLUDED_TAGS = EXCLUDED_INLINE_TAGS - {"app"}


def caraka_heading(element: ET.Element) -> list[str]:
    return [normalize_whitespace(text.rstrip("/ ")) for text in direct_head_texts(element) if text.rstrip("/ ")]


def caraka_unit_text(element: ET.Element, line_id: str | None) -> tuple[str, list[dict[str, Any]]]:
    """Return the edition text of one <l> or <p> and the variant readings removed from it."""
    parts: list[str] = []
    variants: list[dict[str, Any]] = []
    pending: list[tuple[int, dict[str, Any]]] = []

    def visit(node: ET.Element) -> None:
        if node.text:
            parts.append(node.text)
        for child in node:
            name = local_name(child.tag)
            if name == "note":
                reading = normalize_whitespace("".join(child.itertext()))
                if reading:
                    pending.append((len(parts), {"type": "note", "reading": reading, "line_id": line_id}))
            elif name == "app":
                lemma = next((child_lem for child_lem in direct_children(child, "lem")), None)
                for rdg in descendants(child, "rdg"):
                    pending.append(
                        (
                            len(parts),
                            {
                                "type": "rdg",
                                "reading": normalize_whitespace("".join(rdg.itertext())),
                                "witness": rdg.get("wit"),
                                "lemma": normalize_whitespace("".join(lemma.itertext())) if lemma is not None else None,
                                "lemma_witness": lemma.get("wit") if lemma is not None else None,
                                "line_id": line_id,
                            },
                        )
                    )
                if lemma is not None:
                    visit(lemma)
            elif name not in CARAKA_EXCLUDED_TAGS:
                visit(child)
            if child.tail:
                parts.append(child.tail)

    visit(element)
    for index, variant in pending:
        # Locates the reading in the text: the edition words that follow the note.
        variant["following_text"] = normalize_whitespace("".join(parts[index:]).replace("&", ""))[:60]
        variants.append(variant)
    # SARIT's e-text often has no space where an anchor or note sat; keep the raw join.
    joined = "".join(parts)
    # Inline variants written as plain text "{<siglum>.<reading>}" are moved out like notes.
    for match in CA_BRACE_VARIANT_RE.finditer(joined):
        variants.append(
            {
                "type": "inline_brace",
                "siglum": match.group(1),
                "reading": normalize_whitespace(match.group(2)),
                "line_id": line_id,
                "following_text": normalize_whitespace(joined[match.end():].replace("&", ""))[:60],
            }
        )
    joined = CA_BRACE_VARIANT_RE.sub(" ", joined)
    return normalize_whitespace(joined), variants


def normalize_caraka_id(
    raw_id: str | None, label: str | None, division: Sequence[str]
) -> tuple[str | None, list[dict[str, str]], dict[str, str] | None]:
    """Return (usable id, corrections applied, rejection) for one SARIT Caraka xml:id."""
    if raw_id is None or not raw_id.strip():
        return None, [], None
    corrections: list[dict[str, str]] = []
    value = raw_id.strip()
    if value != raw_id:
        corrections.append({"original": raw_id, "corrected": value, "rule": "removed surrounding whitespace"})
    compact_label = re.sub(r"\s+", "", label or "")
    label_match = CA_LABEL_SUBNUMBER_RE.fullmatch(compact_label)
    if label_match:
        from_label = f"{label_match.group(1)}.{label_match.group(2)}"
        if from_label != value:
            corrections.append(
                {"original": value, "corrected": from_label, "rule": f"rebuilt from visible label {compact_label!r}"}
            )
            value = from_label
    elif compact_label and compact_label != value:
        corrections.append(
            {"original": compact_label, "corrected": value, "rule": "visible label differs from xml:id; xml:id kept"}
        )
    if ".-" in value:
        fixed = value.replace(".-", "-")
        corrections.append({"original": value, "corrected": fixed, "rule": "normalised '.-' to '-' like sibling IDs"})
        value = fixed
    match = CA_ID_RE.fullmatch(value)
    if not match:
        return None, corrections, {"xml_id": raw_id, "reason": "does not match the Ca.<sthāna>.<adhyāya>.<verse> scheme"}
    numbers = match.group(1).split(".")[1:]
    expected = list(division)
    if numbers[: len(expected)] != expected or len(numbers) <= len(expected):
        return (
            None,
            corrections,
            {
                "xml_id": raw_id,
                "reason": f"does not name a verse inside its division Ca.{'.'.join(expected)}",
            },
        )
    return value, corrections, None


def caraka_base_reference(xml_id: str) -> str:
    """Group half-verse IDs (ab/cd/ef) into one verse reference.

    A single letter is not a half-verse: ``Ca.5.1.9a`` and ``Ca.5.1.9b`` are separate
    paragraphs with other text between them, so they keep their own references.
    """
    match = CA_ID_RE.fullmatch(xml_id)
    if not match:
        raise ValueError(f"Not a usable Caraka ID: {xml_id}")
    suffix = match.group(3) or ""
    kept = "" if suffix in {"ab", "cd", "ef"} else suffix
    return f"Ca{match.group(1)}{match.group(2) or ''}{kept}"


def caraka_units(division: ET.Element) -> Iterator[tuple[str | None, str | None, ET.Element, int | None]]:
    """Yield (xml:id, label, element, verse-group key) for each <l>/<p> in document order."""
    for group_index, child in enumerate(division):
        name = local_name(child.tag)
        if name == "lg":
            group_id = child.get(XML_ID)
            for position, line in enumerate(direct_children(child, "l")):
                raw_id = line.get(XML_ID) or (group_id if position == 0 else None)
                label = next((text_without(item, set()) for item in direct_children(line, "label")), None)
                yield raw_id, label, line, group_index
        elif name == "p":
            label = next((text_without(item, set()) for item in direct_children(child, "label")), None)
            yield child.get(XML_ID), label, child, None


def finish_caraka_text(raw_text: str, span_open: bool) -> tuple[str, list[str], bool, bool]:
    """Separate contained edition-footnote spans; flag spans that cross passage boundaries."""
    footnotes = [normalize_whitespace(item) for item in CA_FOOTNOTE_SPAN_RE.findall(raw_text)]
    text = CA_FOOTNOTE_SPAN_RE.sub(" ", raw_text)
    unresolved = span_open
    for character_index, character in enumerate(text):
        if text.startswith("(&", character_index):
            span_open = True
            unresolved = True
        elif character == ")" and span_open:
            span_open = False
            unresolved = True
    # A bare "&" is only a footnote anchor; it can sit inside a word, so it is removed, not spaced.
    text = normalize_whitespace(text.replace("&", ""))
    return text, [item for item in footnotes if item], unresolved, span_open


def parse_caraka(
    root: ET.Element,
    source: Mapping[str, Any],
    source_info: Mapping[str, Any],
) -> list[dict[str, Any]]:
    body = next((element for element in root.iter() if local_name(element.tag) == "body"), None)
    if body is None:
        raise SourceRejectedError(f"No <body> in {source['source_id']}")
    sthanas = [child for child in direct_children(body, "div") if child.get("n")]
    if not sthanas:
        raise SourceRejectedError(f"No sthāna divisions found in {source['source_id']}")

    passages: list[dict[str, Any]] = []
    used_references: set[str] = set()
    for sthana in sthanas:
        sthana_number = str(sthana.get("n"))
        sthana_headings = caraka_heading(sthana)
        sthana_info = {"number": sthana_number, "name": sthana_headings[0] if sthana_headings else None, "headings": sthana_headings}
        for adhyaya in direct_children(sthana, "div"):
            adhyaya_number = str(adhyaya.get("n") or "")
            padas = list(direct_children(adhyaya, "div"))
            leaves = [(pada, str(pada.get("n") or "")) for pada in padas] if padas else [(adhyaya, None)]
            for leaf, pada_number in leaves:
                division = [sthana_number, adhyaya_number] + ([pada_number] if pada_number else [])
                trailers = [text_without(item, set()) for item in direct_children(leaf, "trailer")]
                colophon_names = [m.group(1) for t in trailers for m in [CA_COLOPHON_NAME_RE.search(t)] if m]
                adhyaya_headings = caraka_heading(adhyaya)
                adhyaya_info = {
                    "number": adhyaya_number,
                    "name": None if pada_number else (colophon_names[0] if colophon_names else None),
                    "headings": adhyaya_headings,
                    "colophon": None if pada_number else (trailers[0] if trailers else None),
                }
                pada_info = (
                    {
                        "number": pada_number,
                        "name": colophon_names[0] if colophon_names else None,
                        "headings": caraka_heading(leaf),
                        "colophon": trailers[0] if trailers else None,
                    }
                    if pada_number
                    else None
                )
                passages.extend(
                    caraka_leaf_passages(
                        leaf, division, source, source_info, sthana_info, adhyaya_info, pada_info, used_references
                    )
                )
    if not passages:
        raise SourceRejectedError(f"No Carakasaṃhitā passages found in {source['source_id']}")
    # Document order. Unnumbered passages ("Ca.1.4.7+1") and part IDs ("Ca.1.18.7-2") do not
    # sort reliably by reference, so output follows the e-text instead.
    for sequence, passage in enumerate(passages):
        passage["sequence"] = sequence
    return passages


def caraka_leaf_passages(
    leaf: ET.Element,
    division: Sequence[str],
    source: Mapping[str, Any],
    source_info: Mapping[str, Any],
    sthana_info: Mapping[str, Any],
    adhyaya_info: Mapping[str, Any],
    pada_info: Mapping[str, Any] | None,
    used_references: set[str],
) -> list[dict[str, Any]]:
    groups: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    last_numbered: str | None = None
    unnumbered_count: dict[str, int] = defaultdict(int)
    division_prefix = "Ca." + ".".join(division)

    for raw_id, label, element, group_key in caraka_units(leaf):
        xml_id, corrections, rejection = normalize_caraka_id(raw_id, label, division)
        text, variants = caraka_unit_text(element, xml_id or (raw_id.strip() if raw_id else None))
        if not xml_id and not text and not variants and not rejection:
            continue  # empty <l/> separators
        if xml_id:
            id_key = f"xml:id {xml_id}"
            if id_key in used_references:
                raise SourceRejectedError(f"Carakasaṃhitā xml:id {xml_id} occurs twice")
            used_references.add(id_key)
            reference = caraka_base_reference(xml_id)
            if not (current and current["numbered"] and current["reference"] == reference):
                if reference in used_references:
                    raise SourceRejectedError(f"Carakasaṃhitā reference {reference} occurs twice")
                used_references.add(reference)
                current = {"reference": reference, "numbered": True, "follows": None, "units": []}
                groups.append(current)
            last_numbered = reference
            current["line_ids"] = current.get("line_ids", []) + [xml_id]
        else:
            same_verse_group = current is not None and current["numbered"] and group_key is not None and current.get("group_key") == group_key
            # Consecutive unnumbered prose stays one passage; each unnumbered verse group is its own.
            continuing_unnumbered = (
                current is not None
                and not current["numbered"]
                and current["follows"] == last_numbered
                and current.get("group_key") == group_key
                and (group_key is not None or current.get("group_key") is None)
            )
            if not (same_verse_group or continuing_unnumbered):
                anchor = last_numbered or division_prefix
                unnumbered_count[anchor] += 1
                reference = f"{anchor}+{unnumbered_count[anchor]}"
                if reference in used_references:
                    raise SourceRejectedError(f"Carakasaṃhitā reference {reference} occurs twice")
                used_references.add(reference)
                current = {
                    "reference": reference,
                    "numbered": False,
                    "follows": last_numbered,
                    "units": [],
                    # Where the unnumbered text sits in the TEI: a standalone <lg> or <p> prose.
                    "origin": "verse_group" if group_key is not None else "prose",
                }
                groups.append(current)
        assert current is not None
        current["group_key"] = group_key
        current["units"].append(text)
        current.setdefault("variants", []).extend(variants)
        current.setdefault("corrections", []).extend(corrections)
        if rejection:
            current.setdefault("rejected", []).append(rejection)

    passages: list[dict[str, Any]] = []
    span_open = False
    for group in groups:
        text, footnotes, unresolved, span_open = finish_caraka_text(" ".join(group["units"]), span_open)
        if not text and not footnotes:
            LOGGER.warning("Skipping empty Carakasaṃhitā passage %s", group["reference"])
            continue
        # A numbered verse can sit wholly inside an edition-footnote span (Ca.1.27.277).
        # Its text is kept, but flagged so it is never presented as main-text reading.
        text_is_edition_footnote = not text
        if text_is_edition_footnote:
            text = " ".join(footnotes)
        passage = base_passage(
            source,
            source_info,
            group["reference"],
            text,
            str(source["edition_status"]),
            reference_kind="verse" if group["numbered"] else "unnumbered",
        )
        line_ids = group.get("line_ids", [])
        passage.update(
            {
                "xml_id": line_ids[0] if line_ids else None,
                "line_ids": line_ids,
                "numbered": group["numbered"],
                "unnumbered_origin": None if group["numbered"] else group.get("origin"),
                "follows_reference": group["follows"],
                "sthana": dict(sthana_info),
                "adhyaya": dict(adhyaya_info),
                "pada": dict(pada_info) if pada_info else None,
                "id_corrections": group.get("corrections", []),
                "rejected_xml_ids": group.get("rejected", []),
                "variant_readings": group.get("variants", []),
                "edition_footnotes": footnotes,
                "edition_footnote_unresolved": unresolved,
                "text_is_edition_footnote": text_is_edition_footnote,
            }
        )
        passages.append(passage)
    return passages


def load_display_config(path: Path = DEFAULT_DISPLAY_CONFIG) -> dict[str, Any]:
    config = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(config.get("works"), dict) or not isinstance(config.get("templates"), dict):
        raise IngestError(f"Display config {path} needs 'works' and 'templates'")
    return config


def _locus(reference: str, prefix: str) -> str:
    """'Ca.1.1.3' -> '1.3'; 'Ah.1.8.055' -> '8.55' (sthāna number dropped, leading zeros removed)."""
    body = reference[len(prefix) + 1 :] if reference.startswith(prefix + ".") else reference
    _sthana, _, rest = body.partition(".")
    return re.sub(r"(?<!\d)0+(?=\d)", "", rest)


def display_reference(passage: Mapping[str, Any], config: Mapping[str, Any]) -> dict[str, Any]:
    """Human citation labels built from the display config; never from UI code."""
    work = config["works"].get(str(passage["work"]))
    templates = config["templates"]
    internal = str(passage["internal_reference"])
    if work is None:
        return {"label": internal, "source_label": internal, "text_en": internal, "text_hi": internal}
    sthana_number = str((passage.get("sthana") or {}).get("number") or "")
    sthana = work["sthanas"].get(sthana_number, {})
    fields = {
        "work_abbr": work["abbreviation"],
        "sthana_abbr": sthana.get("abbreviation") or sthana_number,
        "sthana_name": sthana.get("name") or sthana_number,
        "id_label": work["id_label"],
        "chapter": str((passage.get("adhyaya") or {}).get("number") or ""),
    }
    kind = passage.get("reference_kind")
    if kind == "verse":
        canonical = str(passage["canonical_reference"])
        fields.update(locus=_locus(canonical, work["id_prefix"]), source_id=canonical)
        template = templates["verse"]
    elif kind == "unnumbered" and passage.get("follows_reference"):
        anchor = str(passage["follows_reference"])
        fields.update(anchor_locus=_locus(anchor, work["id_prefix"]), anchor_id=anchor)
        template = templates["unnumbered"]
    elif kind == "unnumbered":
        template = templates["unnumbered_at_start"]
    else:
        line_ids = list(passage.get("line_ids") or [])
        fields.update(
            source_id=line_ids[0] if line_ids else internal,
            printed=passage.get("printed_number") or "—",
        )
        template = templates["uncertain"]
    rendered = {key: value.format(**fields) for key, value in template.items()}
    rendered["template"] = kind if kind != "unnumbered" or passage.get("follows_reference") else "unnumbered_at_start"
    return rendered


def parse_source(
    content: bytes,
    source: Mapping[str, Any],
    integrity: Mapping[str, str],
    allowlist: Sequence[Mapping[str, Any]],
    display_config: Mapping[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    root = parse_tei(content, str(source["source_id"]))
    license_info = validate_tei_license(root, str(source["source_id"]), allowlist)
    credits = header_attribution(root)
    responsibilities = header_responsibilities(root)
    distributor = "SARIT" if "sarit" in str(license_info.get("availability_text", "")).casefold() else None
    header_info = {
        "edition": header_source_edition(root),
        "responsibilities": responsibilities,
        "attribution_statement": attribution_statement(responsibilities, license_info, distributor),
    }
    metadata = source_metadata(source, integrity, license_info, credits, header_info)
    diagnostics: dict[str, Any] = {}
    if source["parser"] == "sushruta":
        passages = parse_sushruta(root, source, metadata, diagnostics)
    elif source["parser"] == "caraka":
        passages = parse_caraka(root, source, metadata)
    else:
        passages = parse_astangahrdaya(root, source, metadata, diagnostics)
    config = load_display_config() if display_config is None else display_config
    for passage in passages:
        passage["display_reference"] = display_reference(passage, config)
    skipped = diagnostics.pop("skipped_empty_stanza_ids", [])
    if skipped:
        LOGGER.info(
            "%s: skipped %d empty stanzas (first: %s)", source["source_id"], len(skipped), ", ".join(skipped[:5])
        )
    diagnostics["skipped_empty_stanzas"] = {"count": len(skipped), "first_ids": skipped[:20]}
    diagnostics["reference_kinds"] = dict(Counter(str(item["reference_kind"]) for item in passages))
    metadata = {**metadata, "diagnostics": diagnostics}
    return passages, metadata


def natural_reference_key(reference: str) -> tuple[Any, ...]:
    return tuple(int(part) if part.isdigit() else part.casefold() for part in re.split(r"(\d+)", reference))


def passage_order_key(passage: Mapping[str, Any]) -> tuple[Any, ...]:
    sequence = passage.get("sequence")
    if isinstance(sequence, int):
        return (0, sequence)
    return (1, natural_reference_key(str(passage["internal_reference"])))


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
            passage_order_key(item),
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
            grouped[key], key=lambda item: (str(item["source"]["source_id"]), passage_order_key(item))
        )
        source_ids = sorted({str(item["source"]["source_id"]) for item in members})
        grouping_identity = "\x1f".join((*key, *source_ids))
        references = [
            {
                "passage_id": item["passage_id"],
                "internal_reference": item["internal_reference"],
                "canonical_reference": item.get("canonical_reference"),
                "reference_kind": item.get("reference_kind"),
                "citable_as_verse": item.get("citable_as_verse"),
                "display_label": (item.get("display_reference") or {}).get("label"),
                "xml_id": item.get("xml_id"),
                "line_ids": list(item.get("line_ids") or []),
                # Present for sources that mark them (Caraka); None elsewhere.
                "numbered": item.get("numbered"),
                "text_is_edition_footnote": item.get("text_is_edition_footnote"),
            }
            for item in members
        ]

        def cited_line(item: Mapping[str, Any]) -> str:
            display = item.get("display_reference") or {}
            reference = str(display.get("label") or item["internal_reference"])
            if item.get("text_is_edition_footnote"):
                reference += "; printed-edition footnote"
            return f"[{reference}] {item['text']}"

        text = "\n".join(cited_line(item) for item in members)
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


# Fields withheld from any public export until the owner has reviewed their licence:
# printed-edition footnotes, variant readings and edition page references.
PUBLIC_WITHHELD_FIELDS = ("edition_footnotes", "variant_readings", "edition_page_references")


def public_export_passages(passages: Sequence[Mapping[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Return passages allowed in a public/Hugging Face export, plus an exclusion report.

    Only sources whose licence lane is ``cleared`` with ``redistribution_allowed`` are exported.
    Withheld fields are removed. Passages whose text is, or may contain, printed-edition
    footnote text are left out entirely.
    """
    public: list[dict[str, Any]] = []
    excluded_sources: Counter[str] = Counter()
    excluded_passages: Counter[str] = Counter()
    for passage in passages:
        source = passage["source"]
        lane = source.get("licence_lane") or {}
        if lane.get("status") != "cleared" or lane.get("redistribution_allowed") is not True:
            excluded_sources[
                f"{source['source_id']} (licence_lane: {lane.get('status') or 'missing'}, "
                f"redistribution_allowed: {lane.get('redistribution_allowed')})"
            ] += 1
            continue
        if passage.get("text_is_edition_footnote"):
            excluded_passages["text is a printed-edition footnote"] += 1
            continue
        if passage.get("edition_footnote_unresolved"):
            excluded_passages["text may contain printed-edition footnote text"] += 1
            continue
        public.append({key: value for key, value in passage.items() if key not in PUBLIC_WITHHELD_FIELDS})
    report = {
        "policy": "Only licence_lane cleared + redistribution_allowed sources. Withheld fields: " + ", ".join(PUBLIC_WITHHELD_FIELDS) + ".",
        "exported_passages": len(public),
        "excluded_sources": dict(sorted(excluded_sources.items())),
        "excluded_passages": dict(sorted(excluded_passages.items())),
        "withheld_fields": list(PUBLIC_WITHHELD_FIELDS),
    }
    return public, report


def write_public_export(passages: Sequence[Mapping[str, Any]], directory: Path) -> dict[str, Any]:
    public, report = public_export_passages(passages)
    directory.mkdir(parents=True, exist_ok=True)
    atomic_write_jsonl(directory / "classical_passages.jsonl", public)
    documents = passages_to_retrieval_documents(public)
    atomic_write_jsonl(directory / "classical_documents.jsonl", documents)
    sources: dict[str, Mapping[str, Any]] = {}
    for passage in public:
        sources.setdefault(str(passage["source"]["source_id"]), passage["source"])
    report.update(
        {
            "schema_version": PASSAGE_SCHEMA_VERSION,
            "generated_at": utc_now(),
            "document_count": len(documents),
            "sources": [
                {
                    "source_id": source_id,
                    "license": source["license"],
                    "licence_lane": source.get("licence_lane"),
                    "attribution_statement": source.get("attribution_statement"),
                    "edition": source.get("edition"),
                    "url": source.get("url"),
                    "sha256": source.get("sha256"),
                }
                for source_id, source in sorted(sources.items())
            ],
        }
    )
    atomic_write_json(directory / "public_manifest.json", report)
    return report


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
        "schema_version": PASSAGE_SCHEMA_VERSION,
        "registry_schema_version": SCHEMA_VERSION,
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
            "by_reference_kind": dict(sorted(Counter(str(p.get("reference_kind")) for p in passages).items())),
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
    skipped_by_lane: list[dict[str, str]] = []
    try:
        for source in sources:
            source_id = str(source["source_id"])
            lane_status = source["licence_lane"]["status"]
            if lane_status not in INGESTABLE_STATUSES:
                LOGGER.info("Not fetching %s: licence lane is %s", source_id, lane_status)
                skipped_by_lane.append({"source_id": source_id, "licence_lane": lane_status})
                continue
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
    if args.public_export_dir:
        public_report = write_public_export(passages, args.public_export_dir.resolve())
        manifest["public_export"] = {"directory": str(args.public_export_dir), **{
            key: public_report[key] for key in ("exported_passages", "excluded_sources", "excluded_passages", "withheld_fields")
        }}
    manifest["skipped_by_licence_lane"] = skipped_by_lane
    manifest["licence_lanes"] = {
        str(source["source_id"]): source["licence_lane"]["status"] for source in sources
    }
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
    parser.add_argument(
        "--public-export-dir",
        type=Path,
        help=(
            "Also write a public subset (licence-accepted sources only, without footnotes, "
            "variant readings or page references). Only this directory may be uploaded."
        ),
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
