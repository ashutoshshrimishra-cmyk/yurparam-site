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
different language or script from its source cannot be verified and is dropped, unless an
embedder is supplied (``semantic_support``) or the optional NLI check is on (``claim_check.nli_mode``). Config ``claim_check.support_basis`` chooses what the lexical
share is measured against, and ``claim_check.semantic_backstop`` lets the embedder also rescue a same-language
claim whose lexical share is too low. Both default to the original behaviour. Every kept or dropped
sentence carries the numbers that decided it (``scores``); they are uncalibrated scores, not probabilities.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Callable, Iterable, Mapping, Sequence

import answer_guards as ag
from evidence import load_evidence_config

CITATION_RE = re.compile(r"\[(\s*\d+\s*(?:[,;–-]\s*\d+\s*)*)\]")
SENTENCE_RE = re.compile(r"(?<=[.!?।;])\s+|\n+")
ABSTAIN_RE = re.compile(r"not enough evidence|do not address|does not address|sources do not", re.IGNORECASE)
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


SUPPORT_BASES = ("cited_text", "body", "best_sentence")
NLI_MODES = ("off", "replace", "and")
NLI_LABELS = ("entailment", "neutral", "contradiction")


def nli_entails(verdict: Mapping[str, Any]) -> bool:
    """The measured rule, no tuned threshold: "entailment" is the top label."""
    return max(NLI_LABELS, key=lambda label: float(verdict.get(label, 0.0))) == "entailment"


def _share(words: Sequence[str], folded_text: str) -> float:
    """Share of the claim's content words that occur in the (already folded) text."""
    source_words = set(WORD_RE.findall(folded_text))
    prefixes = {word[:6] for word in source_words if len(word) >= 6}
    return sum(_supported(word, source_words, prefixes) for word in words) / len(words)


def _body_text(card: Mapping[str, Any]) -> str:
    """The passage without its title: ``body`` if the card carries one (``/verify`` cards do), else ``text``."""
    body = card.get("body")
    return str(body if body is not None else card.get("text") or "")


def lexical_scores(words: Sequence[str], cited: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """The three lexical shares of one claim against its cited cards, all in 0..1.

    ``cited_text``: all content words against the whole cited text, title included (the original check);
    ``body``: the same without titles; ``best_sentence``: the best single body sentence. ``best_source`` is
    the number of the card that sentence came from. Diagnostic and decision input; uncalibrated.
    """
    whole = " ".join(str(card.get("text") or "") for card in cited)
    bodies = [_body_text(card) for card in cited]
    best, best_source = 0.0, None
    for card, body in zip(cited, bodies, strict=True):
        for sentence in SENTENCE_RE.split(body):
            if sentence.strip():
                share = _share(words, _fold(sentence))
                if share > best:
                    best, best_source = share, card.get("number")
    return {
        "cited_text": _share(words, _fold(whole)),
        "body": _share(words, _fold(" ".join(bodies))) if any(b.strip() for b in bodies) else 0.0,
        "best_sentence": best,
        "best_source": best_source,
    }


DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
UNITS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
                                    "fifteen sixteen seventeen eighteen nineteen".split())}
