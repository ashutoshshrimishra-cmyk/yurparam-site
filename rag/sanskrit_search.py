#!/usr/bin/env python3
"""Sanskrit-aware search over a classical verse table (pilot: Carakasaṃhitā Sū 1).

Sanskrit words are joined by sandhi and spaces do not mark word boundaries, so matching
runs on a space-free *match key*, built identically for verses and queries:

    NFC → Devanagari transliterated to IAST → casefold → IAST folded to common romanisation
    → spaces/punctuation removed → spelling rules (w→v, sh→s, ee→i …) → nasal before a
    consonant → n → doubled letters collapsed.

These are spelling and script conventions (how people type Sanskrit in Devanagari, IAST
and Hinglish), not grammar: no sandhi splitting or joining rule is applied.

Layers (merged deterministically): ``exact`` (query key is a substring of the verse key),
``n-gram`` (IDF-weighted character n-gram coverage, sizes from config). A ``lemma`` layer
is off; see the config for why. Scores carry ``score_scope`` and are never compared with
the modern collection.

Every card carries its reference and source link; a row without them is never shown.
Verse text comes only from the verse table.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import query_rules as qr
import text_normalize as tn

DEFAULT_CONFIG = Path(__file__).with_name("sanskrit_search_config.json")
VOWELS = "aeiou"


def load_config(path: Path = DEFAULT_CONFIG) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def match_key(text: str, config: Mapping[str, Any]) -> str:
    rules = config["match_key"]
    value = tn.nfc(text or "")
    if rules.get("drop_sarit_apostrophe", True):
        value = value.replace("'", "").replace("ऽ", "")
    value = tn.ascii_fold(value) if rules.get("fold_iast_to_common_romanisation", True) else value.casefold()
    if rules.get("strip_spaces_and_punctuation", True):
        value = re.sub(r"[^a-z]", "", value)
    for old, new in rules.get("spelling_rules", []):
        value = value.replace(old, new)
    if rules.get("nasal_before_consonant_to_n", True):
        value = re.sub(rf"[mn](?=[^{VOWELS}]|$)", "n", value)
    if rules.get("collapse_double_letters", True):
        value = re.sub(r"(.)\1+", r"\1", value)
    return value


SARIT_MARKER_RE = re.compile(r"([eo])\s*'a")


def verse_keys(text: str, config: Mapping[str, Any]) -> list[str]:
    """Two keys per verse: SARIT's restored vowel (" 'a") kept, and elided as in print (e/o + avagraha)."""
    keys = [match_key(text, config), match_key(SARIT_MARKER_RE.sub(r"\1", text), config)]
    return list(dict.fromkeys(keys))


def grams(key: str, size: int) -> set[str]:
    return {key[i : i + size] for i in range(len(key) - size + 1)} if len(key) >= size else set()


class CardError(ValueError):
    """A row cannot be shown (no reference or no source link)."""


def make_card(row: Mapping[str, Any], match: Mapping[str, Any], expansion: Mapping[str, Any] | None = None,
              review: Mapping[str, Any] | None = None) -> dict[str, Any]:
    reference = row.get("reference")
    if not reference or not row.get("source_url") or not row.get("display_reference"):
        raise CardError(f"row {row.get('row_id')!r} lacks a reference or source link")
    show_deva = bool(row.get("text_deva")) and row.get("devanagari_roundtrip_ok") and "apostrophe_not_sarit_avagraha_marker" not in row.get("flags", [])
    flags = ["verification_status:unverified"] if not review or review.get("decision") != "ok" else []
    flags += [f for f in row.get("flags", []) if f != "devanagari_roundtrip_failed"]
    if row.get("variant_note"):
        flags.append("has_edition_note")
    if row.get("footnote_anchors_removed"):
        flags.append("printed_footnote_anchor_removed")
    return {
        "row_id": row["row_id"],
        "collection": "classical",
        "reference": {
            "work": row["work"], "sthana": row["sthana"], "adhyaya": row["adhyaya"], "verse_number": row["verse_number"],
            "internal_reference": reference, "reference_kind": row["reference_kind"], "display": row["display_reference"],
        },
        "text": {
            "iast": row["text_iast"],
            "devanagari": row["text_deva"] if show_deva else None,
            "devanagari_note": row.get("text_deva_note") if show_deva else "Devanagari not shown: the SARIT text has sandhi marks that a transliteration would render differently from the printed page.",
            "source_of_text": "verse table (SARIT TEI), not a model",
        },
        "unit_type": row["unit_type"],
        "source_url": row["source_url"],
        "source_page_url": row.get("source_page_url"),
        "licence": row["licence"],
        "attribution": row.get("attribution"),
        "match": dict(match),
        "expansion": dict(expansion) if expansion else None,
        "review": dict(review) if review else None,
        "flags": flags,
    }


