"""Deterministic evidence labels for result cards (study type, caution line, flags).

Every label comes from record metadata through ``evidence_config.json``. A model never
writes the study type or the caution line, and a card whose metadata does not state a
design says so ("design_not_stated") instead of guessing.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping

DEFAULT_CONFIG = Path(__file__).with_name("evidence_config.json")


@lru_cache(maxsize=4)
def load_evidence_config(path: str = str(DEFAULT_CONFIG)) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def publication_types(value: Any) -> list[str]:
    if not value:
        return []
    parts = value if isinstance(value, list) else str(value).split(";")
    return [part.strip() for part in parts if str(part).strip()]


def classify_modern(citation: Mapping[str, Any], config: Mapping[str, Any]) -> dict[str, Any]:
    types = publication_types(citation.get("publication_type"))
    folded = {item.casefold() for item in types}
    study_type, matched = config["default_study_type"], []
    for rule in config["study_type_rules"]:
        hits = sorted(folded & set(rule["publication_types"]))
        if hits:
            study_type, matched = rule["study_type"], hits
            break
    flags = [rule["flag"] for rule in config["flag_rules"] if folded & set(rule["publication_types"])]
    abstract_only = citation.get("content_source") in set(config["abstract_only_content_sources"])
    if abstract_only:
        flags.append("abstract_only")
    cautions = [f"evidence.caution.{study_type}"] + [f"evidence.flag.{flag}" for flag in flags]
    return {
        "study_type": study_type,
        "study_type_key": f"evidence.study_type.{study_type}",
        "caution_keys": cautions,
        "flags": flags,
        "summary_label_key": "evidence.summary.abstract_only" if abstract_only else "evidence.summary.full_text",
        "basis": {
            "field": "citation.publication_type",
            "values": types,
            "matched": matched,
            "content_source": citation.get("content_source"),
        },
        "generated_by": "rules:evidence_config.json",
    }


def classify_classical(reference: Mapping[str, Any]) -> dict[str, Any]:
    cautions = ["evidence.caution.classical_text"]
    flags = []
    if reference.get("citable_as_verse") is False:
        flags.append(f"reference_{reference.get('reference_kind')}")
        cautions.append(f"evidence.flag.reference_{reference.get('reference_kind')}")
    return {
        "study_type": "classical_text",
        "study_type_key": "evidence.study_type.classical_text",
        "caution_keys": cautions,
        "flags": flags,
        "summary_label_key": None,
        "basis": {
            "field": "collection",
            "values": ["classical"],
            "edition_status": reference.get("edition_status"),
        },
        "generated_by": "rules:evidence_config.json",
    }


def card_evidence(card: Mapping[str, Any], config: Mapping[str, Any] | None = None) -> dict[str, Any]:
    config = config or load_evidence_config()
    if card.get("collection") == "classical":
        return classify_classical(card.get("reference") or {})
    return classify_modern(card.get("citation") or {}, config)