TENS = {w: 10 * i for i, w in enumerate("_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()) if w != "_"}
SCALES = {"hundred": 100, "thousand": 1000}
_NUMBER_WORD = "|".join(sorted([*UNITS, *TENS, *SCALES], key=len, reverse=True))
# A run of number words: "twenty-eight", "one hundred and twenty", "two thousand five hundred".
NUMBER_WORD_RE = re.compile(rf"\b(?:{_NUMBER_WORD})(?:(?:[-\s]+|\s+and\s+)(?:{_NUMBER_WORD}))*\b", re.IGNORECASE)
# "one" is usually a pronoun here ("no one", "one of the trials"): not a count.
PRONOUN_ONE_BEFORE_RE = re.compile(r"\b(?:no|any|every|each|the|this|that|which|whichever|some|every)\s+$", re.IGNORECASE)
PRONOUN_ONE_AFTER_RE = re.compile(
    r"^\s+(?:of|another|or|can|may|might|should|must|would|could|will|is|was|who|that|which|has|had)\b", re.IGNORECASE)


def _read_number_words(words: Sequence[str]) -> list[int]:
    """Words of one run → numbers. A sequence that is not one number ("five ten") stays two."""
    numbers: list[int] = []
    total = current = 0
    last: str | None = None   # "u" 1-9, "t" 10-19, "d" tens, "h" hundred, "k" thousand, "z" zero
    open_number = False

    def close() -> None:
        nonlocal total, current, last, open_number
        if open_number:
            numbers.append(total + current)
        total = current = 0
        last, open_number = None, False

    for position, word in enumerate(words):
        if word == "and":
            nxt = words[position + 1] if position + 1 < len(words) else ""
            if last in {"h", "k"} and nxt in UNITS | TENS:
                continue
            close()
            continue
        if word in SCALES:
            if last == ("h" if word == "hundred" else "k"):   # "hundred hundred", "thousand thousand": two numbers
                close()
            if word == "hundred":
                current = (current or 1) * 100
                last = "h"
            else:
                total += (current or 1) * 1000
                current = 0
                last = "k"
            open_number = True
            continue
        value = UNITS.get(word, TENS.get(word))
        kind = "z" if word == "zero" else "d" if word in TENS else "u" if value is not None and value < 10 else "t"
        valid = (
            last is None
            or (last == "d" and kind == "u" and value != 0)
            or (last in {"h", "k"} and kind in {"u", "t", "d"} and value != 0)
        )
        if not valid:
            close()
        current += value
        last = kind
        open_number = True
    close()
    return numbers


def number_words_to_digits(text: str) -> str:
    """English number words → digits ("Twenty-eight studies" → "28 studies", "one hundred and twenty" → "120").

    Used on source text and on claims, so "Forty adults" and "40 adults" compare equal. "one" as a
    pronoun ("no one", "one of the") is left alone.
    """
    def value(match: re.Match[str]) -> str:
        words = re.findall(r"[a-z]+", match.group(0).casefold())
        if words == ["one"] and (PRONOUN_ONE_BEFORE_RE.search(match.string[:match.start()])
                                 or PRONOUN_ONE_AFTER_RE.match(match.string[match.end():])):
            return match.group(0)
        return " ".join(str(number) for number in _read_number_words(words))

    return NUMBER_WORD_RE.sub(value, text or "")


# --- polarity: "improved" against "did not improve" -------------------------------------------------
POLARITY_TOKEN_RE = re.compile(r"[\w\u0900-\u097F]+|[,:()\[\]]")
CONTRACTION_RE = re.compile(r"\b(\w+)n['’]t\b", re.IGNORECASE)


def _sentence_polarity(sentence: str, polarity: Mapping[str, Any], stopwords: set[str]) -> tuple[set[str], set[str]]:
    """(positive stems, negated stems) of one sentence.

    A negation cue negates the next content word, and one more after a qualifier ("no significant
    difference" negates both). Punctuation, "but", "however", … end the scope. Stems are the first six
    letters, as in the lexical support check.
    """
    cues, qualifiers = set(polarity["cues"]), set(polarity["qualifiers"])
    breaks, skip = set(polarity["breaks"]), set(polarity["skip_words"])
    tokens = POLARITY_TOKEN_RE.findall(CONTRACTION_RE.sub(r"\1 not", _fold(sentence)))
    positive: set[str] = set()
    negated: set[str] = set()
    left = 0
    for index, token in enumerate(tokens):
        if not token[0].isalnum():
            left = 0
        elif token in breaks:
            left = 0
        elif token in cues:
            following = tokens[index + 1] if index + 1 < len(tokens) else ""
            left = 0 if following == "only" else 1   # "not only X but also Y" is not a negation
        elif len(token) > 2 and token not in stopwords and token not in skip and not token.isdigit():
            if left:
                negated.add(token[:6])
                if token not in qualifiers:
                    left -= 1
            else:
                positive.add(token[:6])
    return positive, negated


def polarity_conflict(claim: str, source_text: str, rules: Mapping[str, Any], stopwords: set[str]) -> tuple[str, str] | None:
    """(reason, evidence) when the claim says the opposite of the source sentence it matches best, else None.

    Deterministic and uncalibrated. Checks negation (claim positive where the source is negated, or the
    reverse) and direction words (increase / decrease, higher / lower, …). Nothing else: other antonyms and
    scope beyond the marked words are not covered.
    """
    polarity = rules.get("polarity")
    if not polarity:
        return None
    claim_pos, claim_neg = _sentence_polarity(claim, polarity, stopwords)
    claim_stems = claim_pos | claim_neg
    if not claim_stems:
        return None
    rows = []
    for sentence in SENTENCE_RE.split(source_text or ""):
        if sentence.strip():
            pos, neg = _sentence_polarity(sentence, polarity, stopwords)
            rows.append((len(claim_stems & (pos | neg)), pos, neg))
    if not rows:
        return None
    best = max(row[0] for row in rows)
    if best < int(polarity["min_overlap_words"]) or best / len(claim_stems) < float(polarity["min_overlap_share"]):
        return None   # no source sentence is close enough to compare polarity
    tied = [row for row in rows if row[0] == best]
    flips = [(claim_pos & neg) - pos | (claim_neg & pos) - neg for _, pos, neg in tied]
    if all(flips):
        return "negation_contradicts_cited_source", ", ".join(sorted(set().union(*flips)))[:120]
    for first, second in polarity["direction_pairs"]:
        for a, b in ((first, second), (second, first)):
            if any(stem.startswith(a) for stem in claim_stems) and not any(stem.startswith(b) for stem in claim_stems):
                if all(any((pos | neg) and stem.startswith(b) for stem in pos | neg)
                       and not any(stem.startswith(a) for stem in pos | neg) for _, pos, neg in tied):
                    return "direction_reversed", f"{a}* in the claim, {b}* in the source"
    return None



def absence_check(body: str, source_text: str, config: Mapping[str, Any],
                  cards: Sequence[Mapping[str, Any]] = ()) -> tuple[str | None, str | None]:
    """For "X is not stated" sentences: ("contradicted", evidence) / ("verified", topic) / (None, None).

    A topic with ``metadata_field`` is checked against the cards' metadata (e.g. study type
    from Europe PMC), not against the abstract text.
    """
    rules = config.get("absence_claims") or {}
    folded = _fold(body)
    if not any(_fold(phrase) in folded for phrase in rules.get("phrases", [])):
        return None, None
    source = number_words_to_digits(source_text)
    for topic, spec in (rules.get("topics") or {}).items():
        if any(_fold(word) in folded for word in spec["words"]):
            field = spec.get("metadata_field")
            if field:
                known = sorted({str((c.get("evidence") or {}).get(field)) for c in cards
                                if (c.get("evidence") or {}).get(field) not in (None, "", "design_not_stated")})
                return ("contradicted", f"{topic}: metadata says {', '.join(known)}") if known else ("verified", topic)
            for pattern in spec["present_in_source"]:
                match = re.search(pattern, source, re.IGNORECASE)
                if match:
                    start = max(0, match.start() - 40)
                    return "contradicted", f"{topic}: …{source[start:match.end() + 20]}…"
            return "verified", topic
    return None, None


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
    vocabulary: Iterable[str] | None = None,
    entailment: Callable[[str, str], Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """``sources``: numbered cards ``{number, chunk_id, text, citation?, evidence?}``.

    ``entailment`` (optional, used only if ``claim_check.nli_mode`` is "replace" or "and"): ``(premise, hypothesis)`` →
    NLI probabilities, or ``{"skipped": why}`` (see nli_support.py). "replace": after every guard has passed, "entailment is
    the top label" decides in place of the word-overlap and semantic steps. "and": a sentence must pass those steps and be
    entailed. A skipped check drops the sentence (``nli_not_run``). Without the hook nothing changes.

    Claims in another language from their (English) sources cannot be checked word by
    word. For those claims only (Devanagari, or ``claim_language`` hinglish/hi), and only
    if ``semantic_support`` is given, cross-lingual similarity may stand in for lexical
    support; otherwise they are dropped as ``unverifiable_cross_language``.
    """
    config = config or load_evidence_config()
    rules = config["claim_check"]
    guards = ag.settings(rules)
    vocab = set(vocabulary or ())
    stopwords = {_fold(w) for w in rules["stopwords_en"] + rules["stopwords_hi"]}
    by_number = {int(source["number"]): source for source in sources}
    basis = str(rules.get("support_basis", "cited_text"))
    if basis not in SUPPORT_BASES:
        raise ValueError(f"claim_check.support_basis must be one of {SUPPORT_BASES}, not {basis!r}")
    backstop = bool(rules.get("semantic_backstop", False))
    nli_mode = str(rules.get("nli_mode", "off"))
    if nli_mode not in NLI_MODES:
        raise ValueError(f"claim_check.nli_mode must be one of {NLI_MODES}, not {nli_mode!r}")
    nli_active = nli_mode != "off" and entailment is not None
    design_words = config["claim_design_words"]
    compatible = config["design_word_compatible"]
    reserved = [re.compile(pattern, re.IGNORECASE) for pattern in rules.get("reserved_label_patterns", [])]
    kept: list[dict[str, Any]] = []
    dropped: list[dict[str, Any]] = []
    fake_ids: list[str] = []

    for position, claim in enumerate(split_claims(generated)):
        numbers = _cited_numbers(claim)
        body = CITATION_RE.sub(" ", claim).translate(DEVANAGARI_DIGITS)
        reason = None
        evidence = None
        abstain = False
        # Language-agnostic: "sample size not stated" is checked against the source text
        # (cited sources, or all sources if none is cited), in English, Hindi or Hinglish.
        checked = [by_number[n] for n in numbers if n in by_number] or list(sources)
        absence, absence_detail = absence_check(
            body, " ".join(str(card.get("text") or "") for card in checked), rules, checked)
        if any(pattern.search(_fold(body)) for pattern in reserved):
            reason = "label_reserved_for_metadata"
        elif absence == "contradicted":
            reason, evidence = "absence_contradicted_by_source", absence_detail
        elif not numbers:
            if ABSTAIN_RE.search(body):
                abstain = True
            else:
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
        cited_texts = [str(source.get("text") or "") for source in cited]
        if not reason and ag.unquoted_spans(body, cited_texts, int(guards["quote_min_words"])):
            reason, evidence = "quote_not_in_cited_source", "; ".join(ag.unquoted_spans(body, cited_texts, int(guards["quote_min_words"])))[:200]
        if not reason:
            garbled = ag.mangled_words(body, cited_texts, vocab, int(guards["mangled_min_len"]))
            if garbled:
                reason, evidence = "garbled_word", ", ".join(garbled[:3])
        if not reason:
            # Identifiers were checked above; their digits are not study numbers.
            without_ids = number_words_to_digits(PMCID_RE.sub(" ", PMID_RE.sub(" ", DOI_RE.sub(" ", body))))
            numbers_in_claim = [n.rstrip("%").replace(",", ".") for n in NUMBER_RE.findall(without_ids)]
            source_numbers = {n.rstrip("%").replace(",", ".") for n in NUMBER_RE.findall(number_words_to_digits(source_text))}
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
        if not reason and not abstain and absence != "verified":
            folded_claim_words = set(WORD_RE.findall(CONTRACTION_RE.sub(r"\1 not", _fold(body))))
            source_word_set = set(WORD_RE.findall(CONTRACTION_RE.sub(r"\1 not", folded_source)))
            if ({"not", "no", "never"} & folded_claim_words) and not ({"not", "no", "never"} & source_word_set):
                reason = "negation_not_in_cited_source"
            claim_pair = re.search(r"\b(\w+)\s+reduced\b.*?compared with\s+(\w+)", body, re.IGNORECASE)
            source_pair = re.search(r"\b(\w+)\s+reduced\b.*?compared with\s+(\w+)", source_text, re.IGNORECASE)
            if (claim_pair and source_pair
                    and tuple(g.casefold() for g in claim_pair.groups()) == tuple(g.casefold() for g in source_pair.groups())[::-1]):
                reason = "comparison_reversed"
            if not reason:
                cross_claim = deva_ratio(body) >= float(rules.get("cross_language_min_deva_ratio", 0.5)) or claim_language in {"hi", "hinglish"}
                polarity = rules.get("polarity") or {}
                if cross_claim:
                    # Hindi against an English source: a Hindi "not" needs some negation in the cited source.
                    hindi_cues = set(polarity.get("hindi_negation_cues", []))
                    cited_cues = set(polarity.get("cues", []))
                    if hindi_cues & set(WORD_RE.findall(body)) and not cited_cues & set(WORD_RE.findall(folded_source)):
                        reason = "negation_not_in_cited_source"
                else:
                    conflict = polarity_conflict(body, source_text, rules, stopwords)
                    if conflict:
                        reason, evidence = conflict
        support = None
        method = "lexical"
        scores: dict[str, Any] | None = None
        if not reason and abstain:
            method = "abstain"
            support = 1.0
        elif not reason and absence == "verified":
            method = f"absence_verified:{absence_detail}"
            support = 1.0
        elif not reason:
            words = _content_words(number_words_to_digits(body), stopwords)   # "Forty" and "40" are the same word here
            if len(words) < int(rules["min_content_words"]):
                reason = "too_short_to_verify"
            else:
                scores = lexical_scores(words, cited)
                support = scores[basis]
                cross = deva_ratio(body) >= float(rules.get("cross_language_min_deva_ratio", 0.5)) or claim_language in {"hi", "hinglish"}
                if support < float(rules["min_support"]) and (cross or backstop) and not (nli_active and nli_mode == "replace"):
                    if semantic_support is None:
                        reason = "unverifiable_cross_language" if cross else "not_supported_by_cited_source"
                    else:
                        texts = cited_texts if basis == "cited_text" else [_body_text(source) for source in cited]
                        scores["semantic"] = float(semantic_support(body, texts))
                        support = scores["semantic"]
                        method = "semantic"
                        if support < float(rules["semantic_min_support"]):
                            reason = "not_supported_by_cited_source"
                elif support < float(rules["min_support"]):
                    reason = "not_supported_by_cited_source"
                if nli_active and (nli_mode == "replace" or not reason):
                    # Every guard has passed. "replace": the model alone decides; "and": the word-overlap result stands first.
                    verdict = entailment(" ".join(cited_texts), CITATION_RE.sub(" ", claim).strip())   # type: ignore[misc]
                    if "skipped" in verdict:
                        reason, evidence = "nli_not_run", str(verdict["skipped"])
                        scores["nli"] = {"skipped": str(verdict["skipped"])}
                    else:
                        scores["nli"] = {label: round(float(verdict.get(label, 0.0)), 4) for label in NLI_LABELS}
                        support = float(verdict.get("entailment", 0.0))
                        method = "nli" if nli_mode == "replace" else f"{method}+nli"
                        reason = None if nli_entails(verdict) else "not_entailed_by_cited_source"
        record = {"text": claim, "cited": numbers, "chunk_ids": [source["chunk_id"] for source in cited], "position": position}
        if scores:
            record["scores"] = {key: (round(value, 4) if isinstance(value, float) else value) for key, value in scores.items()}
        if reason:
            dropped.append({**record, "reason": reason, "support": support, **({"support_method": method} if support is not None else {}),
                            **({"evidence": evidence} if evidence else {})})
        else:
            kept.append({**record, "support": round(support or 0.0, 3), "support_method": method})

    all_texts = [str(source.get("text") or "") for source in sources]
    share = ag.unknown_share(generated, all_texts, vocab, int(guards["unknown_min_len"]))
    language_ok = ag.answer_language_ok(generated, claim_language, int(guards["language_min_letters"]),
                                        float(guards["hindi_min_deva_share"]), float(guards["latin_max_deva_share"]))
    answer_checks = {
        "language_ok": language_ok,
        "unknown_share_indic": share,
        "garbled": share is not None and share > float(guards["max_unknown_indic"]),
    }
    if not language_ok or answer_checks["garbled"]:
        # The whole answer is unusable: show source cards only.
        dropped.extend({**claim, "reason": "answer_wrong_language" if not language_ok else "answer_garbled", "support": claim.get("support")}
                       for claim in kept)
        kept = []
    mode = "summary" if kept else "source_cards_only"
    return {
        "mode": mode,
        "claims": kept,
        "dropped": dropped,
        "fake_ids": fake_ids,
        "fake_id_count": len(fake_ids),
        "answer_checks": answer_checks,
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