@dataclass
class Hit:
    row: Mapping[str, Any]
    match_type: str
    score: float
    matched_grams: int


class VerseIndex:
    def __init__(self, rows: Sequence[Mapping[str, Any]], config: Mapping[str, Any] | None = None,
                 reviews: Mapping[str, Mapping[str, Any]] | None = None) -> None:
        self.config = dict(config or load_config())
        self.reviews = dict(reviews or {})
        self.hidden = sorted(row_id for row_id, r in self.reviews.items() if r.get("decision") == "error")
        self.rows = [row for row in rows if row["row_id"] not in set(self.hidden)]
        self.sizes = [int(n) for n in self.config["ngram"]["sizes"]]
        self.keys = [verse_keys(row["text_iast"], self.config) for row in self.rows]
        self.grams = [{n: set().union(*(grams(key, n) for key in keys)) for n in self.sizes} for keys in self.keys]
        self.df = {n: Counter(g for item in self.grams for g in item[n]) for n in self.sizes}

    def idf(self, size: int, gram: str) -> float:
        return math.log((len(self.rows) + 1) / (self.df[size].get(gram, 0) + 0.5))

    def search_text(self, text: str, top_k: int | None = None) -> list[Hit]:
        top_k = top_k or int(self.config["results"]["top_k"])
        key = match_key(text, self.config)
        hits: list[Hit] = []
        if not key:
            return hits
        exact_ok = len(key) >= int(self.config["exact"]["min_key_chars"])
        query_grams = {n: grams(key, n) for n in self.sizes}
        for position, row in enumerate(self.rows):
            if exact_ok and any(key in verse_key for verse_key in self.keys[position]):
                hits.append(Hit(row, "exact", 1.0, sum(len(g) for g in query_grams.values())))
                continue
            coverages, matched = [], 0
            for n in self.sizes:
                wanted = query_grams[n]
                if not wanted:
                    continue
                found = wanted & self.grams[position][n]
                matched += len(found)
                total = sum(self.idf(n, g) for g in wanted)
                coverages.append(sum(self.idf(n, g) for g in found) / total if total else 0.0)
            if not coverages:
                continue
            score = sum(coverages) / len(coverages)
            if score >= float(self.config["ngram"]["min_weighted_coverage"]) and matched >= int(self.config["ngram"]["min_matched_grams"]):
                hits.append(Hit(row, "n-gram", round(score, 4), matched))
        hits.sort(key=lambda h: (h.match_type != "exact", -h.score, h.row["sequence"]))
        return hits[:top_k]

    def _cards(self, hits: Iterable[Hit], variant: str, expansion: Mapping[str, Any] | None, dropped: list[dict[str, Any]]) -> list[dict[str, Any]]:
        cards = []
        for hit in hits:
            match = {"type": hit.match_type, "score": hit.score, "score_scope": self.config["score_scope"],
                     "matched_grams": hit.matched_grams, "query_variant": variant}
            try:
                cards.append(make_card(hit.row, match, expansion, self.reviews.get(hit.row["row_id"])))
            except CardError as error:
                dropped.append({"row_id": hit.row.get("row_id"), "reason": str(error)})
        return cards

    def search(self, query: str, lexicon: Any = None, query_config: Mapping[str, Any] | None = None,
               audience: str = "local", public_output: bool = False) -> dict[str, Any]:
        query_config = query_config or qr.load_query_config()
        text = qr.validate_query(query, query_config)
        language = qr.detect_language(text, query_config)
        emergency = qr.emergency_check(text, query_config)
        layers = {"exact": True, "ngram": True, "lemma": {"enabled": bool(self.config["lemma"]["enabled"]), "reason": self.config["lemma"]["reason"]}}
        base = {"query": text, "language": language, "score_scope": self.config["score_scope"], "layers": layers,
                "hidden_by_review": len(self.hidden)}
        if emergency["is_emergency"]:
            return {**base, "route": "emergency", "groups": {"original": [], "expanded": []}, "expansions_used": [], "dropped": []}
        expansions = []
        if lexicon is not None:
            rules = self.config["expansions"]
            for item in qr.expansions_for(text, lexicon, query_config)["expansions"]:
                if item.get("status") in rules["use_statuses"] and item.get("match_type") not in rules["skip_match_types"]:
                    expansions.append({
                        "query_term": item["query_term"], "term": item["expansion"], "status": item["status"],
                        "relation": item.get("relation"), "source": item.get("source_name"), "source_url": item.get("source_url"),
                        "label": "approved" if item["status"] == "approved" else rules["label_unless_approved"],
                    })
        dropped: list[dict[str, Any]] = []
        original = self._cards(self.search_text(text), "original", None, dropped)
        expanded_by_row: dict[str, dict[str, Any]] = {}
        for expansion in expansions:
            for card in self._cards(self.search_text(expansion["term"]), "expanded", expansion, dropped):
                best = expanded_by_row.get(card["row_id"])
                if best is None or (card["match"]["type"], -card["match"]["score"]) < (best["match"]["type"], -best["match"]["score"]):
                    expanded_by_row[card["row_id"]] = card
        expanded = sorted(expanded_by_row.values(), key=lambda c: (c["match"]["type"] != "exact", -c["match"]["score"]))
        groups = {"original": original, "expanded": expanded}
        if audience == "public":
            allowed = []
            for name, cards in groups.items():
                keep = []
                for card in cards:
                    lic = card["licence"]
                    if public_output and lic["lane_status"] == "cleared" and lic["redistribution_allowed"]:
                        keep.append(card)
                    else:
                        dropped.append({"row_id": card["row_id"], "reason": "not cleared for public output"})
                allowed.append((name, keep))
            groups = dict(allowed)
        return {**base, "route": "classical", "groups": groups, "expansions_used": expansions, "dropped": dropped}


def main(argv: Sequence[str] | None = None) -> int:
    import caraka_verse_table as vt
    import verse_review as vr

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--table", type=Path, required=True)
    parser.add_argument("--review-log", type=Path)
    parser.add_argument("--lexicon-dir", type=Path)
    parser.add_argument("query")
    args = parser.parse_args(argv)
    reviews = vr.latest_reviews(args.review_log) if args.review_log else {}
    index = VerseIndex(vt.read_table(args.table), reviews=reviews)
    lexicon = None
    if args.lexicon_dir:
        import lexicon as lx

        lexicon = lx.Lexicon.load(args.lexicon_dir, qr.load_query_config()["lexicon"])
    result = index.search(args.query, lexicon)
    for group, cards in result["groups"].items():
        for card in cards:
            print(group, card["match"]["type"], card["match"]["score"], card["reference"]["display"]["label"], card["text"]["iast"][:70])
    return 0


if __name__ == "__main__":
    sys.exit(main())
