"""Evidence landscape, research-gap candidates, future directions and evidence confidence.

Built on the records that ``literature_search`` retrieved and judged relevant. Everything here is rules over those
records, so each statement can be traced to records the reader can open.

Hard rules (docs/ANVESHA_HANDOFF.md and the owner's brief):

* Nothing is inferred from an incomplete retrieval set. When the search coverage is not adequate, or too few core
  records exist, gaps, directions and opportunity cards are withheld; only the descriptive landscape is returned.
* "Not reported in the abstract" is an extraction limit and is listed apart from gaps.
* Absence of retrieved studies is never presented as proof that no research exists.
* A gap is a *candidate* based on retrieved records; a direction is a *potential* direction. Both are labelled as
  not established and not expert reviewed.
* Thresholds are uncalibrated (``literature_config.json``).
* The output carries metadata only: no abstract text.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

import text_normalize as tn
from literature_search import load_config

SCHEMA = "anvesha-gap-analysis/1.0"
CATEGORY_ORDER = (
    "conceptual_operational", "population", "intervention_exposure", "outcome", "methodological", "conflicting_evidence",
)
CORE_CATEGORIES = ("direct", "formulation")
SUPPORT_LIMIT = 10
GAP_CASE = re.IGNORECASE


def _text(record: Mapping[str, Any]) -> str:
    return f"{record.get('title') or ''} {record.get('abstract') or ''}"


def _matches(pattern: str, record: Mapping[str, Any]) -> bool:
    return re.search(pattern, _text(record), GAP_CASE) is not None


def _brief(record: Mapping[str, Any], note: str | None = None) -> dict[str, Any]:
    item = {k: record.get(k) for k in ("id", "title", "year", "journal", "doi", "pmid", "url")}
    item["sources"] = record.get("sources")
    if note:
        item["note"] = note
    return item


def topic_name(plan: Mapping[str, Any], question: str) -> str:
    """The words used inside the direction templates."""
    keys = [c["key"] for c in plan.get("concepts") or []]
    if not keys:
        return question.strip()
    name = " and ".join(keys)
    context = [c for c in plan.get("context_terms") or [] if c]
    return f"{name} ({', '.join(context)})" if context else name


def core_records(records: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """Records that are about the practice or formulation itself and match the topic words of the question."""
    return [r for r in records if r.get("context_match") and r.get("category") in CORE_CATEGORIES]


# ---- evidence confidence ----------------------------------------------------------------------------------


def confidence_for(records: Sequence[Mapping[str, Any]], coverage_adequate: bool, cfg: Mapping[str, Any]) -> dict[str, Any]:
    rules = cfg["confidence"]
    gaps = cfg["gaps"]
    designs = Counter(r.get("design") for r in records)
    synthesis = sum(designs[d] for d in gaps["synthesis_designs"])
    trials = sum(designs[d] for d in gaps["trial_designs"])
    human = sum(1 for r in records if r.get("population") == "human")
    if not coverage_adequate or len(records) < rules["min_records"]:
        level = "insufficient"
    elif synthesis >= rules["well_supported_synthesis"] or trials >= rules["well_supported_trials"]:
        level = "well_supported"
    elif trials >= rules["limited_trials"] or synthesis >= 1 or human >= rules["limited_human_records"]:
        level = "limited"
    else:
        level = "preliminary"
    reason = rules["reasons"][level].format(
        s=rules["well_supported_synthesis"], t=rules["well_supported_trials"], n=rules["min_records"], h=rules["limited_human_records"])
    return {
        "level": level, "label": rules["labels"][level], "reason": reason, "records": len(records), "trials": trials,
        "syntheses": synthesis, "human_records": human, "calibrated": False,
    }


# ---- evidence landscape ------------------------------------------------------------------------------------


def _share(count: int, total: int) -> float:
    return round(count / total, 3) if total else 0.0


def _counted(counter: Counter[str], labels: Mapping[str, str], total: int) -> list[dict[str, Any]]:
    return [{"id": key, "label": labels.get(key, key), "count": n, "share": _share(n, total)} for key, n in counter.most_common()]


def tag_counts(core: Sequence[Mapping[str, Any]], cfg: Mapping[str, Any]) -> dict[str, tuple[int, int]]:
    """(records mentioning, records assessed) for each outcome or regimen tag. Only records with an abstract are assessed."""
    g = cfg["gaps"]
    with_abstract = [r for r in core if r.get("abstract")]
    patterns = {"safety": g["safety_pattern"], "followup": g["followup_pattern"], "objective": g["objective_pattern"],
                "integrated": g["integrated_pattern"], "pediatric": g["pediatric_pattern"]}
    return {tag: (sum(1 for r in with_abstract if _matches(pattern, r)), len(with_abstract)) for tag, pattern in patterns.items()}


def landscape(records: Sequence[Mapping[str, Any]], core: Sequence[Mapping[str, Any]], cfg: Mapping[str, Any]) -> dict[str, Any]:
    g = cfg["gaps"]
    total = len(core)
    exclude = {m.casefold() for m in g["theme_exclude_mesh"]}
    mesh: Counter[str] = Counter()
    terms: Counter[str] = Counter()
    for r in core:
        mesh.update({m for m in r.get("mesh") or [] if m and m.casefold() not in exclude})
        terms.update({t for t in r.get("matched_terms") or [] if t})
    themes = [{"label": k, "count": n, "source": "MeSH heading"} for k, n in mesh.most_common(g["theme_top_n"])]
    themes += [{"label": k, "count": n, "source": "matched search term"} for k, n in terms.most_common(g["theme_top_n"])]
    years = Counter(r["year"] for r in core if r.get("year"))
    latest = max(years) if years else None
    databases: Counter[str] = Counter()
    for r in records:
        databases.update(r.get("sources") or [])
    tags = tag_counts(core, cfg)
    return {
        "records_relevant": len(records), "records_core": total,
        "by_category": dict(Counter(r["category"] for r in records)),
        "by_database": dict(databases.most_common()),
        "match_in": dict(Counter(r.get("match_in") for r in records)),
        "designs": _counted(Counter(r.get("design") for r in core), g["design_labels"], total),
        "populations": _counted(Counter(r.get("population") for r in core), g["population_labels"], total),
        "years": {
            "first": min(years) if years else None, "latest": latest,
            "histogram": [{"year": y, "count": years[y]} for y in sorted(years)],
            "last_n_years": g["recent_years"],
            "last_n_count": sum(n for y, n in years.items() if latest and y > latest - g["recent_years"]),
        },
        "themes": themes,
        "outcomes": [{"id": tag, "label": g["outcome_tag_labels"][tag], "count": n, "assessed": a, "share": _share(n, a)}
                     for tag, (n, a) in tags.items()],
        "note": "Counts describe the retrieved relevant records only, not all research on the topic.",
    }


# ---- gap rules -------------------------------------------------------------------------------------------------


def _result(rule: str, category: str, status: str, *, matching: int = 0, assessed: int = 0, threshold: float | None = None,
            supporting: Sequence[Mapping[str, Any]] = (), kind: str = "assessed", reason: str | None = None,
            detail: str | None = None, basis: str | None = None) -> dict[str, Any]:
    return {"rule": rule, "category": category, "status": status, "matching": matching, "assessed": assessed, "threshold": threshold,
            "supporting": list(supporting), "support_kind": kind, "reason": reason, "detail": detail, "basis": basis}


def _share_rule(rule: str, category: str, assessed: Sequence[Mapping[str, Any]], hits: Sequence[Mapping[str, Any]], threshold: float,
                minimum: int, unit: str, feature: str, *,
                supporting_when_low: Sequence[Mapping[str, Any]] | None = None) -> dict[str, Any]:
    """Candidate when the share of assessed records that show a feature is below ``threshold``."""
    if len(assessed) < minimum:
        return _result(rule, category, "not_assessable", matching=len(hits), assessed=len(assessed), threshold=threshold,
                       reason=f"Only {len(assessed)} {unit} carry this information; at least {minimum} are needed.")
    share = len(hits) / len(assessed)
    basis = (f"{len(hits)} of {len(assessed)} {unit} {feature} ({share:.0%}). "
             f"A candidate is raised below {threshold:.0%} (uncalibrated threshold).")
    if share < threshold:
        support = list(hits) if hits else list(supporting_when_low if supporting_when_low is not None else assessed)
        return _result(rule, category, "candidate", matching=len(hits), assessed=len(assessed), threshold=threshold,
                       supporting=support, kind="exhibiting" if hits else "assessed", basis=basis)
    return _result(rule, category, "checked_none", matching=len(hits), assessed=len(assessed), threshold=threshold, supporting=hits,
                   kind="exhibiting", basis=basis)


def evaluate_rules(records: Sequence[Mapping[str, Any]], core: Sequence[Mapping[str, Any]], plan: Mapping[str, Any],
                   cfg: Mapping[str, Any]) -> list[dict[str, Any]]:
    g = cfg["gaps"]
    minimum = g["min_determinable"]
    out: list[dict[str, Any]] = []
    with_abstract = [r for r in core if r.get("abstract")]
    human_abs = [r for r in with_abstract if r.get("population") == "human"]

    # conceptual / operational: the mapping between the classical practice and the modern terms is not a direct one
    labels = [c.get("label") for c in plan.get("concepts") or [] if c.get("label")]
    related = [r for r in records if r.get("category") == "related_contemporary"]
    if not labels:
        out.append(_result("concept_mapping_partial", "conceptual_operational", "not_assessable",
                           reason="This question matches no concept in the starter vocabulary, so no mapping label exists."))
    elif all(label == "direct" for label in labels):
        out.append(_result("concept_mapping_partial", "conceptual_operational", "checked_none", detail="Mapping label: direct."))
    elif len(related) < g["min_mapping_related"]:
        out.append(_result("concept_mapping_partial", "conceptual_operational", "not_assessable", assessed=len(related),
                           reason=f"Fewer than {g['min_mapping_related']} related contemporary records were retrieved."))
    else:
        label = next(label for label in labels if label != "direct")
        out.append(_result("concept_mapping_partial", "conceptual_operational", "candidate", matching=len(related), assessed=len(related),
                           supporting=related, kind="exhibiting",
                           basis=f"{len(related)} related contemporary records were retrieved; the mapping to the classical practice is "
                                 f"'{label}' (proposed; pending expert review).",
                           detail=f"Mapping label: {label} (proposed; pending expert review)."))

    # population
    determinable = [r for r in core if r.get("population") in ("human", "animal_or_lab")]
    humans = [r for r in determinable if r["population"] == "human"]
    animals = [r for r in determinable if r["population"] == "animal_or_lab"]
    if len(determinable) < minimum:
        out.append(_result("animal_dominant", "population", "not_assessable", assessed=len(determinable),
                           reason=f"Only {len(determinable)} core records state a population; at least {minimum} are needed."))
    elif len(humans) / len(determinable) < g["human_share_below"]:
        out.append(_result("animal_dominant", "population", "candidate", matching=len(humans), assessed=len(determinable),
                           threshold=g["human_share_below"], supporting=animals, kind="exhibiting",
                           basis=f"{len(humans)} of {len(determinable)} core records with a stated population are human studies "
                                 f"({len(humans) / len(determinable):.0%}). A candidate is raised below {g['human_share_below']:.0%} "
                                 "(uncalibrated threshold)."))
    else:
        out.append(_result("animal_dominant", "population", "checked_none", matching=len(humans), assessed=len(determinable),
                           threshold=g["human_share_below"],
                           basis=f"{len(humans)} of {len(determinable)} core records with a stated population are human studies."))
    pediatric = [r for r in human_abs if _matches(g["pediatric_pattern"], r)]
    out.append(_share_rule("pediatric_few", "population", human_abs, pediatric, g["pediatric_share_below"], minimum,
                           "human records with an abstract", "mention children or adolescents"))

    # intervention / exposure
    integrated = [r for r in with_abstract if _matches(g["integrated_pattern"], r)]
    out.append(_share_rule("integrated_few", "intervention_exposure", with_abstract, integrated, g["integrated_share_below"], minimum,
                           "core records with an abstract", "mention a combined or integrated regimen"))
    wanted = [t["text"] for t in plan["terms"] if t["role"] == "formulation"]
    if len(wanted) >= 2:
        seen = {tn.loose_key(h) for r in records for h in r.get("formulations") or []}
        missing = [w for w in wanted if tn.loose_key(w) not in seen]
        if missing:
            have = [r for r in records if r.get("category") == "formulation"]
            out.append(_result("formulations_unrecorded", "intervention_exposure", "candidate", matching=len(wanted) - len(missing),
                               assessed=len(wanted), supporting=have, kind="exhibiting",
                               basis=f"{len(wanted) - len(missing)} of {len(wanted)} formulations listed in the starter vocabulary "
                                     "have at least one retrieved record.",
                               detail="No record retrieved for: " + "; ".join(missing) + ". This is not proof that none exists."))
        else:
            out.append(_result("formulations_unrecorded", "intervention_exposure", "checked_none", matching=len(wanted), assessed=len(wanted),
                               basis=f"All {len(wanted)} formulations listed in the starter vocabulary have at least one retrieved record."))
    else:
        out.append(_result("formulations_unrecorded", "intervention_exposure", "not_assessable",
                           reason="The starter vocabulary lists fewer than two formulations for this question."))

    # outcome
    safety = [r for r in human_abs if _matches(g["safety_pattern"], r)]
    out.append(_share_rule("safety_few", "outcome", human_abs, safety, g["safety_share_below"], minimum, "human records with an abstract",
                           "mention safety or adverse effects"))
    follow = [r for r in human_abs if _matches(g["followup_pattern"], r)]
    out.append(_share_rule("followup_few", "outcome", human_abs, follow, g["followup_share_below"], minimum,
                           "human records with an abstract", "mention follow-up or long-term outcomes"))
    objective = [r for r in human_abs if _matches(g["objective_pattern"], r)]
    out.append(_share_rule("objective_few", "outcome", human_abs, objective, g["objective_share_below"], minimum,
                           "human records with an abstract", "mention objective or laboratory measures"))

    # methodological: only records whose study type is stated can be judged
    stated = [r for r in core if r.get("design") != "design_not_stated"]
    rcts = [r for r in stated if r["design"] == "rct"]
    others = [r for r in stated if r["design"] in ("clinical_trial", "observational", "case_report", "trial_protocol")]
    out.append(_share_rule("rct_few", "methodological", stated, rcts, g["rct_share_below"], minimum, "core records with a stated study type",
                           "are randomised controlled trials", supporting_when_low=others or stated))
    syntheses = [r for r in stated if r["design"] in g["synthesis_designs"]]
    if len(stated) < minimum:
        out.append(_result("no_synthesis", "methodological", "not_assessable", assessed=len(stated),
                           reason=f"Only {len(stated)} core records state a study type; at least {minimum} are needed."))
    elif not syntheses:
        out.append(_result("no_synthesis", "methodological", "candidate", matching=0, assessed=len(stated),
                           supporting=[r for r in stated if r["design"] == "review"] or stated, kind="assessed",
                           basis=f"0 of {len(stated)} core records with a stated study type are systematic reviews or meta-analyses.",
                           detail="No systematic review or meta-analysis was retrieved in the searched sources."))
    else:
        out.append(_result("no_synthesis", "methodological", "checked_none", matching=len(syntheses), assessed=len(stated),
                           supporting=syntheses, kind="exhibiting"))

    # conflicting evidence: wording only, so a candidate means "read these records", not "the studies disagree"
    trials = [r for r in with_abstract if r.get("design") in g["trial_designs"]]
    if len(trials) < minimum:
        out.append(_result("mixed_findings", "conflicting_evidence", "not_assessable", assessed=len(trials),
                           reason=f"Only {len(trials)} trial records have an abstract; at least {minimum} are needed."))
    else:
        null = [r for r in trials if re.search(g["result_null"], r["abstract"], GAP_CASE)]
        effect = [r for r in trials if re.search(g["result_effect"], r["abstract"], GAP_CASE) and r not in null]
        need = g["mixed_min_each"]
        if len(null) >= need and len(effect) >= need:
            support = [_brief(r, "improvement wording") for r in effect] + [_brief(r, "no-difference wording") for r in null]
            res = _result("mixed_findings", "conflicting_evidence", "candidate", matching=len(null), assessed=len(trials),
                          supporting=support, kind="exhibiting",
                          basis=f"{len(effect)} records use improvement wording and {len(null)} use no-difference wording, among "
                                f"{len(trials)} trial records with an abstract. Wording only; each record needs to be read.",
                          detail=None)
            res["preformatted"] = True
            out.append(res)
        else:
            out.append(_result("mixed_findings", "conflicting_evidence", "checked_none", matching=len(null), assessed=len(trials)))
    return out


# ---- assembling the output ---------------------------------------------------------------------------------------


def _gap_card(res: Mapping[str, Any], template: Mapping[str, Any], topic: str, cfg: Mapping[str, Any]) -> dict[str, Any]:
    g = cfg["gaps"]
    direction = {k: template[k].replace("{topic}", topic) for k in ("question", "design", "population", "outcomes")}
    support = list(res["supporting"])
    support_items = support if res.get("preformatted") else [_brief(r) for r in support]
    return {
        "id": res["rule"], "category": res["category"], "category_label": g["taxonomy"][res["category"]], "title": template["title"],
        "statement": template["statement"], "label": g["label_candidate"],
        "evidence": {
            "matching": res["matching"], "assessed": res["assessed"], "threshold": res["threshold"], "basis": res["basis"] or "",
            "detail": res["detail"], "support_kind": res["support_kind"], "supporting_count": len(support_items),
            "supporting": support_items[:SUPPORT_LIMIT],
            "support_note": ("Records that show this pattern." if res["support_kind"] == "exhibiting"
                             else "Records that were assessed. None of them shows the feature, or the feature is absent from the set."),
        },
        "rationale": template["rationale"],
        "direction": {**direction, "label": g["label_potential"]},
        "limits": "Based on the retrieved records only; thresholds are uncalibrated; not reviewed by an expert.",
    }


def reporting_notes(records: Sequence[Mapping[str, Any]], core: Sequence[Mapping[str, Any]], databases: Sequence[Mapping[str, Any]],
                    cfg: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Things that are missing from the record, not from the research. Never counted as gaps."""
    label = cfg["gaps"]["reporting_note_label"]
    notes: list[dict[str, Any]] = []
    total = len(core)
    if total:
        no_abs = sum(1 for r in core if not r.get("abstract"))
        no_design = sum(1 for r in core if r.get("design") == "design_not_stated")
        no_pop = sum(1 for r in core if r.get("population") == "not_determined")
        for key, count, text in (
            ("abstract", no_abs, "records have no abstract in the retrieved metadata"),
            ("study_type", no_design, "records do not state a study type"),
            ("population", no_pop, "records do not state a population"),
        ):
            if count:
                notes.append({"id": key, "label": label, "count": count, "of": total, "text": f"{count} of {total} core {text}."})
    for d in databases:
        if d["exhausted"] or not d["hits_reported"] or d["records_returned"] >= d["hits_reported"]:
            continue
        if d["source"] == "crossref":
            text = (f"{d['name']}: {d['records_returned']} records were read for {d['queries']} queries. Crossref ranks by similarity, "
                    "so its total hit count is not meaningful.")
        else:
            text = (f"{d['name']}: {d['records_returned']} records were read for {d['queries']} queries "
                    f"({d['hits_reported']} hits were reported in total; the same record can be a hit for several queries).")
        notes.append({"id": f"depth_{d['source']}", "label": "Retrieval depth", "count": d["records_returned"], "of": d["hits_reported"],
                      "text": text})
    return notes


