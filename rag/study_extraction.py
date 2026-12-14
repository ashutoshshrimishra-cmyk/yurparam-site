"""Study extraction (M6): population, design, intervention/exposure, comparator, outcomes,
results, limitations — from Europe PMC metadata and rules over the abstract.

Every field is ``{"status": "stated" | "not_stated", "value", "span", "method"}``:

* ``span`` is ``{"text", "start", "end", "source"}``. For ``source == "abstract"``,
  ``abstract[start:end] == text`` always holds (tested). The only other source is
  ``"metadata"`` (design from the Europe PMC publication type, via ``evidence.py``).
* No supporting span → ``"not_stated"`` with ``value: None``. Nothing is inferred.
* A model is optional (``model(field, abstract) -> {"value", "span_text"}``). Its proposal is
  kept only if ``span_text`` occurs verbatim in the abstract; it is marked
  ``method: "model_proposal"`` and never overrides a rule result.

Rules are lists of patterns in ``study_extraction_config.json``. They are deliberately
narrow: missing a field is reported as "not stated", which is safer than a wrong value.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

import evidence as ev
from claim_check import number_words_to_digits

DEFAULT_CONFIG = Path(__file__).with_name("study_extraction_config.json")
FIELDS = ("population", "design", "exposure_intervention", "comparator", "outcomes", "results", "limitations")
SENTENCE_RE = re.compile(r"[^.!?।]+(?:[.!?।]+|$)")
ModelFn = Callable[[str, str], Mapping[str, Any] | None]


def load_config(path: Path = DEFAULT_CONFIG) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


INITIAL_END_RE = re.compile(r"(?:^|\s)(?:[A-Z]|et al|e\.g|i\.e|vs|approx|Fig|No)\.$")


def sentences_with_offsets(text: str) -> list[tuple[int, int, str]]:
    """Sentences with exact offsets; a full stop after an initial ("W. somnifera") does not split."""
    text = text or ""
    out: list[tuple[int, int, str]] = []
    for match in SENTENCE_RE.finditer(text):
        raw = match.group(0)
        stripped = raw.strip()
        if not stripped:
            continue
        start = match.start() + (len(raw) - len(raw.lstrip()))
        end = start + len(stripped)
        if out and INITIAL_END_RE.search(out[-1][2]):
            first = out[-1][0]
            out[-1] = (first, end, text[first:end])
        else:
            out.append((start, end, stripped))
    return out


def not_stated() -> dict[str, Any]:
    return {"status": "not_stated", "value": None, "span": None, "method": None}


def from_abstract(abstract: str, start: int, end: int, value: Any, method: str) -> dict[str, Any]:
    text = abstract[start:end]
    return {"status": "stated", "value": value, "span": {"text": text, "start": start, "end": end, "source": "abstract"}, "method": method}


def _first_match(abstract: str, patterns: Sequence[str], group: str | int = 0,
                 sentence_filter: Callable[[str], bool] | None = None) -> tuple[int, int, str, re.Match[str]] | None:
    """First (sentence_start, sentence_end, value, match) over sentences in order."""
    compiled = [re.compile(p, re.IGNORECASE) for p in patterns]
    for start, end, sentence in sentences_with_offsets(abstract):
        if sentence_filter and not sentence_filter(sentence):
            continue
        for pattern in compiled:
            match = pattern.search(sentence)
            if match:
                try:
                    value = match.group(group)
                except IndexError:
                    value = match.group(0)
                return start, end, (value or match.group(0)).strip(" ,;:"), match
    return None


def extract_design(citation: Mapping[str, Any], abstract: str, config: Mapping[str, Any]) -> dict[str, Any]:
    evidence = ev.classify_modern(citation, ev.load_evidence_config())
    if evidence["study_type"] != "design_not_stated":
        values = evidence["basis"]["values"]
        text = "; ".join(values)
        return {"status": "stated", "value": evidence["study_type"],
                "span": {"text": text, "start": None, "end": None, "source": "metadata", "field": "citation.publication_type"},
                "method": "metadata"}
    hit = _first_match(abstract, config["design_patterns"])
    if hit:
        start, end, value, _ = hit
        return from_abstract(abstract, start, end, value.casefold(), "rule")
    return not_stated()


def extract_population(abstract: str, config: Mapping[str, Any]) -> dict[str, Any]:
    folded = number_words_to_digits(abstract)
    same_length = len(folded) == len(abstract)
    for start, end, sentence in sentences_with_offsets(abstract):
        probe = folded[start:end] if same_length else number_words_to_digits(sentence)
        for pattern in config["population_patterns"]:
            match = re.search(pattern, probe, re.IGNORECASE)
            if match:
                number = next((g for g in match.groups() if g and g.isdigit()), None)
                unit = next((g for g in match.groups() if g and not g.isdigit()), None)
                group = re.search(config["population_group_pattern"], probe, re.IGNORECASE)
                value = {"n": int(number) if number else None, "unit": unit.casefold() if unit else None,
                         "description": match.group(0).strip(), "group": group.group(0).casefold() if group else None}
                return from_abstract(abstract, start, end, value, "rule")
    hit = _first_match(abstract, [config["population_group_pattern"]])
    if hit:
        start, end, value, _ = hit
        return from_abstract(abstract, start, end, {"n": None, "description": value, "group": value.casefold()}, "rule")
    return not_stated()


def extract_by_patterns(abstract: str, patterns: Sequence[str], method: str = "rule", group: int = 1,
                        sentence_filter: Callable[[str], bool] | None = None) -> dict[str, Any]:
    hit = _first_match(abstract, patterns, group, sentence_filter)
    if not hit:
        return not_stated()
    start, end, value, _ = hit
    return from_abstract(abstract, start, end, value, method)


def extract_results(abstract: str, config: Mapping[str, Any]) -> dict[str, Any]:
    result = re.compile(config["results"]["result_pattern"], re.IGNORECASE)
    skip = re.compile(config["results"]["skip_pattern"], re.IGNORECASE)
    spans = []
    for start, end, sentence in sentences_with_offsets(abstract):
        if result.search(sentence) and not skip.search(sentence):
            spans.append({"text": abstract[start:end], "start": start, "end": end, "source": "abstract"})
        if len(spans) >= int(config["results"]["max_sentences"]):
            break
    if not spans:
        return not_stated()
    return {"status": "stated", "value": [s["text"] for s in spans], "span": spans[0], "spans": spans, "method": "rule"}


def accept_model_proposal(field: str, abstract: str, proposal: Mapping[str, Any] | None) -> dict[str, Any]:
    if not proposal or not proposal.get("span_text"):
        return not_stated()
    span_text = str(proposal["span_text"]).strip()
    start = abstract.find(span_text)
    if start < 0:
        return {**not_stated(), "rejected_model_proposal": "span not found verbatim in the abstract"}
    return from_abstract(abstract, start, start + len(span_text), proposal.get("value") or span_text, "model_proposal")


def extract_study(record: Mapping[str, Any], config: Mapping[str, Any] | None = None, model: ModelFn | None = None) -> dict[str, Any]:
    """``record``: a modern card or chunk with ``citation`` and ``text`` (the abstract or passage)."""
    config = config or load_config()
    citation = record.get("citation") or {}
    abstract = str(record.get("text") or "")
    patterns = config["patterns"]
    fields = {
        "population": extract_population(abstract, config),  # for reviews, n counts included studies (unit)
        "design": extract_design(citation, abstract, config),
        "exposure_intervention": extract_by_patterns(abstract, patterns["exposure_intervention"]),
        "comparator": extract_by_patterns(abstract, patterns["comparator"]),
        "outcomes": extract_by_patterns(abstract, patterns["outcomes"]),
        "results": extract_results(abstract, config),
        "limitations": extract_by_patterns(abstract, patterns["limitations"], group=0),
    }
    if model is not None:
        for name in FIELDS:
            if fields[name]["status"] == "not_stated":
                proposal = accept_model_proposal(name, abstract, model(name, abstract))
                if proposal["status"] == "stated" or "rejected_model_proposal" in proposal:
                    fields[name] = proposal
    evidence = ev.classify_modern(citation, ev.load_evidence_config())
    dose = re.compile(config["dose_pattern"], re.IGNORECASE)
    for name in FIELDS:
        span = fields[name].get("span") or {}
        if fields[name]["status"] == "stated" and span.get("source") == "abstract" and dose.search(str(fields[name]["value"])):
            # A study's protocol dose, quoted from the abstract. Not advice; the UI must not present it as a recommendation.
            fields[name]["flags"] = ["study_protocol_dose_not_advice"]
    return {
        "study_id": record.get("record_id") or record.get("chunk_id"),
        "pmid": citation.get("pmid"),
        "doi": citation.get("doi"),
        "title": citation.get("title") or record.get("title"),
        "abstract_only": "abstract_only" in evidence["flags"],
        "fields": fields,
        "stated_fields": [name for name in FIELDS if fields[name]["status"] == "stated"],
        "extracted_by": "rules and Europe PMC metadata" + (" + model proposals (verbatim spans only)" if model else ""),
    }
