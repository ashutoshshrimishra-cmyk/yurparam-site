"""Output guards ported from AACHARYA brain/grounding.py and brain/agents/knowledge.py (MIT).

Only what ``claim_check`` and ``citations`` did not already cover:

* **Quotes word for word.** A quoted span ("…", “…”, «…») of 3+ words must occur verbatim in
  one of the sources the sentence cites (Unicode NFC, case and whitespace folded).
* **Garbled text.** A model copying "almost right" writes words that occur in no source
  ("गिलोस" for "गिलोय", a 40-letter Sanskrit-looking run-on). Checked for Indic tokens only
  (Devanagari, or Latin with IAST diacritics), where the sources and our own vocabulary
  cover the words: ``mangled_words`` (one very long unknown word spoils a sentence) and
  ``unknown_share`` (share of unknown longer words in the whole answer). English is not
  checked this way: its vocabulary is open, and ``claim_check``'s content-word support
  already bounds unsupported English wording.
* **Language.** The answer must be written in the script of the question's language
  (Hindi in Devanagari; English and Hinglish in Latin script). Very short texts pass.

Deterministic, no model.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Iterable, Mapping

WORD_RE = re.compile(r"[\w\u0900-\u097F]+", re.UNICODE)
QUOTE_RE = re.compile(r"[\"“”«»]\s*([^\"“”«»]{3,}?)\s*[\"“”«»]")
CITATION_RE = re.compile(r"\[[^\]]*\]")
IAST_RE = re.compile(r"[āīūṛṝḷḹṅñṭḍṇśṣṃḥ]")
DEVA_RE = re.compile(r"[\u0900-\u097F]")
DEFAULTS = {"quote_min_words": 3, "mangled_min_len": 12, "unknown_min_len": 4, "max_unknown_indic": 0.25,
            "language_min_letters": 6, "hindi_min_deva_share": 0.2, "latin_max_deva_share": 0.1}


def _norm(text: str) -> str:
    value = unicodedata.normalize("NFC", text or "").casefold()
    value = re.sub(r"\s+", " ", value)
    return value.strip(" .,;:!?।॥/'\"“”«»()[]")


def words(text: str) -> list[str]:
    return WORD_RE.findall(unicodedata.normalize("NFC", text or "").casefold())


def script_of(token: str) -> str | None:
    if DEVA_RE.search(token):
        return "deva"
    if IAST_RE.search(token):
        return "iast"
    return None


def is_indic(token: str) -> bool:
    return script_of(token) is not None


def source_scripts(source_texts: Iterable[str]) -> set[str]:
    return {script for text in source_texts for w in words(text) if (script := script_of(w))}


def settings(config: Mapping[str, Any] | None) -> dict[str, Any]:
    return {**DEFAULTS, **((config or {}).get("answer_guards") or {})}


# --- quotes -------------------------------------------------------------------------------


def quoted_spans(text: str, min_words: int = 3) -> list[str]:
    return [m.group(1).strip() for m in QUOTE_RE.finditer(text or "") if len(m.group(1).split()) >= min_words]


def unquoted_spans(sentence: str, source_texts: Iterable[str], min_words: int = 3) -> list[str]:
    """Quoted spans of the sentence that are not word-for-word in any of the given sources."""
    sources = [_norm(t) for t in source_texts]
    return [span for span in quoted_spans(sentence, min_words) if not any(_norm(span) in source for source in sources)]


# --- garbled text ---------------------------------------------------------------------------


def vocabulary(texts: Iterable[str]) -> set[str]:
    out: set[str] = set()
    for text in texts:
        out.update(words(text))
    return out


def mangled_words(sentence: str, source_texts: Iterable[str], vocab: Iterable[str] = (), min_len: int = 12) -> list[str]:
    """Long Indic words found in no source and no vocabulary.

    Only words in a script the sources also use are judged: a Hindi (Devanagari) claim about
    an English or IAST source cannot be checked word by word.
    """
    texts = list(source_texts)
    scripts = source_scripts(texts)
    known = vocabulary(texts) | set(vocab)
    return [w for w in words(CITATION_RE.sub(" ", sentence))
            if len(w) >= min_len and script_of(w) in scripts and w not in known]


def unknown_share(answer: str, source_texts: Iterable[str], vocab: Iterable[str] = (), min_len: int = 4) -> float | None:
    """Share of the answer's longer Indic words (in a script the sources use) found in no source
    and no vocabulary; None if there is nothing to judge."""
    texts = list(source_texts)
    scripts = source_scripts(texts)
    known = vocabulary(texts) | set(vocab)
    tokens = [w for w in words(CITATION_RE.sub(" ", answer)) if len(w) >= min_len and script_of(w) in scripts]
    if not tokens:
        return None
    return round(sum(1 for w in tokens if w not in known) / len(tokens), 4)


# --- language -------------------------------------------------------------------------------


def answer_language_ok(text: str, language: str | None, min_letters: int = 6,
                       hindi_min: float = DEFAULTS["hindi_min_deva_share"], latin_max: float = DEFAULTS["latin_max_deva_share"]) -> bool:
    """Hindi needs a real share of Devanagari; English and Hinglish must be (almost) free of it.

    The Hindi floor is low on purpose: research answers in Hindi keep English technical terms
    and quote English abstracts verbatim. Devanagari vowel signs count as letters.
    Thresholds are not calibrated; data_check's gold check shows how gold answers fare.
    """
    if language not in ("en", "hi", "hinglish"):
        return True
    body = CITATION_RE.sub(" ", text or "")
    letters = [ch for ch in body if ch.isalpha() or ("\u0900" <= ch <= "\u097f" and unicodedata.category(ch).startswith("M"))]
    if len(letters) < min_letters:
        return True
    ratio = sum("\u0900" <= ch <= "\u097f" for ch in letters) / len(letters)
    return ratio >= hindi_min if language == "hi" else ratio < latin_max
