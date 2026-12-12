#!/usr/bin/env python3
"""Verse table for one Carakasaṃhitā chapter from the pinned SARIT TEI file (classical pilot).

Pure parsing, no model and no guessing:

* The source file must match the pinned SHA-256 in ``caraka_pilot_config.json``.
* Passages come from the existing, tested ``classical_ingest`` Caraka parser, then are
  filtered to one sthāna/adhyāya. Each row's text is re-extracted independently from the
  raw TEI and must be identical, otherwise the build stops.
* Verse numbers are copied from the source IDs (``Ca.1.1.66.1`` → ``66.1``); nothing is
  renumbered or merged beyond SARIT's own ab/cd half-line IDs.
* Notes, footnote anchors and brackets are kept in separate fields and flags.
* ``text_iast`` is the SARIT text (NFC). ``text_deva`` is a deterministic machine
  transliteration (indic_transliteration) and is kept only if it round-trips exactly.

Verse text shown to users must come from this table, never from a model.

CLI:
    python caraka_verse_table.py build --tei /path/sarit_carakasamhita.xml \
        --fetch-metadata /path/sarit_carakasamhita.metadata.json --out /projects/sandbox/caraka_pilot/out
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from typing import Any, Mapping, Sequence

import classical_ingest as ci
import text_normalize as tn

DEFAULT_CONFIG = Path(__file__).with_name("caraka_pilot_config.json")
REGISTRY = Path(__file__).with_name("classical_sources.json")
TEI_NS = "{http://www.tei-c.org/ns/1.0}"
XML_ID = "{http://www.w3.org/XML/1998/namespace}id"
TABLE_SCHEMA = "caraka_verse_table/1.0"
LINE_ID_RE = re.compile(r"^Ca((?:\.\d+)+?)(ab|cd|ef|a|b)?$")
SARIT_AVAGRAHA_RE = re.compile(r"([eo]) 'a")
BRACKET_RE = re.compile(r"[()\[\]]")
# Same documented exclusions as the parser: labels, notes, <rdg> (the <lem> stays), headings.
HIDDEN_TAGS = set(ci.CARAKA_EXCLUDED_TAGS) | {"label", "note", "rdg"}


class VerseTableError(RuntimeError):
    """The source or the parse does not match what the table promises."""


def load_config(path: Path = DEFAULT_CONFIG) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def registry_entry(source_id: str, path: Path = REGISTRY) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    registry = json.loads(path.read_text(encoding="utf-8"))
    source = next((s for s in registry["sources"] if s["source_id"] == source_id), None)
    if source is None:
        raise VerseTableError(f"{source_id} is not in {path.name}")
    return source, registry["license_allowlist"]


def verify_source(content: bytes, config: Mapping[str, Any]) -> str:
    digest = hashlib.sha256(content).hexdigest()
    if digest != config["source"]["sha256"]:
        raise VerseTableError(f"source SHA-256 {digest} != pinned {config['source']['sha256']}; refusing to build")
    return digest


# --- transliteration ---------------------------------------------------------------------


def iast_for_deva(text: str, config: Mapping[str, Any]) -> tuple[str, list[str]]:
    """Apply only documented, reversible pre-steps; return the text and any flags."""
    flags = []
    value = SARIT_AVAGRAHA_RE.sub(r"\1'", text)
    if "'" in SARIT_AVAGRAHA_RE.sub("", text):
        flags.append("apostrophe_not_sarit_avagraha_marker")
    for old, new in config["transliteration"]["danda_map"]:
        value = value.replace(f" {old}", f" {new}").replace(old, new)
    return value, flags


def undo_pre_steps(text: str, config: Mapping[str, Any]) -> str:
    value = text
    for old, new in config["transliteration"]["danda_map"]:
        # sanscript writes the daṇḍas back as "||" and "|" in IAST.
        value = value.replace(new, old).replace(tn.deva_to_iast(new), old)
    return re.sub(r"([eo])'(?=\S)", r"\1 'a", value)


def to_devanagari(text_iast: str, config: Mapping[str, Any]) -> dict[str, Any]:
    prepared, flags = iast_for_deva(text_iast, config)
    deva = tn.iast_to_deva(prepared)
    back = undo_pre_steps(tn.deva_to_iast(deva), config)
    ok = back == text_iast
    if not ok:
        flags.append("devanagari_roundtrip_failed")
    return {"text_deva": deva if ok else None, "roundtrip_ok": ok, "flags": flags, "roundtrip_text": None if ok else back}


# --- raw TEI facts -----------------------------------------------------------------------


def chapter_division(root: ET.Element, sthana: str, adhyaya: str) -> ET.Element:
    body = root.find(f"{TEI_NS}text/{TEI_NS}body")
    if body is None:
        raise VerseTableError("TEI has no text/body")
    for level1 in body.findall(f"{TEI_NS}div"):
        if level1.get("n") == sthana:
            for level2 in level1.findall(f"{TEI_NS}div"):
                if level2.get("n") == adhyaya:
                    return level2
    raise VerseTableError(f"no div n={sthana}/n={adhyaya} in the TEI body")


def raw_unit_text(element: ET.Element) -> tuple[str, bool, list[str]]:
    """Text without <label> and <note> (notes' tails kept); returns (text, had '&' anchor, notes)."""
    parts: list[str] = []
    notes: list[str] = []

    def walk(node: ET.Element, skip: bool) -> None:
        tag = node.tag.replace(TEI_NS, "")
        hidden = skip or tag in HIDDEN_TAGS
        if tag in {"note", "rdg"}:
            notes.append(ci.normalize_whitespace("".join(node.itertext())))
        if node.text and not hidden:
            parts.append(node.text)
        for child in node:
            walk(child, hidden)
            if child.tail and not skip:
                parts.append(child.tail)

    walk(element, False)
    text = ci.normalize_whitespace(ci.CA_BRACE_VARIANT_RE.sub("", "".join(parts)))
    had_anchor = "&" in text
    text = ci.normalize_whitespace(text.replace("&", ""))
    return text, had_anchor, notes


def owned_units(line_ids: Sequence[str], elements: Mapping[str, ET.Element], parents: Mapping[ET.Element, ET.Element]) -> list[str]:
    """Texts of this passage's lines plus any un-IDed, non-empty <l> that follow them in the same <lg>."""
    own = set(line_ids)
    texts: list[str] = []
    seen_groups: list[ET.Element] = []
    for line_id in line_ids:
        element = elements[line_id]
        group = parents.get(element)
        if element.tag != f"{TEI_NS}l" or group is None or group.tag != f"{TEI_NS}lg":
            texts.append(raw_unit_text(element)[0])
            continue
        if group in seen_groups:
            continue
        seen_groups.append(group)
        owner = None
        for line in group.findall(f"{TEI_NS}l"):
            identifier = (line.get(XML_ID) or "").strip()
            if identifier:
                owner = identifier in own
            elif owner is None:
                owner = True   # un-IDed lines before the first ID join the group's first verse
            if owner:
                text = raw_unit_text(line)[0]
                if text:
                    texts.append(text)
    return texts


def line_numbers(content: bytes) -> dict[str, int]:
    out = {}
    for number, line in enumerate(content.decode("utf-8").splitlines(), start=1):
        for match in re.finditer(r'xml:id="([^"]+)"', line):
            out.setdefault(match.group(1).strip(), number)
    return out


def source_counts(division: ET.Element) -> dict[str, Any]:
    ids = [e.get(XML_ID).strip() for e in division.iter() if e.get(XML_ID)]
    bases = []
    for value in ids:
        match = LINE_ID_RE.match(value)
        bases.append(match.group(1).split(".", 3)[-1] if match else None)
    numbers = sorted({b for b in bases if b}, key=lambda v: [int(x) for x in v.split(".")])
    integers = sorted({int(b.split(".")[0]) for b in numbers})
    lgs = list(division.iter(f"{TEI_NS}lg"))
    return {
        "lg": len(lgs),
        "lg_without_id": sum(1 for lg in lgs if not lg.get(XML_ID) and not any(line.get(XML_ID) for line in lg.iter(f"{TEI_NS}l"))),
        "l_with_id": sum(1 for e in division.iter(f"{TEI_NS}l") if e.get(XML_ID)),
        "l_empty": sum(1 for e in division.iter(f"{TEI_NS}l") if not e.get(XML_ID) and not "".join(e.itertext()).strip()),
        "p": len(list(division.iter(f"{TEI_NS}p"))),
        "note": len(list(division.iter(f"{TEI_NS}note"))),
        "xml_ids": len(ids),
        "unparsed_xml_ids": [v for v, b in zip(ids, bases, strict=True) if b is None],
        "distinct_verse_numbers": len(numbers),
        "highest_integer_verse": integers[-1] if integers else None,
        "missing_integers": [n for n in range(1, (integers[-1] if integers else 0) + 1) if n not in set(integers)],
        "sub_numbered": [n for n in numbers if "." in n],
    }


# --- table -------------------------------------------------------------------------------


def build_table(
    content: bytes,
    fetch_metadata: Mapping[str, Any],
    config: Mapping[str, Any] | None = None,
    registry_path: Path = REGISTRY,
    verify_pin: bool = True,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    config = config or load_config()
    digest = verify_source(content, config) if verify_pin else hashlib.sha256(content).hexdigest()
    src = config["source"]
    source, allowlist = registry_entry(src["source_id"], registry_path)
    passages, metadata = ci.parse_source(content, source, {"sha256": digest, "fetched_at": fetch_metadata["fetched_at"]}, allowlist)
    sthana, adhyaya = config["scope"]["sthana"], config["scope"]["adhyaya"]
    chapter = [p for p in ci.deduplicate_and_sort(passages) if p["sthana"]["number"] == sthana and p["adhyaya"]["number"] == adhyaya]
    if not chapter:
        raise VerseTableError(f"parser returned no passages for {sthana}.{adhyaya}")

    root = ci.parse_tei(content, src["source_id"])
    division = chapter_division(root, sthana, adhyaya)
    elements = {e.get(XML_ID).strip(): e for e in division.iter() if e.get(XML_ID)}
    parents = {child: parent for parent in division.iter() for child in parent}
    lines = line_numbers(content)
    licence = metadata["license"]
    lane = source["licence_lane"]
    prefix = f"Ca.{sthana}.{adhyaya}."

    rows, mismatches = [], []
    for passage in chapter:
        line_ids = list(passage.get("line_ids") or [])
        missing = [i for i in line_ids if i not in elements]
        if missing:
            raise VerseTableError(f"{passage['internal_reference']}: line ids {missing} not in the TEI chapter")
        units = [raw_unit_text(elements[i]) for i in line_ids]
        independent = ci.normalize_whitespace(" ".join(owned_units(line_ids, elements, parents)))
        text_iast = unicodedata.normalize("NFC", passage["text"])
        check = "compared"
        if passage.get("edition_footnotes") or passage.get("edition_footnote_unresolved"):
            check = "skipped: printed-edition footnote span handled by the parser"
        elif passage["reference_kind"] != "verse" or not line_ids:
            check = "skipped: unnumbered passage (no xml:id to compare against)"
        elif independent != text_iast:
            mismatches.append({"reference": passage["internal_reference"], "parser": text_iast, "raw": independent})
        tags = {elements[i].tag.replace(TEI_NS, "") for i in line_ids}
        unit_type = {"p": "prose", "l": "verse"}.get(tags.pop(), "other") if len(tags) == 1 else "mixed"
        canonical = passage.get("canonical_reference")
        verse_number = canonical[len(prefix):] if canonical and canonical.startswith(prefix) else None
        raw_with_brackets = [i for i, u in zip(line_ids, units, strict=True) if BRACKET_RE.search(u[0])]
        deva = to_devanagari(text_iast, config)
        flags = list(deva["flags"])
        if raw_with_brackets:
            flags.append("bracketed_in_source")
        if verse_number and "." in verse_number:
            flags.append("sub_numbered_in_source")
        if unit_type == "mixed":
            flags.append("mixed_prose_and_verse")
        if text_iast != passage["text"]:
            flags.append("nfc_changed_text")
        first_line = lines.get(line_ids[0]) if line_ids else None
        rows.append({
            "schema": TABLE_SCHEMA,
            "row_id": passage["passage_id"],
            "work": passage["work"],
            "sthana": {"number": sthana, "name": passage["sthana"]["name"]},
            "adhyaya": {"number": adhyaya, "name": passage["adhyaya"]["name"]},
            "verse_number": verse_number,
            "reference": passage["internal_reference"],
            "reference_kind": passage["reference_kind"],
            "display_reference": passage["display_reference"],
            "line_ids": line_ids,
            "unit_type": unit_type,
            "text_iast": text_iast,
            "text_deva": deva["text_deva"],
            "text_deva_note": config["transliteration"]["devanagari_label"],
            "devanagari_roundtrip_ok": deva["roundtrip_ok"],
            "variant_note": passage.get("variant_readings") or [],
            "edition_footnotes": passage.get("edition_footnotes") or [],
            "footnote_anchors_removed": [i for i, u in zip(line_ids, units, strict=True) if u[1]],
            "bracketed": bool(raw_with_brackets),
            "bracketed_lines": raw_with_brackets,
            "disputed": None,
            "flags": flags,
            "independent_text_check": check,
            "sequence": passage["sequence"],
            "source_id": src["source_id"],
            "source_url": src["line_url_template"].format(line=first_line) if first_line else None,
            "source_page_url": src["page_url"],
            "source_commit": src["commit"],
            "source_sha256": digest,
            "retrieved_at": fetch_metadata["fetched_at"],
            "edition": passage["source"]["edition"],
            "attribution": passage["source"]["attribution_statement"],
            "licence": {
                "license_id": licence["license_id"],
                "license_name": licence["license_name"],
                "availability_status": licence.get("availability_status"),
                "lane_status": lane["status"],
                "redistribution_allowed": bool(lane["redistribution_allowed"]),
            },
        })
    if mismatches:
        raise VerseTableError(f"{len(mismatches)} rows differ from an independent TEI extraction; first: {mismatches[:2]}")

    counts = source_counts(division)
    report = {
        "schema": TABLE_SCHEMA,
        "scope": {"work": chapter[0]["work"], "sthana": sthana, "adhyaya": adhyaya, "adhyaya_name": chapter[0]["adhyaya"]["name"]},
        "source": {**src, "sha256_verified": digest, "retrieved_at": fetch_metadata["fetched_at"],
                   "licence": licence, "licence_lane": lane, "edition": chapter[0]["source"]["edition"]},
        "source_counts": counts,
        "table_counts": {
            "rows": len(rows),
            "unit_type": dict(Counter(r["unit_type"] for r in rows)),
            "reference_kind": dict(Counter(r["reference_kind"] for r in rows)),
            "with_variant_note": sum(bool(r["variant_note"]) for r in rows),
            "with_footnote_anchor_removed": sum(bool(r["footnote_anchors_removed"]) for r in rows),
            "bracketed": [r["reference"] for r in rows if r["bracketed"]],
            "sub_numbered": [r["reference"] for r in rows if "sub_numbered_in_source" in r["flags"]],
            "devanagari_roundtrip_failed": [r["reference"] for r in rows if not r["devanagari_roundtrip_ok"]],
            "apostrophe_flags": [r["reference"] for r in rows if "apostrophe_not_sarit_avagraha_marker" in r["flags"]],
            "independent_text_check": dict(Counter(r["independent_text_check"] for r in rows)),
        },
        "rows_match_source_verse_numbers": len(rows) == counts["distinct_verse_numbers"],
        "public_output": bool(config.get("public_output")),
    }
    return rows, report


def write_table(rows: Sequence[Mapping[str, Any]], report: Mapping[str, Any], out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    ci.atomic_write_jsonl(out / "verse_table.jsonl", rows)
    ci.atomic_write_json(out / "verse_table_report.json", report)


def read_table(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    build = sub.add_parser("build")
    build.add_argument("--tei", type=Path, required=True)
    build.add_argument("--fetch-metadata", type=Path, required=True, help="<source_id>.metadata.json written by classical_ingest")
    build.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    metadata = json.loads(args.fetch_metadata.read_text(encoding="utf-8"))
    rows, report = build_table(args.tei.read_bytes(), metadata)
    write_table(rows, report, args.out)
    print(json.dumps({k: report[k] for k in ("scope", "source_counts", "table_counts", "rows_match_source_verse_numbers")}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
