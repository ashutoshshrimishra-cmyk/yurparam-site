"""Parser for owner-supplied keyword-mapping text (Ayurveda term → research keywords).

Format (sections start with ``## PART1 <GROUP>``, ``## PART2``, ``## PART3``):

    PART1:  STATUS | name[ / name…] | gloss | keyword; keyword; …     STATUS O = original row, A = added (*)
    PART2:  topic | variants and chapter pointers (;) | spelling variants (;)
    PART3:  LABEL | term | note                                       LABEL P = partial, D = direct

Rules (from the owner): names are split on " / " only (two names, one keyword list);
keywords are split on ";" only, never on "/" or "and"; text is kept as given for display;
the search form of a keyword is the part before a bracket. Pure functions, no data here.
"""

from __future__ import annotations

import re
from typing import Any, Iterable, Mapping

LABEL_CODES = {"P": "partial", "D": "direct"}
STATUS_CODES = {"O": "original", "A": "added"}


class KeywordFormatError(ValueError):
    pass


def search_form(keyword: str) -> str:
    """Part before the first bracket: "headache (e.g., migraine)" → "headache"."""
    return re.split(r"\s*\(", keyword, maxsplit=1)[0].strip()


def split_names(field: str) -> list[str]:
    return [name.strip() for name in field.split(" / ") if name.strip()]


def split_list(field: str) -> list[str]:
    return [item.strip() for item in field.split(";") if item.strip()]


def parse(text: str) -> dict[str, Any]:
    part1: list[dict[str, Any]] = []
    part2: list[dict[str, Any]] = []
    part3: list[dict[str, Any]] = []
    section, group = None, None
    for number, raw in enumerate((text or "").splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        if line.startswith("##"):
            header = line.lstrip("#").strip()
            match = re.match(r"PART([123])\b\s*(.*)", header, re.IGNORECASE)
            if not match:
                raise KeywordFormatError(f"line {number}: unknown section {header!r}")
            section = match.group(1)
            group = match.group(2).split("(")[0].strip().title() or None
            continue
        fields = [f.strip() for f in line.split("|")]
        if section == "1":
            if len(fields) != 4 or fields[0] not in STATUS_CODES:
                raise KeywordFormatError(f"line {number}: PART1 needs STATUS | names | gloss | keywords")
            names, keywords = split_names(fields[1]), split_list(fields[3])
            if not names or not keywords:
                raise KeywordFormatError(f"line {number}: names and keywords are required")
            part1.append({"line": number, "group": group, "row_status": STATUS_CODES[fields[0]], "names": names,
                          "label_text": fields[1], "gloss": fields[2] or None, "keywords": keywords})
        elif section == "2":
            if len(fields) != 3:
                raise KeywordFormatError(f"line {number}: PART2 needs topic | pointers | spellings")
            part2.append({"line": number, "topic": fields[0], "pointers": split_list(fields[1]),
                          "spellings": [split_names(item) for item in split_list(fields[2])]})
        elif section == "3":
            if len(fields) != 3 or fields[0] not in LABEL_CODES:
                raise KeywordFormatError(f"line {number}: PART3 needs P|D | term | note")
            part3.append({"line": number, "label": LABEL_CODES[fields[0]], "term": fields[1], "note": fields[2]})
        else:
            raise KeywordFormatError(f"line {number}: data before any section header")
    return {"part1": part1, "part2": part2, "part3": part3}


SPELLING_RULES = (
    "t/th: every single 't' not followed by 'h' becomes 'th' (Muhurta → Muhurtha), and every 'th' becomes 't'; "
    "a doubled 'tt' is left as it is",
    "hyphen/space: words joined by spaces are also joined by hyphens, and hyphens are also written as spaces",
)


def _aspirate(text: str) -> str:
    return re.sub(r"(?<![tT])([tT])(?![tThH])", r"\1h", text)


def _deaspirate(text: str) -> str:
    return re.sub(r"([tT])[hH]", r"\1", text)


def spelling_variants(name: str) -> list[str]:
    """Transliteration variants of an Ayurveda term by the fixed SPELLING_RULES (original excluded).

    The same rules apply to every term; they are not chosen per paper or per topic.
    """
    forms = [name, _aspirate(name), _deaspirate(name)]
    out: list[str] = []
    for form in forms:
        out += [form, re.sub(r"\s+", "-", form), re.sub(r"\s*-\s*", " ", form)]
    seen = {name.casefold()}
    variants = []
    for item in out:
        if item.casefold() not in seen:
            seen.add(item.casefold())
            variants.append(item)
    return variants


def canonical(name: str, aliases: Mapping[str, str]) -> str:
    return aliases.get(name, name)


def pairs(part1: Iterable[Mapping[str, Any]], aliases: Mapping[str, str] | None = None) -> list[dict[str, Any]]:
    """One (name, keyword) pair per name in a row, deduplicated case-insensitively."""
    aliases = dict(aliases or {})
    seen: set[tuple[str, str]] = set()
    out = []
    for row in part1:
        concept = canonical(row["names"][0], aliases)
        for name in row["names"]:
            for keyword in row["keywords"]:
                key = (name.casefold(), keyword.casefold())
                if key in seen:
                    continue
                seen.add(key)
                out.append({"name": name, "keyword": keyword, "search_form": search_form(keyword), "concept": concept,
                            "group": row["group"], "row_status": row["row_status"], "label_text": row["label_text"],
                            "gloss": row["gloss"], "line": row["line"]})
    return out
