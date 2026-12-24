"""Concept mapping between classical and modern concepts (M7).

Labels: ``direct`` | ``partial`` | ``distinct`` | ``conflicting`` | ``unclear`` (default).

* Anyone (rules, the lexicon, AyurParam) may only *propose* a mapping: status ``proposed``,
  with the proposer's label kept as ``proposed_label``; the shown ``label`` stays ``unclear``.
* Only a reviewer CSV row with a decision, a label, a reviewer and a date can approve or
  reject a mapping (append-only log; latest decision wins).
* ``displayable`` returns approved mappings only. The research API shows nothing else.

Reviewed mappings are expert data: keep the log outside the repository
(``ANVESHA_CONCEPT_MAPPINGS``; ``concept_mappings/`` is gitignored).
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

import evidence_tiers as et
import text_normalize as tn

LABELS = ("direct", "partial", "distinct", "conflicting", "unclear")
DEFAULT_LABEL = "unclear"
REVIEW_COLUMNS = ["mapping_id", "classical_term", "modern_term", "proposed_label", "proposed_by", "evidence",
                  "label", "decision", "reviewer", "date", "note"]
LEXICON_HINT = {"exact": "direct", "broader": "partial", "narrower": "partial", "related": "partial", "approximate": "unclear"}


class MappingError(ValueError):
    pass


def mapping_id(classical_term: str, modern_term: str) -> str:
    key = f"{tn.loose_key(classical_term)}\x1f{tn.loose_key(modern_term)}"
    return "map_" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]


def propose(classical_term: str, modern_term: str, proposed_label: str | None = None, proposed_by: str = "rule",
            evidence: str | None = None) -> dict[str, Any]:
    label = proposed_label if proposed_label in LABELS else DEFAULT_LABEL
    return {
        "mapping_id": mapping_id(classical_term, modern_term),
        "classical_term": classical_term, "modern_term": modern_term,
        "proposed_label": label, "proposed_by": proposed_by, "evidence": evidence,
        "label": DEFAULT_LABEL, "status": "proposed", "reviewer": None, "date": None,
    }


def from_lexicon(entries: Iterable[Any]) -> list[dict[str, Any]]:
    """Lexicon entries become proposals only (disease bridges always 'unclear')."""
    out = []
    for entry in entries:
        hint = "unclear" if getattr(entry, "category", "") == "disease_bridge" else LEXICON_HINT.get(getattr(entry, "relation", ""), "unclear")
        out.append(propose(entry.term, entry.target_term, hint, f"lexicon:{entry.source_id}", entry.source_name))
    return out


def propose_from_model(model: Callable[[str, str], Mapping[str, Any] | None], pairs: Sequence[tuple[str, str]]) -> list[dict[str, Any]]:
    """AyurParam (or any model) may suggest a label and a reason; it can never approve."""
    out = []
    for classical_term, modern_term in pairs:
        answer = model(classical_term, modern_term) or {}
        out.append(propose(classical_term, modern_term, answer.get("label"), "ayurparam", answer.get("reason")))
    return out


def export_review_csv(proposals: Sequence[Mapping[str, Any]]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=REVIEW_COLUMNS, lineterminator="\n")
    writer.writeheader()
    for item in proposals:
        writer.writerow({**{k: item.get(k) or "" for k in REVIEW_COLUMNS}, "label": "", "decision": "", "reviewer": "", "date": "", "note": ""})
    return buffer.getvalue()


def import_review(csv_text: str, log_path: Path, imported_by: str = "concept_mapping.import_review") -> dict[str, Any]:
    """All-or-nothing; appends decisions to the JSONL log."""
    rows, errors, blank = [], [], 0
    for number, row in enumerate(csv.DictReader(io.StringIO(csv_text)), start=2):
        decision = (row.get("decision") or "").strip().casefold()
        if not decision:
            blank += 1
            continue
        label = (row.get("label") or "").strip().casefold()
        if decision not in ("approve", "reject"):
            errors.append(f"line {number}: decision must be approve or reject")
        elif decision == "approve" and label not in LABELS:
            errors.append(f"line {number}: an approval needs a label from {LABELS}")
        elif not (row.get("reviewer") or "").strip() or not (row.get("date") or "").strip():
            errors.append(f"line {number}: reviewer and date are required")
        elif row.get("mapping_id") != mapping_id(row.get("classical_term") or "", row.get("modern_term") or ""):
            errors.append(f"line {number}: mapping_id does not match the terms")
        else:
            rows.append({
                "mapping_id": row["mapping_id"], "classical_term": row["classical_term"], "modern_term": row["modern_term"],
                "label": label if decision == "approve" else (label or DEFAULT_LABEL),
                "status": "approved" if decision == "approve" else "rejected",
                "proposed_label": row.get("proposed_label") or DEFAULT_LABEL, "proposed_by": row.get("proposed_by"),
                "reviewer": row["reviewer"].strip(), "date": row["date"].strip(), "note": (row.get("note") or "").strip(),
                "imported_at": datetime.now(timezone.utc).isoformat(), "imported_by": imported_by,
            })
    if errors:
        raise MappingError(f"{len(errors)} invalid rows; nothing imported. First: {errors[:3]}")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as handle:
        for item in rows:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")
    return {"imported": len(rows), "approved": sum(r["status"] == "approved" for r in rows),
            "rejected": sum(r["status"] == "rejected" for r in rows), "blank": blank}


def load_reviewed(log_path: Path | None) -> list[dict[str, Any]]:
    if not log_path or not Path(log_path).exists():
        return []
    latest: dict[str, dict[str, Any]] = {}
    for line in Path(log_path).read_text(encoding="utf-8").splitlines():
        if line.strip():
            item = json.loads(line)
            latest[item["mapping_id"]] = item
    return list(latest.values())


def displayable(mappings: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    return [
        {"classical_term": m["classical_term"], "modern_term": m["modern_term"], "label": m["label"],
         "reviewer": m.get("reviewer"), "date": m.get("date"), "text_key": f"concept.label.{m['label']}"}
        for m in mappings
        if m.get("status") == "approved" and m.get("label") in LABELS and m.get("reviewer") and m.get("date")
    ]


def bridges_for(question: str, mappings: Iterable[Mapping[str, Any]], config: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    """Approved mappings whose classical or modern term occurs in the question."""
    terms = " ".join(et.question_terms(question, config))
    if not terms:
        return []
    return [m for m in displayable(mappings)
            if et.coverage(m["classical_term"], terms, config) == 1.0 or et.coverage(m["modern_term"], terms, config) == 1.0]


# --- Evidence support ("confidence") for an approved bridge --------------------------------
# A deterministic, uncalibrated rule over the evidence shown for this question (D-107). It says how
# much of the displayed evidence mentions each side of the bridge; it never approves, changes or
# hides a mapping, and it is not a measure of whether the mapping is true.

CONFIDENCE_DEFAULTS: dict[str, Any] = {
    "weights": {"reviewed": 0.2, "classical": 0.3, "modern": 0.5},
    "target_classical": 2,
    "target_modern": 3,
    "design_weights": {
        "meta_analysis": 1.0, "systematic_review": 1.0, "rct": 0.9, "clinical_trial": 0.75, "observational": 0.5,
        "review": 0.4, "case_report": 0.3, "design_not_stated": 0.2, "trial_protocol": 0.1, "methods": 0.1,
        "commentary": 0.1, "correction_notice": 0.0,
    },
    "bands": {"high": 0.7, "medium": 0.4},
}


def confidence_settings(config: Mapping[str, Any] | None) -> dict[str, Any]:
    given = dict((config or {}).get("concept_confidence") or {})
    merged = {**CONFIDENCE_DEFAULTS, **given}
    merged["weights"] = {**CONFIDENCE_DEFAULTS["weights"], **dict(given.get("weights") or {})}
    merged["design_weights"] = {**CONFIDENCE_DEFAULTS["design_weights"], **dict(given.get("design_weights") or {})}
    merged["bands"] = {**CONFIDENCE_DEFAULTS["bands"], **dict(given.get("bands") or {})}
    return merged


def _mentions(term: str, text: str, config: Mapping[str, Any] | None) -> bool:
    return bool(term and text) and et.coverage(term, text, config) == 1.0


def bridge_confidence(
    bridge: Mapping[str, Any],
    modern_cards: Sequence[Mapping[str, Any]],
    classical_refs: Sequence[Mapping[str, Any]],
    config: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Score 0-1 and a band from the displayed modern cards and classical passages.

    ``modern_cards`` are the cards behind ``sources`` (text, title, study type); ``classical_refs``
    are the displayed classical passages. Every number used is returned in ``basis``.
    """
    rules = confidence_settings(config)
    weights, designs = rules["weights"], rules["design_weights"]
    modern_hits = []
    for number, card in enumerate(modern_cards, start=1):
        text = f"{card.get('title') or ''} {card.get('text') or ''}"
        if _mentions(str(bridge.get("modern_term") or ""), text, config):
            study_type = str((card.get("evidence") or {}).get("study_type") or card.get("study_type") or "design_not_stated")
            modern_hits.append({"source": number, "study_type": study_type,
                                "weight": float(designs.get(study_type, designs["design_not_stated"]))})
    classical_hits = [
        str(ref.get("reference") or "") for ref in classical_refs
        if _mentions(str(bridge.get("classical_term") or ""), str(ref.get("text") or ""), config)
    ]
    classical_part = min(1.0, len(classical_hits) / max(1, int(rules["target_classical"])))
    best_design = max((hit["weight"] for hit in modern_hits), default=0.0)
    modern_part = best_design * min(1.0, len(modern_hits) / max(1, int(rules["target_modern"])))
    reviewed = 1.0 if bridge.get("reviewer") or bridge.get("label") in LABELS else 0.0
    score = round(weights["reviewed"] * reviewed + weights["classical"] * classical_part + weights["modern"] * modern_part, 2)
    band = "high" if score >= rules["bands"]["high"] else "medium" if score >= rules["bands"]["medium"] else "low"
    return {
        "score": score,
        "band": band,
        "text_key": f"concept.confidence.{band}",
        "note_key": "concept.confidence.note",
        "basis": {
            "classical_passages": len(classical_hits),
            "classical_references": classical_hits[:6],
            "modern_sources": [hit["source"] for hit in modern_hits][:12],
            "best_modern_design": max(modern_hits, key=lambda hit: hit["weight"])["study_type"] if modern_hits else None,
            "parts": {"reviewed": reviewed, "classical": round(classical_part, 3), "modern": round(modern_part, 3)},
        },
        "generated_by": "rules:concept_mapping.bridge_confidence (uncalibrated)",
    }


def with_confidence(
    bridges: Iterable[Mapping[str, Any]],
    modern_cards: Sequence[Mapping[str, Any]],
    classical_refs: Sequence[Mapping[str, Any]],
    config: Mapping[str, Any] | None = None,
) -> list[dict[str, Any]]:
    return [{**bridge, "confidence": bridge_confidence(bridge, modern_cards, classical_refs, config)} for bridge in bridges]

