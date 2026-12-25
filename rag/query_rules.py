"""Query rule engine (M4): pure, deterministic functions; no model calls.

validate → NFC → language → emergency check → normalise → lexicon lookup → expansions →
intent route → retrieval plan, plus an ``explain`` object for the UI.
"""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path
from typing import Any, Mapping, Sequence

import text_normalize as tn
from lexicon import Lexicon, Suggestion, sources_differ

DEFAULT_CONFIG = Path(__file__).with_name("query_config.json")
TRANSLITERATION_SOURCE = {
    "source_id": "transliteration",
    "source_name": "indic_transliteration (Devanagari → IAST, automatic)",
    "source_url": "https://github.com/indic-transliteration/indic_transliteration_py",
    "source_licence": "MIT (software)",
}


class QueryRejected(ValueError):
    """Clean, user-safe rejection. ``code`` is stable for the API; no stack trace is exposed."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message

    def to_dict(self) -> dict[str, str]:
        return {"error": self.code, "message": self.message}


def load_query_config(path: Path = DEFAULT_CONFIG) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def validate_query(raw: Any, config: Mapping[str, Any]) -> str:
    if not isinstance(raw, str):
        raise QueryRejected("invalid_type", "The query must be text.")
    limits = config["input"]
    if len(raw) > int(limits["max_chars"]) * 4:
        raise QueryRejected("too_long", f"The query must be at most {limits['max_chars']} characters.")
    text = tn.nfc(raw)
    bad = [ch for ch in text if unicodedata.category(ch) in {"Cc", "Cs", "Co", "Cn"} and ch not in "\t\n\r"]
    if bad:
        raise QueryRejected("invalid_characters", "The query contains control or unassigned characters.")
    text = " ".join(text.split())
    if not text:
        raise QueryRejected("empty", "The query is empty.")
    if len(text) > int(limits["max_chars"]):
        raise QueryRejected("too_long", f"The query must be at most {limits['max_chars']} characters.")
    if len(text.split()) > int(limits["max_words"]):
        raise QueryRejected("too_many_words", f"The query must have at most {limits['max_words']} words.")
    if not tn.words(text):
        raise QueryRejected("no_words", "The query has no letters or numbers.")
    return text


def detect_language(text: str, config: Mapping[str, Any]) -> dict[str, Any]:
    """One of en, hi, sa-Deva, sa-IAST, hinglish, mixed. Never raises."""
    rules = config["language"]
    scripts = tn.detect_scripts(text)
    tokens = [token.casefold() for token in tn.words(text)]
    latin_tokens = [token for token in tokens if not tn.DEVANAGARI_RE.search(token)]
    hindi_hits = sorted(set(tokens) & set(rules["hindi_function_words"]))
    hinglish_hits = sorted(set(latin_tokens) & set(rules["hinglish_markers"]))
    sanskrit_signs = sorted({sign for sign in rules["sanskrit_deva_markers"] if sign in text})
    signals = {"scripts": sorted(scripts), "hindi_words": hindi_hits, "hinglish_words": hinglish_hits, "sanskrit_signs": sanskrit_signs}
    ambiguous = False
    if "Deva" in scripts and ("Latn" in scripts or "IAST" in scripts):
        language = "mixed"
    elif "Deva" in scripts:
        if hindi_hits:
            language = "hi"
        else:
            language = "sa-Deva"
            ambiguous = not sanskrit_signs  # e.g. "वात दोष" is valid Hindi and Sanskrit
    elif "IAST" in scripts:
        language = "mixed" if hinglish_hits else "sa-IAST"
    elif latin_tokens:
        language = "unsupported" if hinglish_hits else "en"
    else:
        language = "en"
        ambiguous = True
    return {"language": language, "ambiguous": ambiguous, "signals": signals}


def emergency_check(text: str, config: Mapping[str, Any]) -> dict[str, Any]:
    rules = config["emergency"]
    folded = f" {' '.join(tn.words(text.casefold()))} "
    matched = [phrase for phrase in rules["phrases"] if f" {' '.join(tn.words(phrase.casefold()))} " in folded]
    return {
        "matched": matched,
        "is_emergency": bool(matched),
        "message_key": rules["message_key"],
        "message_approved": bool(rules.get("message_approved")),
    }


def _ngrams(tokens: Sequence[str], max_words: int) -> list[tuple[int, int, str]]:
    spans = []
    for size in range(min(max_words, len(tokens)), 0, -1):
        for start in range(0, len(tokens) - size + 1):
            spans.append((start, start + size, " ".join(tokens[start : start + size])))
    return spans


def expansions_for(text: str, lexicon: Lexicon, config: Mapping[str, Any]) -> dict[str, Any]:
    """Lexicon lookup over word n-grams, longest match first; sub-words of a match are skipped."""
    rules = config["lexicon"]
    tokens = tn.words(text)
    covered: set[int] = set()
    matches: list[dict[str, Any]] = []
    differ: list[dict[str, Any]] = []
    for start, end, phrase in _ngrams(tokens, int(rules["max_ngram_words"])):
        if covered & set(range(start, end)):
            continue
        suggestions = [
            item for item in lexicon.suggest(phrase)
            if item.status == "approved" or (item.status == "proposed" and rules.get("use_proposed_for_recall", True))
        ]
        if not suggestions:
            continue
        covered |= set(range(start, end))
        flag = sources_differ(suggestions)
        if flag:
            differ.append({"query_term": phrase, **flag})
        matches.append({"query_term": phrase, "suggestions": [s.to_dict() for s in suggestions]})

    expansions: list[dict[str, Any]] = []
    seen = {tn.loose_key(text)}
    for match in matches:
        for suggestion in match["suggestions"]:
            phrase_key = tn.loose_key(match["query_term"])
            other = suggestion["target_term"] if tn.loose_key(suggestion["term"]) == phrase_key else suggestion["term"]
            if suggestion["match_type"] == "fuzzy" and tn.loose_key(suggestion["target_term"]) == phrase_key:
                other = suggestion["term"]
            key = tn.loose_key(other)
            if not key or key in seen:
                continue
            if suggestion.get("relation") == "approximate" and tn.loose_key(suggestion["term"]) != phrase_key:
                continue  # an English keyword must not pull in an Ayurveda procedure name
            if suggestion.get("relation") == "approximate":
                other = re.split(r"\s*\(", other, maxsplit=1)[0].strip()
                key = tn.loose_key(other)
                if not key or key in seen:
                    continue
            seen.add(key)
            expansions.append(
                {
                    "query_term": match["query_term"],
                    "expansion": other,
                    "relation": suggestion["relation"],
                    "status": suggestion["status"],
                    "source_id": suggestion["source_id"],
                    "source_name": suggestion["source_name"],
                    "source_url": suggestion["source_url"],
                    "match_type": suggestion["match_type"],
                    "match_score": suggestion["match_score"],
                    "display": suggestion["display"],
                    "entry_id": suggestion["entry_id"],
                }
            )
    # Devanagari words also search the IAST classical texts through their transliteration.
    if tn.DEVANAGARI_RE.search(text):
        iast = tn.deva_to_iast(text)
        if tn.loose_key(iast) and iast != text:
            expansions.insert(
                0,
                {
                    "query_term": text,
                    "expansion": iast,
                    "relation": "exact",
                    "status": "automatic",
                    "match_type": "transliteration",
                    "match_score": None,
                    "display": {"style": "transliteration", "text_key": "query.expanded", "is_equivalence": False},
                    "entry_id": None,
                    **TRANSLITERATION_SOURCE,
                },
            )
    return {"matches": matches, "expansions": expansions[: int(rules["max_expansions"])], "sources_differ": differ}


def route_intent(text: str, language: str, config: Mapping[str, Any]) -> dict[str, Any]:
    rules = config["intent"]
    folded = f" {' '.join(tn.words(text.casefold()))} "

    def hits(name: str) -> list[str]:
        return [marker for marker in rules[name] if f" {' '.join(tn.words(marker.casefold()))} " in folded]

    self_ref, comparative, modern, classical = (hits(name) for name in (
        "self_reference_markers", "comparative_markers", "modern_markers", "classical_markers"
    ))
    if self_ref:
        route, reason = "self_reference", self_ref
    elif comparative or (modern and classical):
        route, reason = "comparative", comparative or modern + classical
    elif modern:
        # One IAST letter must not drop the modern collection when the question asks for studies.
        route = "comparative" if (classical or language in {"sa-IAST", "sa-Latn", "sa-Deva"}) else "modern"
        reason = modern
    elif classical or language in {"sa-IAST", "sa-Latn"}:
        route, reason = "classical", classical or [f"language:{language}"]
    elif modern:
        route, reason = "modern", modern
    else:
        route, reason = rules["default_route"], ["default"]
    return {"route": route, "reasons": reason}


def retrieval_plan(
    text: str, route: str, expansions: Sequence[Mapping[str, Any]], config: Mapping[str, Any], audience: str
) -> dict[str, Any]:
    quotas = dict(config["plan"]["quotas"][route])
    # A fuzzy match is a guess at what the reader meant: "Brahma" matches the herb "Brahmi" when the question is about
    # brahma muhūrta, a time of day. Searching that guess's synonyms returns records about something else entirely, so a
    # fuzzy match is shown as possibly related and never searched. Same rule as literature_vocab.lexicon_terms.
    extra = [
        item["expansion"]
        for item in expansions
        if item.get("relation") != "approximate" and item.get("match_type") != "fuzzy"
    ]
    expanded = " ".join([text, *extra]) if extra else None
    return {
        "collections": list(quotas),
        "quotas": quotas,
        "queries": {"original": text, "expanded": expanded},
        "filters": {
            "audience": audience,
            "licence": "cleared_and_redistributable_only" if audience == "public" else "local_index_all_lanes",
        },
        "score_policy": "per-collection only; never compare scores across collections",
    }


def analyse_query(
    raw: Any, lexicon: Lexicon, config: Mapping[str, Any], audience: str | None = None
) -> dict[str, Any]:
    """Full rule-engine pass. Raises QueryRejected for invalid input (never a stack trace)."""
    audience = audience or config["plan"]["default_audience"]
    text = validate_query(raw, config)
    language = detect_language(text, config)
    emergency = emergency_check(text, config)
    explain: dict[str, Any] = {"language": language, "normalised": tn.forms(text)}
    if emergency["is_emergency"]:
        return {
            "query": text, "route": "emergency", "emergency": emergency, "plan": None,
            "expansions": [], "sources_differ": [], "explain": {**explain, "emergency_matched": emergency["matched"]},
        }
    lookup = expansions_for(text, lexicon, config)
    intent = route_intent(text, language["language"], config)
    plan = retrieval_plan(text, intent["route"], lookup["expansions"], config, audience)
    explain.update(
        {
            "intent": intent,
            "expansions": [
                {
                    "text_key": "query.expanded",
                    "params": {"term": e["query_term"], "target": e["expansion"], "source": e["source_name"], "status": e["status"]},
                    "relation": e["relation"], "source_url": e["source_url"], "match_type": e["match_type"],
                    "match_score": e["match_score"], "style": e["display"]["style"],
                }
                for e in lookup["expansions"]
            ],
            "sources_differ": lookup["sources_differ"],
        }
    )
    return {
        "query": text, "route": intent["route"], "emergency": emergency, "plan": plan,
        "expansions": lookup["expansions"], "lexicon_matches": lookup["matches"],
        "sources_differ": lookup["sources_differ"], "explain": explain,
    }


__all__ = [
    "QueryRejected", "Suggestion", "analyse_query", "detect_language", "emergency_check", "expansions_for",
    "load_query_config", "retrieval_plan", "route_intent", "validate_query",
]

