#!/usr/bin/env python3
"""Lexicon store (M4): licence-checked loading, read-only lookup, reviewer CSV import.

Build (writes files; never called at query time):
    python lexicon.py build --out lexicon/build          # loads every source with decision "load"
    python lexicon.py export-review --lexicon lexicon/build --out review.csv
    python lexicon.py import-review --lexicon lexicon/build --csv reviewed.csv

Runtime: ``Lexicon.load(directory)`` reads lexicon.jsonl once; lookups are read-only.
Everything loaded from a source starts as status "proposed". Only ``import_review`` can
set "approved" or "rejected", and every change is appended to status_log.jsonl.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import logging
import re
import sys
import threading
from collections import defaultdict
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

import requests

import text_normalize as tn

LOGGER = logging.getLogger("lexicon")
LEXICON_SCHEMA_VERSION = "1.0"
DEFAULT_SOURCES = Path(__file__).with_name("lexicon_sources.json")
DEFAULT_QUERY_CONFIG = Path(__file__).with_name("query_config.json")
RELATIONS = ("exact", "broader", "narrower", "related", "approximate")
STATUSES = ("proposed", "approved", "rejected")
SCRIPTS = ("Deva", "IAST", "Latn", "ASCII-fold")
REVIEW_COLUMNS = ("term", "target_term", "relation", "decision", "reviewer", "date")
MATCH_RANK = {"exact": 0, "normalised": 1, "fuzzy": 2}


class LexiconError(RuntimeError):
    pass


class LexiconLicenceError(LexiconError):
    """A source whose licence is not on the allow-list, or whose decision is not 'load'."""


@dataclass(frozen=True)
class LexiconEntry:
    id: str
    term: str
    script: str
    language: str
    concept_id: str
    relation: str
    target_term: str
    source_id: str
    source_name: str
    source_url: str
    source_licence: str
    licence_url: str
    attribution: str
    tier: str
    retrieved_at: str
    status: str = "proposed"
    reviewer: str | None = None
    reviewed_at: str | None = None
    note: str | None = None
    category: str = "term"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def entry_id(source_id: str, term: str, target_term: str, relation: str) -> str:
    identity = "\x1f".join((source_id, tn.nfc(term).casefold(), tn.nfc(target_term).casefold(), relation))
    return "lex_" + hashlib.sha256(identity.encode("utf-8")).hexdigest()[:20]


def validate_entry(entry: LexiconEntry) -> None:
    if entry.relation not in RELATIONS:
        raise LexiconError(f"{entry.id}: relation {entry.relation!r} not in {RELATIONS}")
    if entry.status not in STATUSES:
        raise LexiconError(f"{entry.id}: status {entry.status!r} not in {STATUSES}")
    if entry.script not in SCRIPTS:
        raise LexiconError(f"{entry.id}: script {entry.script!r} not in {SCRIPTS}")
    for name in ("term", "target_term", "concept_id", "source_id", "source_url", "source_licence", "retrieved_at"):
        if not str(getattr(entry, name) or "").strip():
            raise LexiconError(f"{entry.id}: {name} is required")
    if entry.category == "disease_bridge" and entry.relation != "approximate" and entry.status != "approved":
        # Modern↔classical disease pairs stay approximate until a reviewer decides otherwise.
        raise LexiconError(f"{entry.id}: an unreviewed disease bridge must have relation 'approximate'")


# --- source loading ---------------------------------------------------------------------


def load_source_decisions(path: Path = DEFAULT_SOURCES) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload.get("sources"), list) or not isinstance(payload.get("allowed_licences"), list):
        raise LexiconError(f"{path.name} needs sources and allowed_licences")
    return payload


def check_source_licence(source: Mapping[str, Any], allowed: Sequence[str]) -> None:
    """Refuse anything that is not decision 'load' with an allow-listed licence."""
    licence = source.get("licence_id")
    if source.get("decision") != "load":
        raise LexiconLicenceError(f"{source.get('source_id')}: decision is {source.get('decision')!r}, not 'load'")
    if not licence or licence not in allowed or re.search(r"\bNC\b|\bND\b|-NC|-ND", licence, re.IGNORECASE):
        raise LexiconLicenceError(f"{source.get('source_id')}: licence {licence!r} is not allowed for the lexicon")
    for key in ("source_url", "licence_url", "licence_text", "retrieved_at", "attribution"):
        if not source.get(key):
            raise LexiconLicenceError(f"{source.get('source_id')}: {key} must be recorded before loading")


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", tn.ascii_fold(value)).strip("_")


def amidha_herb_entries(records: Sequence[Mapping[str, Any]], source: Mapping[str, Any]) -> list[LexiconEntry]:
    """Plant names only: name ↔ botanical, name ↔ English, Sanskrit synonym ↔ name.

    Indications and pharmacological properties are not loaded; they are claims, not terms.
    """
    base = {
        "source_id": source["source_id"],
        "source_name": source["name"],
        "source_url": source["source_url"],
        "source_licence": source["licence_id"],
        "licence_url": source["licence_url"],
        "attribution": source["attribution"],
        "tier": source["tier"],
        "retrieved_at": source["retrieved_at"],
    }
    entries: list[LexiconEntry] = []

    def add(term: str, target: str, language: str, concept: str, note: str) -> None:
        term, target = tn.nfc(term).strip(), tn.nfc(target).strip()
        if not term or not target or term.casefold() == target.casefold():
            return
        entries.append(
            LexiconEntry(
                id=entry_id(source["source_id"], term, target, "exact"),
                term=term,
                script=tn.term_script(term),
                language=language,
                concept_id=concept,
                relation="exact",
                target_term=target,
                note=note,
                category="plant_name",
                **base,
            )
        )

    for record in records:
        name = str(record.get("name") or "").strip()
        if not name:
            continue
        botanical = str(record.get("botanical_name") or "").strip()
        # The botanical name is the cross-source identity of a plant, so two sources that
        # list the same plant agree instead of looking like a contradiction.
        concept = f"plant:{_slug(botanical)}" if botanical else f"{source['source_id']}:{_slug(name)}"
        add(name, str(record.get("botanical_name") or ""), "und", concept, "plant name → botanical name")
        add(name, str(record.get("english_name") or ""), "und", concept, "plant name → English name")
        for synonym in record.get("sanskrit_synonyms") or []:
            add(str(synonym), name, "sa", concept, "Sanskrit synonym listed by the source")
    unique = {entry.id: entry for entry in entries}
    return sorted(unique.values(), key=lambda entry: entry.id)


def keyword_mapping_entries(text: str, source: Mapping[str, Any]) -> list[LexiconEntry]:
    """Owner-supplied keyword mapping: one 'approximate' search-keyword entry per (name, keyword).

    These are search keywords, never equivalences. Every entry starts 'proposed'; the row
    status (original / added) is kept in the note for the reviewer import.
    """
    import keyword_mapping as km

    parsed = km.parse(text)
    entries = []
    for pair in km.pairs(parsed["part1"], source.get("aliases") or {}):
        term, keyword = pair["name"], pair["keyword"]
        entries.append(LexiconEntry(
            id=entry_id(source["source_id"], term, keyword, "approximate"), term=term, script=tn.term_script(term),
            language="sa-Latn", concept_id=f"ayurveda:{_slug(pair['concept'])}", relation="approximate",
            target_term=keyword, source_id=source["source_id"], source_name=source["name"], source_url=source["source_url"],
            source_licence=source["licence_id"], licence_url=source["licence_url"], attribution=source["attribution"],
            tier=source.get("tier", "other"), retrieved_at=source["retrieved_at"], category=source.get("category", "term"),
            note=f"row_status:{pair['row_status']}; group:{pair['group']}; row:{pair['label_text']}; search_form:{pair['search_form']}",
        ))
    # Spelling variants of every Ayurveda name by the fixed rules in keyword_mapping.SPELLING_RULES.
    # Generated by code, not taken from the file; they stay 'proposed' until a reviewer decides.
    aliases = source.get("aliases") or {}
    seen = {entry.id for entry in entries}
    for row in parsed["part1"]:
        for name in row["names"]:
            for variant in km.spelling_variants(name):
                identity = entry_id(source["source_id"], variant, name, "exact")
                if identity in seen:
                    continue
                seen.add(identity)
                entries.append(LexiconEntry(
                    id=identity, term=variant, script=tn.term_script(variant), language="sa-Latn",
                    concept_id=f"ayurveda:{_slug(km.canonical(row['names'][0], aliases))}", relation="exact",
                    target_term=name, source_id=source["source_id"], source_name=source["name"], source_url=source["source_url"],
                    source_licence=source["licence_id"], licence_url=source["licence_url"], attribution=source["attribution"],
                    tier=source.get("tier", "other"), retrieved_at=source["retrieved_at"], category="spelling_variant",
                    note="generated by keyword_mapping.spelling_variants (t/th, hyphen/space); not in the owner file",
                ))
    return entries


LOADERS: dict[str, Callable[[Any, Mapping[str, Any]], list[LexiconEntry]]] = {
    "amidha_herb_database": amidha_herb_entries,
    "keyword_mapping_text": keyword_mapping_entries,
}


def fetch_source_data(source: Mapping[str, Any], timeout: float = 60.0) -> Any:
    if source.get("data_path"):
        # Owner-supplied file; a relative path is relative to the repository root.
        path = Path(os.path.expanduser(str(source["data_path"])))
        if not path.is_absolute():
            path = Path(__file__).resolve().parents[1] / path
        content = path.read_bytes()
        digest = hashlib.sha256(content).hexdigest()
        if source.get("data_sha256") and digest != source["data_sha256"]:
            raise LexiconError(f"{source['source_id']}: local data SHA-256 {digest} ≠ recorded {source['data_sha256']}")
        return content.decode("utf-8") if source.get("loader") == "keyword_mapping_text" else json.loads(content)
    response = requests.get(str(source["data_url"]), timeout=timeout)
    response.raise_for_status()
    digest = hashlib.sha256(response.content).hexdigest()
    if source.get("data_sha256") and digest != source["data_sha256"]:
        raise LexiconError(f"{source['source_id']}: downloaded data SHA-256 {digest} ≠ recorded {source['data_sha256']}")
    return json.loads(response.content)


def contradictions(entries: Sequence[LexiconEntry]) -> list[dict[str, Any]]:
    """Terms that point to more than one concept (across or within sources)."""
    by_key: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for entry in entries:
        if entry.status == "rejected":
            continue
        by_key[tn.loose_key(entry.term)][entry.concept_id].add(entry.source_id)
    queue = []
    for key, concepts in sorted(by_key.items()):
        if key and len(concepts) > 1:
            sources = sorted({source for ids in concepts.values() for source in ids})
            queue.append(
                {
                    "kind": "sources_differ" if len(sources) > 1 else "ambiguous_within_source",
                    "term_key": key,
                    "concepts": {concept: sorted(ids) for concept, ids in sorted(concepts.items())},
                    "sources": sources,
                }
            )
    return queue


def write_lexicon(directory: Path, entries: Sequence[LexiconEntry], sources: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    for entry in entries:
        validate_entry(entry)
    directory.mkdir(parents=True, exist_ok=True)
    lines = "".join(json.dumps(entry.to_dict(), ensure_ascii=False, sort_keys=True) + "\n" for entry in entries)
    (directory / "lexicon.jsonl").write_text(lines, encoding="utf-8")
    queue = contradictions(entries)
    (directory / "review_queue.jsonl").write_text(
        "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in queue), encoding="utf-8"
    )
    counts: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for entry in entries:
        counts[entry.source_id][entry.status] += 1
    manifest = {
        "schema_version": LEXICON_SCHEMA_VERSION,
        "built_at": utc_now(),
        "lexicon_sha256": hashlib.sha256(lines.encode("utf-8")).hexdigest(),
        "entry_count": len(entries),
        "concept_count": len({entry.concept_id for entry in entries}),
        "counts_by_source_status": {source: dict(status) for source, status in sorted(counts.items())},
        "review_queue_items": len(queue),
        "sources": [
            {key: source.get(key) for key in ("source_id", "name", "licence_id", "licence_url", "source_url", "data_sha256", "retrieved_at", "attribution")}
            for source in sources
        ],
    }
    (directory / "lexicon_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def build_lexicon(
    out: Path,
    decisions: Mapping[str, Any] | None = None,
    fetch: Callable[[Mapping[str, Any]], Any] = fetch_source_data,
    include_local: bool = False,
) -> dict[str, Any]:
    """Sources with ``scope: local_only`` (not redistributable) load only with include_local=True.

    The public Space calls this with the default, so local-only content never reaches it.
    """
    decisions = load_source_decisions() if decisions is None else decisions
    allowed = decisions["allowed_licences"]
    entries: list[LexiconEntry] = []
    loaded: list[Mapping[str, Any]] = []
    for source in decisions["sources"]:
        if source.get("decision") != "load":
            LOGGER.info("Not loading %s: decision %s", source.get("source_id"), source.get("decision"))
            continue
        if source.get("scope") == "local_only" and not include_local:
            LOGGER.info("Not loading %s: local_only source (pass include_local for a local build)", source.get("source_id"))
            continue
        check_source_licence(source, allowed)
        loader = LOADERS.get(str(source.get("loader")))
        if loader is None:
            raise LexiconError(f"{source['source_id']}: unknown loader {source.get('loader')!r}")
        entries.extend(loader(fetch(source), source))
        loaded.append(source)
    return write_lexicon(out, entries, loaded)


# --- reviewer CSV ----------------------------------------------------------------------


def read_entries(directory: Path) -> list[LexiconEntry]:
    path = directory / "lexicon.jsonl"
    with path.open("r", encoding="utf-8") as handle:
        return [LexiconEntry(**json.loads(line)) for line in handle if line.strip()]


def export_review_csv(entries: Sequence[LexiconEntry], only_status: str = "proposed") -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow((*REVIEW_COLUMNS, "source_id", "entry_id", "current_status", "note"))
    for entry in entries:
        if entry.status == only_status:
            writer.writerow((entry.term, entry.target_term, entry.relation, "", "", "", entry.source_id, entry.id, entry.status, entry.note or ""))
    return buffer.getvalue()


def import_review(directory: Path, csv_text: str, imported_by: str = "lexicon.py import-review") -> dict[str, Any]:
    """The only path to 'approved' or 'rejected'. Appends every change to status_log.jsonl."""
    entries = read_entries(directory)
    by_pair: dict[tuple[str, str], list[int]] = defaultdict(list)
    for position, entry in enumerate(entries):
        by_pair[(tn.nfc(entry.term).casefold(), tn.nfc(entry.target_term).casefold())].append(position)
    reader = csv.DictReader(io.StringIO(csv_text))
    missing = [column for column in REVIEW_COLUMNS if column not in (reader.fieldnames or [])]
    if missing:
        raise LexiconError(f"Review CSV is missing columns: {', '.join(missing)}")
    if "sample_id" in (reader.fieldnames or []):
        # A second-review sample still holds control (decoy) rows; only its scored, decoy-free
        # output (anvesha_modules/second_review_sample.py score) may be imported.
        raise LexiconError("Review CSV has a sample_id column: run second_review_sample.py score first")
    csv_digest = hashlib.sha256(csv_text.encode("utf-8")).hexdigest()
    log: list[dict[str, Any]] = []
    unmatched: list[dict[str, str]] = []
    for row_number, row in enumerate(reader, start=2):
        decision = (row.get("decision") or "").strip().casefold()
        reviewer = (row.get("reviewer") or "").strip()
        date = (row.get("date") or "").strip()
        if decision not in {"y", "n", "partial"} or not reviewer or not date:
            raise LexiconError(f"Row {row_number}: decision must be y/n/partial with reviewer and date")
        relation = (row.get("relation") or "").strip()
        if relation and relation not in RELATIONS:
            raise LexiconError(f"Row {row_number}: relation {relation!r} not in {RELATIONS}")
        key = (tn.nfc(row.get("term") or "").strip().casefold(), tn.nfc(row.get("target_term") or "").strip().casefold())
        positions = [p for p in by_pair.get(key, []) if not row.get("entry_id") or entries[p].id == row["entry_id"]]
        if not positions:
            unmatched.append({"row": str(row_number), "term": row.get("term", ""), "target_term": row.get("target_term", "")})
            continue
        new_status = {"y": "approved", "n": "rejected", "partial": "proposed"}[decision]
        review_note = (row.get("note") or "").strip()
        for position in positions:
            old = entries[position]
            note = f"{old.note or ''} | reviewer: partial" if decision == "partial" else old.note
            if review_note:
                note = f"{note or ''} | review: {review_note}"
            updated = replace(
                old,
                status=new_status,
                relation=relation or old.relation,
                reviewer=reviewer,
                reviewed_at=date,
                note=note,
            )
            validate_entry(updated)
            entries[position] = updated
            log.append(
                {
                    "entry_id": old.id, "term": old.term, "target_term": old.target_term,
                    "old_status": old.status, "new_status": new_status,
                    "old_relation": old.relation, "new_relation": updated.relation,
                    "decision": decision, "reviewer": reviewer, "reviewed_at": date, "note": review_note or None,
                    "imported_at": utc_now(), "imported_by": imported_by, "csv_sha256": csv_digest,
                }
            )
    manifest = json.loads((directory / "lexicon_manifest.json").read_text(encoding="utf-8"))
    new_manifest = write_lexicon(directory, entries, manifest.get("sources", []))
    with (directory / "status_log.jsonl").open("a", encoding="utf-8") as handle:
        for item in log:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")
    return {"changed": len(log), "unmatched": unmatched, "manifest": new_manifest}


# --- runtime store ---------------------------------------------------------------------


@dataclass(frozen=True)
class Suggestion:
    term: str
    target_term: str
    concept_id: str
    relation: str
    status: str
    source_id: str
    source_name: str
    source_url: str
    source_licence: str
    attribution: str
    match_type: str
    edit_distance: int
    sources_agreeing: int
    match_score: int
    entry_id: str
    category: str
    display: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def bridge_display(entry: LexiconEntry) -> dict[str, Any]:
    """How the UI must present a mapping. Only 'approved' may use the concept-bridge style."""
    approximate = entry.relation == "approximate" or entry.category == "disease_bridge"
    if entry.status == "approved":
        style = "concept_bridge"
        text_key = "lexicon.possibly_related" if approximate else "lexicon.concept_bridge"
    else:
        style = "suggestion"
        text_key = "lexicon.suggestion"
    return {
        "style": style,
        "text_key": text_key,
        "params": {"source": entry.source_name, "term": entry.term, "target": entry.target_term},
        "is_equivalence": entry.status == "approved" and entry.relation == "exact" and not approximate,
        "match_score_meaning": "rank aid only; not a probability of correctness",
    }


class Lexicon:
    """Read-only, loaded once. Rejected entries are dropped at load and never returned."""

    _lock = threading.Lock()

    def __init__(self, entries: Sequence[LexiconEntry], config: Mapping[str, Any]) -> None:
        self.config = dict(config)
        self.entries = tuple(entry for entry in entries if entry.status != "rejected")
        self.by_exact: dict[str, list[LexiconEntry]] = defaultdict(list)
        self.by_loose: dict[str, list[LexiconEntry]] = defaultdict(list)
        for entry in self.entries:
            for side in (entry.term, entry.target_term):
                self.by_exact[tn.nfc(side).casefold()].append(entry)
                key = tn.loose_key(side)
                if key:
                    self.by_loose[key].append(entry)
        self.loose_keys = tuple(sorted(self.by_loose))
        self._cached = lru_cache(maxsize=int(self.config.get("cache_size", 2048)))(self._suggest)

    @classmethod
    def load(cls, directory: Path, config: Mapping[str, Any] | None = None) -> Lexicon:
        with cls._lock:
            lexicon_config = (config or json.loads(DEFAULT_QUERY_CONFIG.read_text(encoding="utf-8")))["lexicon"]
            entries = read_entries(directory)
            for entry in entries:
                validate_entry(entry)
            return cls(entries, lexicon_config)

    @classmethod
    def empty(cls, config: Mapping[str, Any]) -> Lexicon:
        return cls([], config)

    def _tier(self, entry: LexiconEntry) -> int:
        return int(self.config.get("source_tiers", {}).get(entry.tier, 9))

    def _fuzzy_limit(self, key: str) -> int:
        if len(key) < int(self.config.get("min_length_for_fuzzy", 5)):
            return 0
        if len(key) >= int(self.config.get("long_term_length", 9)):
            return int(self.config.get("max_edit_distance_long", 2))
        return int(self.config.get("max_edit_distance", 1))

    def suggest(self, term: str) -> tuple[Suggestion, ...]:
        return self._cached(tn.nfc(term).strip())

    def _suggest(self, term: str) -> tuple[Suggestion, ...]:
        if not term:
            return ()
        exact_key = term.casefold()
        loose = tn.loose_key(term)
        candidates: dict[str, tuple[LexiconEntry, str, int]] = {}
        for entry in self.by_exact.get(exact_key, []):
            candidates[entry.id] = (entry, "exact", 0)
        for entry in self.by_loose.get(loose, []):
            candidates.setdefault(entry.id, (entry, "normalised", 0))
        limit = self._fuzzy_limit(loose)
        if limit:
            for key in self.loose_keys:
                if key == loose or abs(len(key) - len(loose)) > limit or key[:1] != loose[:1]:
                    continue
                distance = tn.edit_distance(loose, key, limit)
                if distance <= limit:
                    for entry in self.by_loose[key]:
                        candidates.setdefault(entry.id, (entry, "fuzzy", distance))
        agreeing: dict[str, set[str]] = defaultdict(set)
        for entry, _match, _distance in candidates.values():
            agreeing[entry.concept_id].add(entry.source_id)
        ranked = []
        for entry, match_type, distance in candidates.values():
            sources = len(agreeing[entry.concept_id])
            tier = self._tier(entry)
            # Deterministic order: match type > source tier > agreeing sources > edit distance > id.
            sort_key = (MATCH_RANK[match_type], tier, -sources, distance, 0 if entry.status == "approved" else 1, entry.id)
            score = 100 - 30 * MATCH_RANK[match_type] - 10 * (tier - 1) + 5 * min(sources, 4) - 10 * distance
            ranked.append((sort_key, entry, match_type, distance, sources, score))
        ranked.sort(key=lambda item: item[0])
        top_n = int(self.config.get("top_n", 5))
        out = []
        for _key, entry, match_type, distance, sources, score in ranked[:top_n]:
            out.append(
                Suggestion(
                    term=entry.term, target_term=entry.target_term, concept_id=entry.concept_id,
                    relation=entry.relation, status=entry.status, source_id=entry.source_id,
                    source_name=entry.source_name, source_url=entry.source_url, source_licence=entry.source_licence,
                    attribution=entry.attribution, match_type=match_type, edit_distance=distance,
                    sources_agreeing=sources, match_score=int(score), entry_id=entry.id, category=entry.category,
                    display=bridge_display(entry),
                )
            )
        return tuple(out)


def sources_differ(suggestions: Iterable[Suggestion]) -> dict[str, Any] | None:
    """Different target concepts among the best-matching suggestions: report, never pick one."""
    items = list(suggestions)
    if not items:
        return None
    best = min(MATCH_RANK[item.match_type] for item in items)
    concepts = sorted({item.concept_id for item in items if MATCH_RANK[item.match_type] == best})
    if len(concepts) < 2:
        return None
    sources = sorted({item.source_id for item in items if item.concept_id in concepts})
    return {
        "flag": "sources differ" if len(sources) > 1 else "ambiguous within source",
        "concepts": concepts,
        "sources": sources,
        "text_key": "lexicon.sources_differ",
        "params": {"count": len(concepts)},
    }


# --- CLI ------------------------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    build = sub.add_parser("build")
    build.add_argument("--out", type=Path, default=Path(__file__).with_name("lexicon") / "build")
    build.add_argument("--sources", type=Path, default=DEFAULT_SOURCES)
    build.add_argument("--include-local", action="store_true", help="Also load scope=local_only sources (never for a public deploy)")
    export = sub.add_parser("export-review")
    export.add_argument("--lexicon", type=Path, required=True)
    export.add_argument("--out", type=Path, required=True)
    review = sub.add_parser("import-review")
    review.add_argument("--lexicon", type=Path, required=True)
    review.add_argument("--csv", type=Path, required=True)
    review.add_argument("--imported-by", default="lexicon.py import-review")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        if args.command == "build":
            manifest = build_lexicon(args.out, load_source_decisions(args.sources), include_local=args.include_local)
            print(json.dumps({k: manifest[k] for k in ("entry_count", "concept_count", "counts_by_source_status", "review_queue_items")}, ensure_ascii=False))
        elif args.command == "export-review":
            args.out.write_text(export_review_csv(read_entries(args.lexicon)), encoding="utf-8")
        else:
            result = import_review(args.lexicon, args.csv.read_text(encoding="utf-8"), imported_by=args.imported_by)
            print(json.dumps({"changed": result["changed"], "unmatched": result["unmatched"]}, ensure_ascii=False))
    except (LexiconError, OSError, requests.RequestException) as error:
        LOGGER.error("%s", error)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
