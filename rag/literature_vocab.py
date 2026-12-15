"""Search vocabulary and query plan for the live literature search.

Where the words come from:

* ``literature_concepts.json``: public-safe starter vocabulary. Engineer proposals, status
  ``proposed``, not reviewed by an expert.
* The owner keyword mapping (``keyword_mapping.parse``), only when the caller passes its text
  explicitly. That file is OWNER-PROVIDED and local only (D-78): the public Space never loads it
  unless the owner sets ``ANVESHA_KEYWORD_MAPPING`` on purpose.

Query shape follows D-75 (fixed before results, identical for every topic): Ayurveda names, or
research keywords together with an Ayurveda guard word, with the general spelling rules of D-80.
Each query is a list of OR-groups that are ANDed. D-75's single query ``names OR (keywords AND
guard)`` is run as two queries so that the report can say how many records each part found.

Pure functions. No network, no model.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import keyword_mapping as km
import text_normalize as tn

CONCEPTS_PATH = Path(__file__).with_name("literature_concepts.json")
LABELS = ("direct", "partial")


@dataclass(frozen=True)
class Concept:
    key: str
    names: tuple[str, ...]
    gloss: str | None
    keywords: tuple[str, ...]            # search forms (text before a bracket, D-75)
    contemporary_terms: tuple[str, ...]  # modern-medicine terms for the same area
    formulations: tuple[str, ...]
    source: str                          # builtin_starter | owner_keyword_mapping
    status: str                          # proposed (starter) | original | added (owner rows)
    label: str | None                    # proposed mapping label: direct | partial
    label_note: str | None


# ---- D-75 helpers (same behaviour as tools/demo_fetch.py; a test keeps them equal) --------------


def search_terms(keyword: str) -> list[str]:
    """Text before a bracket, plus a bracketed ALL-CAPS abbreviation or an 'e.g.' example."""
    out = [km.search_form(keyword)]
    inner = re.search(r"\(([^)]*)\)", keyword)
    if inner:
        text = inner.group(1).strip()
        if re.fullmatch(r"[A-Z][A-Z0-9-]{1,9}", text):
            out.append(text)
        example = re.match(r"e\.g\.,?\s*(.+)", text)
        if example:
            out.append(example.group(1).strip())
    return [term for term in dict.fromkeys(out) if term]


def with_spellings(names: Iterable[str]) -> list[str]:
    """Each name plus its variants by the general rules in ``keyword_mapping.SPELLING_RULES`` (D-80)."""
    return list(dict.fromkeys(form for name in names for form in [name, *km.spelling_variants(name)]))


def clean_term(term: str) -> str:
    """No quotes or commas inside a term: they would break query syntax (OpenAlex filters split on commas)."""
    return " ".join(term.replace('"', " ").replace(",", " ").split())


def _key_in(text_key: str, phrase_key: str) -> bool:
    return bool(phrase_key) and f" {phrase_key} " in f" {text_key} "


# ---- vocabulary -----------------------------------------------------------------------------------


class Vocabulary:
    def __init__(self, concepts: Sequence[Concept], source: str, caveats: Mapping[str, str] | None = None) -> None:
        self.concepts = list(concepts)
        self.source = source
        self.caveats = dict(caveats or {})

    @classmethod
    def builtin(cls, path: Path = CONCEPTS_PATH) -> "Vocabulary":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        concepts = []
        for item in data["concepts"]:
            label = item.get("label") if item.get("label") in LABELS else None
            concepts.append(Concept(
                key=item["key"], names=tuple(item["names"]), gloss=item.get("gloss"),
                keywords=tuple(term for kw in item.get("keywords") or [] for term in search_terms(kw)),
                contemporary_terms=tuple(item.get("contemporary_terms") or []),
                formulations=tuple(item.get("formulations") or []),
                source="builtin_starter", status="proposed", label=label,
                label_note=(data.get("caveat_wording") or {}).get(label or ""),
            ))
        return cls(concepts, "builtin_starter", data.get("caveat_wording"))

    @classmethod
    def from_keyword_mapping(cls, text: str, builtin: "Vocabulary | None" = None) -> "Vocabulary":
        """Owner mapping rows (PART1) with the PART3 label and note; the starter adds modern terms and formulations."""
        parsed = km.parse(text)
        labels = {tn.loose_key(row["term"]): row for row in parsed["part3"]}
        starter = {tn.loose_key(name): concept for concept in (builtin.concepts if builtin else []) for name in concept.names}
        concepts = []
        for row in parsed["part1"]:
            names = tuple(row["names"])
            extra = next((starter[tn.loose_key(name)] for name in names if tn.loose_key(name) in starter), None)
            part3 = next((labels[tn.loose_key(name)] for name in names if tn.loose_key(name) in labels), None)
            concepts.append(Concept(
                key=names[0], names=names, gloss=row.get("gloss"),
                keywords=tuple(dict.fromkeys(term for kw in row["keywords"] for term in search_terms(kw))),
                contemporary_terms=extra.contemporary_terms if extra else (),
                formulations=extra.formulations if extra else (),
                source="owner_keyword_mapping", status=row["row_status"],
                label=part3["label"] if part3 else None, label_note=part3["note"] if part3 else None,
            ))
        return cls(concepts, "owner_keyword_mapping", builtin.caveats if builtin else None)

    def match(self, question: str) -> list[Concept]:
        """Concepts whose name (or a general spelling variant of it) occurs as whole words in the question."""
        question_key = tn.loose_key(question)
        found = []
        for concept in self.concepts:
            forms = with_spellings(concept.names)
            if any(_key_in(question_key, tn.loose_key(form)) for form in forms):
                found.append(concept)
        return found


# ---- query plan ------------------------------------------------------------------------------------


def context_terms(question: str, concepts: Sequence[Concept], stopwords: Iterable[str]) -> list[str]:
    """Content words of the question that are not part of a matched Ayurveda name or a stop word."""
    name_words = {tn.loose_key(word) for concept in concepts for name in with_spellings(concept.names) for word in name.split()}
    stop = {tn.loose_key(word) for word in stopwords}
    out: list[str] = []
    for word in tn.words(question):
        key = tn.loose_key(word)
        if len(key) < 3 or key in stop or key in name_words:
            continue
        cleaned = clean_term(word)
        if cleaned and cleaned.casefold() not in {item.casefold() for item in out}:
            out.append(cleaned)
    return out


def _terms(role: str, items: Iterable[str], status: str, source: str, group: str) -> list[dict[str, Any]]:
    return [{"text": text, "role": role, "status": status, "source": source, "group": group}
            for text in dict.fromkeys(clean_term(item) for item in items) if text]


def lexicon_terms(expansions: Iterable[Mapping[str, Any]]) -> list[dict[str, str]]:
    """Lexicon expansions safe to use as search words: exact or normalised matches only.

    A fuzzy match ("Brahma" for "Brahmi") is "possibly related" and is never searched; automatic
    transliterations are for the classical index, not for journals. Status stays visible.
    """
    out = []
    for item in expansions or []:
        if item.get("status") not in ("approved", "proposed") or item.get("match_type") not in ("exact", "normalised"):
            continue
        text = clean_term(str(item.get("expansion") or ""))
        if text:
            out.append({"text": text, "status": str(item.get("status")), "source": str(item.get("source_name") or "lexicon")})
    return list({item["text"].casefold(): item for item in out}.values())


def build_plan(question: str, vocabulary: Vocabulary, stopwords: Iterable[str], guard_words: Sequence[str],
               expansions: Iterable[Mapping[str, Any]] = ()) -> dict[str, Any]:
    """The words and queries that will be searched, with provenance. Same rules for every topic."""
    concepts = vocabulary.match(question)
    context = context_terms(question, concepts, stopwords)
    guard = [clean_term(word) for word in guard_words]
    terms: list[dict[str, Any]] = []
    queries: list[dict[str, Any]] = []

    def add(qid: str, role: str, label: str, groups: list[list[str]], capped: bool = False) -> None:
        groups = [[clean_term(t) for t in group if clean_term(t)] for group in groups]
        if all(groups):
            queries.append({"id": qid, "role": role, "label": label, "groups": groups, "capped": capped})

    if concepts:
        names, keywords, formulations, modern = [], [], [], []
        for concept in concepts:
            status, source = concept.status, concept.source
            terms += _terms("ayurvedic_name", concept.names, status, source, concept.key)
            variants = [v for n in concept.names for v in km.spelling_variants(n)]
            terms += _terms("spelling_variant", variants, "general rule (D-80)", "keyword_mapping.SPELLING_RULES", concept.key)
            terms += _terms("research_keyword", concept.keywords, status, source, concept.key)
            terms += _terms("formulation", concept.formulations, "proposed", "builtin_starter", concept.key)
            terms += _terms("contemporary", concept.contemporary_terms, "proposed", "builtin_starter", concept.key)
            names += with_spellings(concept.names)
            keywords += list(concept.keywords)
            formulations += with_spellings(concept.formulations)
            modern += list(concept.contemporary_terms)
        add("q_names", "ayurvedic_name", "Ayurveda names", [names])
        if context:
            add("q_names_context", "ayurvedic_name", "Ayurveda names with the question's topic", [names, context])
        add("q_keywords", "research_keyword", "Research keywords with an Ayurveda guard word", [keywords, guard])
        add("q_formulations", "formulation", "Named formulations", [formulations])
        add("q_contemporary", "contemporary", "Contemporary terms", [modern] + ([context] if context else []), capped=True)
        kind = "concept"
    else:
        # No vocabulary entry: the question's own content words, with and without the Ayurveda guard word.
        terms += _terms("free_text", context, "from the question", "question", "question")
        if context:
            add("q_text_guard", "free_text", "Question words with an Ayurveda guard word", [[" ".join(context)], guard])
            add("q_text", "free_text", "Question words", [[" ".join(context)]], capped=True)
        kind = "free_text"
    lexical = lexicon_terms(expansions)
    if lexical:
        terms += [{"text": item["text"], "role": "lexicon_expansion", "status": item["status"], "source": item["source"],
                   "group": "lexicon"} for item in lexical]
        add("q_lexicon", "lexicon_expansion", "Lexicon expansions (plant and term names)", [[item["text"] for item in lexical]], capped=True)
    for guard_word in guard:
        terms.append({"text": guard_word, "role": "guard", "status": "fixed rule (D-75)", "source": "config", "group": "guard"})
    return {
        "kind": kind,
        "concepts": [{"key": c.key, "source": c.source, "status": c.status, "label": c.label, "label_note": c.label_note,
                      "gloss": c.gloss} for c in concepts],
        "context_terms": context,
        "terms": terms,
        "queries": queries,
        "vocabulary": vocabulary.source,
    }


# ---- renderers: one query object -> the syntax of each database ----------------------------------


def _or(terms: Sequence[str], template: str) -> str:
    return "(" + " OR ".join(template.format(t=term) for term in terms) + ")"


def to_europepmc(query: Mapping[str, Any]) -> str:
    return " AND ".join("TITLE_ABS:" + _or(group, '"{t}"') for group in query["groups"])


def to_pubmed(query: Mapping[str, Any]) -> str:
    return " AND ".join(_or(group, '"{t}"[tiab]') for group in query["groups"])


def to_openalex(query: Mapping[str, Any]) -> str:
    return " AND ".join(_or(group, '"{t}"') for group in query["groups"])


def to_crossref(query: Mapping[str, Any], limit: int = 2) -> list[str]:
    """Crossref has no Boolean search: one plain query per leading name, topic words appended."""
    first, rest = query["groups"][0], query["groups"][1:]
    tail = " ".join(group[0] for group in rest)
    return [f"{term} {tail}".strip() for term in first[:limit]]
