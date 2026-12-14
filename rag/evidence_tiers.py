"""Evidence tiers strong / weak / none (ported from AACHARYA brain/retrieval.tier_for, MIT).

``coverage`` = share of the question's content words that occur in a retrieved text, after
spelling-insensitive folding (``text_normalize.loose_key``: Devanagari, IAST, Hinglish and
English spellings meet). A query word also matches a longer text word it starts (inflection,
"brahma" / "brāhme").

    none    nothing retrieved, or no text covers min_coverage of the question
    weak    best coverage below strong_coverage: related material, not an answer
    strong  best coverage at or above strong_coverage

Mapped onto the existing states (``research_api_config.json`` → ``evidence_tiers.states``):
strong → ``evidence_found``, weak → ``related_evidence_only``, none → ``insufficient_evidence``
(the same state the claim check reaches with ``source_cards_only`` and the scorer's
"not enough evidence"). Thresholds are AACHARYA's (0.20 / 0.34) and are not calibrated here;
tune them only on the dev split (``eval_retrieval.sweep_abstain_threshold``).
"""

from __future__ import annotations

from typing import Any, Iterable, Mapping, Sequence

import text_normalize as tn

DEFAULTS = {"min_coverage": 0.20, "strong_coverage": 0.34, "min_word_len": 3, "prefix_min_len": 4, "question_stopwords": []}


def settings(config: Mapping[str, Any] | None) -> dict[str, Any]:
    return {**DEFAULTS, **((config or {}).get("evidence_tiers") or {})}


def _keys(text: str) -> list[str]:
    return [word for word in tn.loose_key(text).split() if word]


def question_terms(question: str, config: Mapping[str, Any] | None = None) -> list[str]:
    rules = settings(config)
    stop = {tn.loose_key(w) for w in rules["question_stopwords"]}
    seen, out = set(), []
    for word in _keys(question):
        if len(word) >= int(rules["min_word_len"]) and word not in stop and word not in seen:
            seen.add(word)
            out.append(word)
    return out


def coverage(question: str, text: str, config: Mapping[str, Any] | None = None) -> float:
    rules = settings(config)
    terms = question_terms(question, config)
    if not terms:
        return 0.0
    words = set(_keys(text))
    minimum = int(rules["prefix_min_len"])

    def found(term: str) -> bool:
        return term in words or (len(term) >= minimum and any(w.startswith(term) for w in words))

    return round(sum(found(term) for term in terms) / len(terms), 4)


def tier(best_coverage: float | None, config: Mapping[str, Any] | None = None) -> str:
    rules = settings(config)
    if best_coverage is None or best_coverage < float(rules["min_coverage"]):
        return "none"
    return "strong" if best_coverage >= float(rules["strong_coverage"]) else "weak"


def card_text(card: Mapping[str, Any]) -> str:
    citation = card.get("citation") or {}
    return " ".join(str(part or "") for part in (citation.get("title") or card.get("title"), card.get("text")))


def tiers_for(question: str, cards_by_collection: Mapping[str, Sequence[Mapping[str, Any]]],
              config: Mapping[str, Any] | None = None) -> dict[str, Any]:
    order = {"none": 0, "weak": 1, "strong": 2}
    per = {}
    for collection, cards in cards_by_collection.items():
        best = max((coverage(question, card_text(card), config) for card in cards), default=None)
        per[collection] = {"tier": tier(best, config), "best_coverage": best}
    overall = max((block["tier"] for block in per.values()), key=order.get, default="none")
    states = (config or {}).get("evidence_tiers", {}).get("states") or {
        "strong": "evidence_found", "weak": "related_evidence_only", "none": "insufficient_evidence"}
    return {"per_collection": per, "overall": overall, "state": states[overall],
            "thresholds": {k: settings(config)[k] for k in ("min_coverage", "strong_coverage")},
            "calibrated": False}


def usable(question: str, cards: Iterable[Mapping[str, Any]], config: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    """Cards whose coverage reaches min_coverage, each with its coverage attached."""
    minimum = float(settings(config)["min_coverage"])
    out = []
    for card in cards:
        value = coverage(question, card_text(card), config)
        if value >= minimum:
            out.append({**card, "coverage": value})
    return out
