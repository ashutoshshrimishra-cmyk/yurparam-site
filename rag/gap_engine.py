"""Evidence matrix and research-gap engine (M7).

The matrix has one row per shown modern study (from ``study_extraction``) and one per verified
classical reference. Gap rules run on the matrix; each fired rule gives

    {category, rule_id, statement, evidence_ids, coverage, status: "candidate", expert}

* Six categories: conceptual_operational, population, intervention_exposure, outcome,
  methodological, conflicting_evidence.
* ``statement`` is a fixed template from ``gap_engine_config.json``; nothing is generated.
* ``coverage`` says what was searched: databases, query, date, number screened / included.
  A gap is only as good as the search behind it, so it is always reported with it.
* ``status`` is ``"candidate"``. Only ``apply_expert_flags`` with a reviewer and date can set
  ``"expert_confirmed"`` or ``"expert_rejected"``. Nothing here is ever "verified".

The fixed gap sentences in ``research_api`` remain as the fallback text.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import evidence_tiers as et

DEFAULT_CONFIG = Path(__file__).with_name("gap_engine_config.json")
CATEGORIES = ("conceptual_operational", "population", "intervention_exposure", "outcome", "methodological", "conflicting_evidence")


def load_config(path: Path = DEFAULT_CONFIG) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _value(study: Mapping[str, Any], field: str) -> Any:
    item = (study.get("fields") or {}).get(field) or {}
    return item.get("value") if item.get("status") == "stated" else None


def result_direction(results: Sequence[str] | None, config: Mapping[str, Any]) -> str:
    if not results:
        return "not_stated"
    text = " ".join(results)
    has_null = re.search(config["direction"]["null"], text, re.IGNORECASE)
    without_null = re.sub(config["direction"]["null"], " ", text, flags=re.IGNORECASE)
    has_effect = re.search(config["direction"]["effect"], without_null, re.IGNORECASE)
    if has_null and has_effect:
        return "unclear"
    if has_null:
        return "null"
    if has_effect:
        return "effect"
    return "unclear"


def evidence_matrix(studies: Sequence[Mapping[str, Any]], classical_refs: Sequence[Mapping[str, Any]],
                    config: Mapping[str, Any] | None = None) -> dict[str, Any]:
    config = config or load_config()
    rows = []
    for number, study in enumerate(studies, start=1):
        population = _value(study, "population") or {}
        rows.append({
            "evidence_id": study.get("evidence_id") or f"S{study.get('number', number)}",
            "study_id": study.get("study_id"),
            "pmid": study.get("pmid"),
            "design": _value(study, "design"),
            "population_n": population.get("n") if isinstance(population, Mapping) else None,
            "population_unit": population.get("unit") if isinstance(population, Mapping) else None,
            "population_group": population.get("group") if isinstance(population, Mapping) else None,
            "exposure_intervention": _value(study, "exposure_intervention"),
            "comparator": _value(study, "comparator"),
            "outcomes": _value(study, "outcomes"),
            "result_direction": result_direction(_value(study, "results"), config),
            "abstract_only": bool(study.get("abstract_only")),
            "stated_fields": list(study.get("stated_fields") or []),
        })
    classical = [{"evidence_id": f"C{i}", "work": ref.get("work"), "reference": ref.get("reference")}
                 for i, ref in enumerate(classical_refs, start=1)]
    return {"studies": rows, "classical": classical, "built_by": "rules over extracted fields; no model"}


def run_rules(question: str, matrix: Mapping[str, Any], coverage: Mapping[str, Any],
              config: Mapping[str, Any] | None = None, tier_config: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    config = config or load_config()
    rules = config["rules"]
    studies = list(matrix["studies"])
    classical = list(matrix["classical"])
    ids = [row["evidence_id"] for row in studies]
    out: list[dict[str, Any]] = []

    def fire(rule_id: str, evidence_ids: Iterable[str]) -> None:
        rule = rules[rule_id]
        out.append({
            "category": rule["category"], "rule_id": rule_id, "statement": rule["statement"],
            "evidence_ids": sorted(set(evidence_ids)), "coverage": dict(coverage), "status": "candidate", "expert": None,
        })

    terms = et.question_terms(question, tier_config)
    animal = set(config["animal_or_in_vitro_groups"])
    surrogate = re.compile(config["surrogate_outcome_pattern"], re.IGNORECASE)
    strong = set(config["strong_designs"])
    small_n = int(config["small_n"])

    def mentions_terms(row: Mapping[str, Any]) -> bool:
        text = " ".join(str(row.get(k) or "") for k in ("exposure_intervention", "outcomes", "population_group"))
        return bool(terms) and et.coverage(" ".join(terms), text, tier_config) > 0

    if classical and studies and not any(mentions_terms(row) for row in studies):
        fire("CO-1", [c["evidence_id"] for c in classical] + ids)
    if studies and not classical and not coverage.get("classical_withheld"):
        fire("CO-2", ids)
    if not studies:
        return out
    if all(row["population_group"] is None and row["population_n"] is None for row in studies):
        fire("POP-1", ids)
    stated_groups = [row for row in studies if row["population_group"]]
    if stated_groups and all(row["population_group"] in animal for row in stated_groups):
        fire("POP-2", [row["evidence_id"] for row in stated_groups])
    with_intervention = [row for row in studies if row["exposure_intervention"]]
    if not with_intervention:
        fire("INT-1", ids)
    elif len(with_intervention) == 1 and len(studies) > 1:
        fire("INT-2", [row["evidence_id"] for row in with_intervention])
    with_outcomes = [row for row in studies if row["outcomes"]]
    if not with_outcomes:
        fire("OUT-1", ids)
    elif all(surrogate.search(str(row["outcomes"])) for row in with_outcomes):
        fire("OUT-2", [row["evidence_id"] for row in with_outcomes])
    if not any(row["design"] in strong for row in studies):
        fire("MET-1", ids)
    if all(row["abstract_only"] for row in studies):
        fire("MET-2", ids)
    if not any(row["comparator"] for row in studies):
        fire("MET-3", ids)
    sized = [row for row in studies if row["population_n"] and row["population_unit"] not in config["count_units_not_people"]]
    if sized and all(row["population_n"] < small_n for row in sized):
        fire("MET-4", [row["evidence_id"] for row in sized])
    effect = [row["evidence_id"] for row in studies if row["result_direction"] == "effect"]
    null = [row["evidence_id"] for row in studies if row["result_direction"] == "null"]
    if effect and null:
        fire("CON-1", effect + null)
    return out


def apply_expert_flags(gaps: Sequence[Mapping[str, Any]], reviews: Sequence[Mapping[str, Any]], question: str) -> list[dict[str, Any]]:
    """reviews: rows {question, rule_id, decision: confirmed|rejected, reviewer, date, note?}."""
    index = {}
    for review in reviews:
        if review.get("question") == question and review.get("reviewer") and review.get("date") \
                and review.get("decision") in ("confirmed", "rejected"):
            index[review["rule_id"]] = review
    out = []
    for gap in gaps:
        review = index.get(gap["rule_id"])
        if review:
            status = "expert_confirmed" if review["decision"] == "confirmed" else "expert_rejected"
            out.append({**gap, "status": status, "expert": {k: review.get(k) for k in ("reviewer", "date", "note")}})
        else:
            out.append(dict(gap))
    return out
