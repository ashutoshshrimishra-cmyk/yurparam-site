"""Claim-to-source verifier for generated summaries (M5).

Every sentence a generator writes is a claim. A claim is kept only if it

0. is not a study-type, caution or disclaimer line (those come from metadata, not the model);
1. cites at least one source number ``[n]`` that exists in the numbered source list;
2. names no DOI / PMID / PMCID that is absent from the sources it cites;
3. contains no number that is absent from the cited source text;
4. uses no study-design word (randomised, meta-analysis, …) that contradicts the cited
   source's metadata study type; and
5. has at least ``min_support`` of its content words in the cited source text.

Everything else is dropped with a reason. When no claim survives, the response falls back
to the source cards alone. The check is deterministic and lexical: a claim written in a
different language or script from its source cannot be verified and is dropped.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Callable, Mapping, Sequence

from evidence import load_evidence_config

CITATION_RE = re.compile(r"\[(\s*\d+\s*(?:[,;–-]\s*\d+\s*)*)\]")
SENTENCE_RE = re.compile(r"(?<=[.!?।])\s+|\n+")
DOI_RE = re.compile(r"\b10\.\d{1,9}/[^\s\]\)\[,;]+", re.IGNORECASE)
PMID_RE = re.compile(r"\bPMID[:\s]*(\d{4,9})\b", re.IGNORECASE)
PMCID_RE = re.compile(r"\bPMC\d{4,9}\b", re.IGNORECASE)
NUMBER_RE = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)?%?")
WORD_RE = re.compile(r"[\w\u0900-\u097F]+", re.UNICODE)


def _fold(text: str) -> str:
    value = unicodedata.normalize("NFKD", (text or "").casefold())
    return "".join(ch for ch in value if not unicodedata.combining(ch))


def _cited_numbers(sentence: str) -> list[int]:
    numbers: list[int] = []
    for group in CITATION_RE.findall(sentence):
        for part in re.split(r"[,;]", group):
            bounds = re.split(r"[–-]", part)
            if len(bounds) == 2 and all(b.strip().isdigit() for b in bounds):
                low, high = int(bounds[0]), int(bounds[1])
                numbers.extend(range(low, high + 1) if 0 < high - low <= 10 else [low, high])
            elif part.strip().isdigit():
                numbers.append(int(part.strip()))
    return list(dict.fromkeys(numbers))


def _content_words(text: str, stopwords: set[str]) -> list[str]:
    return [word for word in WORD_RE.findall(_fold(text)) if len(word) > 2 and word not in stopwords and not word.isdigit()]


def _supported(word: str, source_words: set[str], source_prefixes: set[str]) -> bool:
    # Prefix match on the first 6 characters tolerates inflection (improve / improved).
    return word in source_words or (len(word) >= 6 and word[:6] in source_prefixes)


def deva_ratio(text: str) -> float:
    letters = [ch for ch in text if ch.isalpha()]
    return sum("\u0900" <= ch <= "\u097f" for ch in letters) / len(letters) if letters else 0.0


def cited_numbers(sentence: str) -> list[int]:
    """Public name for the source numbers a sentence cites, e.g. [1, 2] → [1, 2]."""
    return _cited_numbers(sentence)


CITATION_ONLY_RE = re.compile(r"^(?:\[\s*\d+\s*(?:[,;–-]\s*\d+\s*)*\]\s*)+[.।]?$")
# A full stop after these does not end a sentence (single initials such as "W. somnifera").
ABBREVIATION_END_RE = re.compile(r"(?:\b[A-Z]|\bet al|\be\.g|\bi\.e|\bvs|\bcf|\bapprox|\bFig|\bNo|\bDr|\bSp|\bspp)\.$")


def split_claims(text: str) -> list[str]:
    """Split into sentences; keep "… text. [1]" together and do not split after initials.

    Models often put the citation after the full stop. A fragment that is only citations
    belongs to the sentence before it.
    """
    value = text or ""
    parts: list[tuple[str, str]] = []  # (sentence, separator that followed it)
    position = 0
    for match in SENTENCE_RE.finditer(value):
        parts.append((value[position:match.start()], match.group(0)))
        position = match.end()
    parts.append((value[position:], ""))
    out: list[str] = []
    joinable = False  # previous sentence ended in an abbreviation, on the same line
    for raw, separator in parts:
        part = raw.strip()
        if not part:
            continue
        if out and CITATION_ONLY_RE.match(part):
            out[-1] = f"{out[-1]} {part}"
        elif out and joinable:
            out[-1] = f"{out[-1]} {part}"
        else:
            out.append(part)
        joinable = "\n" not in separator and bool(ABBREVIATION_END_RE.search(out[-1]))
    return out


def verify_claims(
    generated: str,
    sources: Sequence[Mapping[str, Any]],
    config: Mapping[str, Any] | None = None,
    claim_language: str | None = None,
    semantic_support: Callable[[str, Sequence[str]], float] | None = None,
) -> dict[str, Any]:
    """``sources``: numbered cards ``{number, chunk_id, text, citation?, evidence?}``.

    Claims in another language from their (English) sources cannot be checked word by
    word. For those claims only (Devanagari, or ``claim_language`` hinglish/hi), and only
    if ``semantic_support`` is given, cross-lingual similarity may stand in for lexical
    support; otherwise they are dropped as ``unverifiable_cross_language``.
    """
    config = config or load_evidence_config()
    rules = config["claim_check"]
    stopwords = {_fold(w) for w in rules["stopwords_en"] + rules["stopwords_hi"]}
    by_number = {int(source["number"]): source for source in sources}
    design_words = config["claim_design_words"]
    compatible = config["design_word_compatible"]
    reserved = [re.compile(pattern, re.IGNORECASE) for pattern in rules.get("reserved_label_patterns", [])]
    kept: list[dict[str, Any]] = []
    dropped: list[dict[str, Any]] = []
    fake_ids: list[str] = []

    for claim in split_claims(generated):
        numbers = _cited_numbers(claim)
        body = CITATION_RE.sub(" ", claim)
        reason = None
        if any(pattern.search(_fold(body)) for pattern in reserved):
            reason = "label_reserved_for_metadata"
        elif not numbers:
            reason = "no_citation"
        unknown = [n for n in numbers if n not in by_number]
        if unknown and reason != "label_reserved_for_metadata":
            fake_ids.extend(f"[{n}]" for n in unknown)
            reason = reason or "cites_unknown_source"
        cited = [by_number[n] for n in numbers if n in by_number]
        source_text = " ".join(str(source.get("text") or "") for source in cited)
        folded_source = _fold(source_text)
        identifiers: set[str] = set()
        for source in cited:
            citation = source.get("citation") or {}
            for key in ("doi", "pmid", "pmcid"):
                if citation.get(key):
                    identifiers.add(_fold(str(citation[key])))
        if not reason:
            named = [m.group(0).rstrip(".") for m in DOI_RE.finditer(body)] + PMID_RE.findall(body) + PMCID_RE.findall(body)
            missing = [item for item in named if _fold(item) not in identifiers]
            if missing:
                fake_ids.extend(missing)
                reason = "identifier_not_in_cited_source"
        if not reason:
            # Identifiers were checked above; their digits are not study numbers.
            without_ids = PMCID_RE.sub(" ", PMID_RE.sub(" ", DOI_RE.sub(" ", body)))
            numbers_in_claim = [n.rstrip("%").replace(",", ".") for n in NUMBER_RE.findall(without_ids)]
            source_numbers = {n.rstrip("%").replace(",", ".") for n in NUMBER_RE.findall(source_text)}
            if any(n not in source_numbers for n in numbers_in_claim):
                reason = "number_not_in_cited_source"
        if not reason:
            folded_claim = _fold(body)
            for design, words in design_words.items():
                if any(re.search(rf"\b{re.escape(word)}\b", folded_claim) for word in words):
                    types = {(source.get("evidence") or {}).get("study_type") for source in cited}
                    if not types & set(compatible.get(design, [design])):
                        reason = "study_design_not_in_metadata"
                        break
        support = None
        method = "lexical"
        if not reason:
            words = _content_words(body, stopwords)
            if len(words) < int(rules["min_content_words"]):
                reason = "too_short_to_verify"
            else:
                source_words = set(WORD_RE.findall(folded_source))
                prefixes = {word[:6] for word in source_words if len(word) >= 6}
                support = sum(_supported(word, source_words, prefixes) for word in words) / len(words)
                cross = deva_ratio(body) >= float(rules.get("cross_language_min_deva_ratio", 0.5)) or claim_language in {"hi", "hinglish"}
                if support < float(rules["min_support"]) and cross:
                    if semantic_support is None:
                        reason = "unverifiable_cross_language"
                    else:
                        support = float(semantic_support(body, [str(s.get("text") or "") for s in cited]))
                        method = "semantic"
                        if support < float(rules["semantic_min_support"]):
                            reason = "not_supported_by_cited_source"
                elif support < float(rules["min_support"]):
                    reason = "not_supported_by_cited_source"
        record = {"text": claim, "cited": numbers, "chunk_ids": [source["chunk_id"] for source in cited]}
        if reason:
            dropped.append({**record, "reason": reason, "support": support})
        else:
            kept.append({**record, "support": round(support or 0.0, 3), "support_method": method})

    mode = "summary" if kept else "source_cards_only"
    return {
        "mode": mode,
        "claims": kept,
        "dropped": dropped,
        "fake_ids": fake_ids,
        "fake_id_count": len(fake_ids),
        "message_key": None if kept else "summary.source_cards_only",
        "removed_key": "summary.claims_removed" if dropped and kept else None,
        "verifier": "claim_check.verify_claims (lexical, deterministic)",
    }


def semantic_support_from_embedder(embedder: Any) -> Callable[[str, Sequence[str]], float] | None:
    """Cross-lingual claim support: max cosine between the claim and any source sentence.

    ``embedder`` needs ``encode_symmetric`` returning normalised vectors (the index's e5
    embedder). Used by the website pipeline and by ``research_scorer``; the threshold
    (``semantic_min_support``) is not calibrated yet.
    """
    if embedder is None or not hasattr(embedder, "encode_symmetric"):
        return None

    def support(claim: str, source_texts: Sequence[str]) -> float:
        sentences = [s for text in source_texts for s in SENTENCE_RE.split(text) if len(s.split()) >= 4][:40]
        if not sentences:
            return 0.0
        vectors = embedder.encode_symmetric([claim, *sentences])
        return float((vectors[1:] @ vectors[0]).max())

    return support
