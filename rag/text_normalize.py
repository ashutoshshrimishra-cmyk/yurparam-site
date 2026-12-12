"""Deterministic text normalisation for queries and lexicon terms (M4).

Transliteration uses ``indic_transliteration`` (MIT licence, verified on PyPI 2026-12-12).
All functions are pure and never raise on odd input; empty strings come back empty.
"""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

from indic_transliteration import sanscript

DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
LATIN_RE = re.compile(r"[A-Za-z\u00C0-\u024F\u1E00-\u1EFF]")
IAST_DIACRITIC_RE = re.compile(r"[āīūṛṝḷḹṅñṭḍṇśṣṃḥĀĪŪṚṜḶḸṄÑṬḌṆŚṢṂḤ]")
WORD_RE = re.compile(r"[\w\u0900-\u097F]+(?:[-'][\w\u0900-\u097F]+)*", re.UNICODE)

# IAST → common romanisation ("ascii fold"). ś and ṣ both become "sh", ṛ becomes "ri",
# matching spellings such as "dosha", "prakriti", "ashvagandha".
IAST_FOLD = {
    "ā": "a", "ī": "i", "ū": "u", "ṛ": "ri", "ṝ": "ri", "ḷ": "li", "ḹ": "li",
    "ṅ": "n", "ñ": "n", "ṇ": "n", "ṭ": "t", "ḍ": "d", "ś": "sh", "ṣ": "sh",
    "ṃ": "m", "ḥ": "h", "ṁ": "m", "ē": "e", "ō": "o",
}
# Applied after folding; order matters. These merge common Hinglish/English spellings.
LOOSE_RULES = (
    ("w", "v"),
    ("chh", "c"),
    ("ch", "c"),
    ("sh", "s"),
    ("ee", "i"),
    ("ii", "i"),
    ("oo", "u"),
    ("uu", "u"),
    ("aa", "a"),
)


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text or "")


def detect_scripts(text: str) -> set[str]:
    scripts = set()
    if DEVANAGARI_RE.search(text):
        scripts.add("Deva")
    if IAST_DIACRITIC_RE.search(text):
        scripts.add("IAST")
    elif LATIN_RE.search(text):
        scripts.add("Latn")
    return scripts


def term_script(text: str) -> str:
    """One label per term: Deva, IAST, Latn (with non-IAST accents) or ASCII-fold."""
    if DEVANAGARI_RE.search(text):
        return "Deva"
    if IAST_DIACRITIC_RE.search(text):
        return "IAST"
    if text.isascii():
        return "ASCII-fold"
    return "Latn"


def deva_to_iast(text: str) -> str:
    return nfc(sanscript.transliterate(nfc(text), sanscript.DEVANAGARI, sanscript.IAST))


def iast_to_deva(text: str) -> str:
    return nfc(sanscript.transliterate(nfc(text), sanscript.IAST, sanscript.DEVANAGARI))


def ascii_fold(text: str) -> str:
    """IAST/Latin → lowercase ASCII using the common romanisation; Devanagari is transliterated first."""
    value = nfc(text).casefold()
    if DEVANAGARI_RE.search(value):
        value = deva_to_iast(value).casefold()
    value = "".join(IAST_FOLD.get(character, character) for character in value)
    value = unicodedata.normalize("NFKD", value)
    return "".join(character for character in value if not unicodedata.combining(character))


def words(text: str) -> list[str]:
    return WORD_RE.findall(nfc(text))


@lru_cache(maxsize=8192)
def loose_key(text: str) -> str:
    """Spelling-insensitive key for one term.

    ``अश्वगन्धा``, ``aśvagandhā``, ``Ashwagandha`` and ``ashvagandha`` all map to
    ``asvagandh``. A word-final visarga ``h`` and a word-final ``a`` (schwa deletion in
    Hindi/Hinglish spellings like "dosh") are dropped. This key is only used for the
    "normalised" and "fuzzy" match tiers, never for display.
    """
    parts = []
    for word in words(ascii_fold(text)):
        value = re.sub(r"[^a-z0-9]", "", word)
        for old, new in LOOSE_RULES:
            value = value.replace(old, new)
        if len(value) > 3 and value.endswith("h") and value[-2] in "aeiou":
            value = value[:-1]
        if len(value) > 3 and value.endswith("a"):
            value = value[:-1]
        if value:
            parts.append(value)
    return " ".join(parts)


def edit_distance(left: str, right: str, limit: int) -> int:
    """Levenshtein distance, stopping early once it exceeds ``limit`` (returns limit + 1)."""
    if abs(len(left) - len(right)) > limit:
        return limit + 1
    previous = list(range(len(right) + 1))
    for i, a in enumerate(left, start=1):
        current = [i]
        best = i
        for j, b in enumerate(right, start=1):
            value = min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (a != b))
            current.append(value)
            best = min(best, value)
        if best > limit:
            return limit + 1
        previous = current
    return previous[-1]


def forms(text: str) -> dict[str, str]:
    """All normalised forms the UI can show for a query or term."""
    value = nfc(text)
    result = {"nfc": value, "casefold": value.casefold(), "ascii_fold": ascii_fold(value), "loose": loose_key(value)}
    if DEVANAGARI_RE.search(value):
        result["iast"] = deva_to_iast(value)
    elif IAST_DIACRITIC_RE.search(value):
        result["devanagari"] = iast_to_deva(value)
    return result