def workflow_states(snapshot: Mapping[str, Any], enabled: bool, cfg: Mapping[str, Any]) -> list[dict[str, Any]]:
    pending = snapshot["pending"]
    counts = snapshot["counts"]
    plan = snapshot["plan"]
    terms = len({t["text"].casefold() for t in plan["terms"] if t["role"] not in ("guard", "spelling_variant")})
    state = {
        "search": ("done", "Question analysed"),
        "expand": ("done" if terms > 1 else "current", f"{terms} search terms"),
        "retrieve": ("current" if pending else "done", f"{counts['retrieved']} records retrieved"),
        "filter": ("pending" if pending else "done", f"{counts['relevant']} relevant of {counts['unique']} unique"),
        "map": ("done" if counts["relevant"] else "pending", "Evidence landscape built from relevant records"),
        "gaps": ("done" if enabled else "blocked", "Candidate gaps from retrieved records" if enabled else "Withheld: coverage is not adequate"),
        "directions": ("done" if enabled else "blocked", "Potential directions" if enabled else "Withheld: coverage is not adequate"),
    }
    return [{"id": s["id"], "label": s["label"], "state": state[s["id"]][0], "detail": state[s["id"]][1]} for s in cfg["workflow"]]


def analyse(snapshot: Mapping[str, Any], cfg: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Gap analysis for one literature snapshot (the internal form, which still carries abstracts)."""
    cfg = cfg or load_config()
    g = cfg["gaps"]
    records = snapshot["records"]
    coverage = snapshot["coverage"]
    core = core_records(records)
    enabled = bool(coverage["gap_analysis_enabled"]) and len(core) >= g["min_core_records"]
    topic = topic_name(snapshot["plan"], snapshot["question"])
    withheld = None
    if not enabled:
        withheld = coverage["gap_withheld_note"] or (
            f"Research gap analysis is withheld: only {len(core)} core records were found; at least {g['min_core_records']} are needed. "
            "No gap is inferred from an incomplete set.")
    land = landscape(records, core, cfg)
    results = evaluate_rules(records, core, snapshot["plan"], cfg) if enabled else []
    cards = [_gap_card(r, cfg["directions"][r["rule"]], topic, cfg) for r in results if r["status"] == "candidate"]
    categories = []
    for cat in CATEGORY_ORDER:
        mine = [r for r in results if r["category"] == cat]
        if not enabled:
            status = "withheld"
        elif any(r["status"] == "candidate" for r in mine):
            status = "candidate"
        elif mine and all(r["status"] == "not_assessable" for r in mine):
            status = "not_assessable"
        else:
            status = "checked_none"
        categories.append({
            "id": cat, "label": g["taxonomy"][cat], "status": status, "status_text": g["status_text"][status],
            "gap_ids": [c["id"] for c in cards if c["category"] == cat],
            "checks": [{"rule": r["rule"], "status": r["status"], "reason": r["reason"], "assessed": r["assessed"], "matching": r["matching"]}
                       for r in mine],
        })
    adequate = bool(coverage["gap_analysis_enabled"])
    by_cat = {name: confidence_for([r for r in records if r["category"] == name and r.get("context_match")], adequate, cfg)
              for name in cfg["categories"]["order"]}
    return {
        "schema": SCHEMA, "enabled": enabled, "withheld_note": withheld, "topic": topic, "calibrated": False,
        "workflow": workflow_states(snapshot, enabled, cfg),
        "evidence_landscape": land,
        "reporting_notes": reporting_notes(records, core, snapshot["databases"], cfg),
        "categories": categories,
        "gaps": [{k: c[k] for k in ("id", "category", "category_label", "title", "statement", "label", "evidence", "rationale")}
                 for c in cards],
        "future_directions": [{"gap_id": c["id"], "title": c["title"], **c["direction"]} for c in cards],
        "opportunity_cards": cards,
        "evidence_confidence": {"overall": confidence_for(core, adequate, cfg), "by_category": by_cat, "calibrated": False,
                                "note": "Rule-based and uncalibrated. It counts study types among the retrieved records; study quality and risk of bias "
                                "were not assessed, and it is not a statement that any treatment works."},
        "labels": {"candidate": g["label_candidate"], "potential": g["label_potential"], "reporting": g["reporting_note_label"],
                   "absence": cfg["coverage"]["disclaimer"]},
    }
