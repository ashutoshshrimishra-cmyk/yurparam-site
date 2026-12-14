"""MASTER_PLAN §3 licence lane: statuses, ingest skipping and the export gate."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pytest

import classical_ingest as c

RAG = Path(__file__).resolve().parents[1]
REPO = RAG.parent


def lane(status, redistribution=False):
    return {"status": status, "redistribution_allowed": redistribution}


@pytest.mark.parametrize("status", c.LICENCE_STATUSES)
def test_every_status_is_accepted(status):
    c.validate_licence_lane(lane(status, status == "cleared"), "x")


@pytest.mark.parametrize(
    "bad",
    [None, {}, {"status": "accepted", "redistribution_allowed": False}, {"status": "review"},
     {"status": "review", "redistribution_allowed": True}, {"status": "pending", "redistribution_allowed": "no"}],
)
def test_invalid_lanes_are_rejected(bad):
    with pytest.raises(c.IngestError):
        c.validate_licence_lane(bad, "x")


def test_registry_entries_all_have_valid_lanes():
    registry, _ = c.load_sources_manifest(RAG / "classical_sources.json")
    assert {source["licence_lane"]["status"] for source in registry["sources"]} <= c.INGESTABLE_STATUSES


def test_candidates_are_pending_or_blocked_and_not_in_registry():
    candidates = c.load_source_candidates()
    registry_ids = {source["source_id"] for source in json.loads((RAG / "classical_sources.json").read_text())["sources"]}
    assert {item["licence_lane"]["status"] for item in candidates} == {"pending", "blocked", "review"}
    review = [item for item in candidates if item["licence_lane"]["status"] == "review"]
    assert [item["source_id"] for item in review] == ["gulabkunverba_1949"]
    assert review[0]["licence_lane"]["redistribution_allowed"] is False and "local" in review[0]["licence_lane"]["scope"]
    assert not registry_ids & {item["source_id"] for item in candidates}
    blocked = {item["source_id"] for item in candidates if item["licence_lane"]["status"] == "blocked"}
    assert {"gretil_caraka_parts", "dcs_hellwig", "wisdomlib_viewer", "source_library"} <= blocked


def test_candidate_with_cleared_status_is_refused(tmp_path):
    path = tmp_path / "candidates.json"
    path.write_text(json.dumps({"candidates": [{"source_id": "abc_source", "licence_lane": lane("cleared", True)}]}))
    with pytest.raises(c.IngestError, match="pending, review or blocked"):
        c.load_source_candidates(path)


def test_no_permission_files_yet_so_pending_stays_pending():
    present = c.permission_files_present(c.load_source_candidates(), REPO)
    assert present and not any(present.values())


def test_permission_file_is_detected(tmp_path):
    (tmp_path / "docs" / "permissions").mkdir(parents=True)
    (tmp_path / "docs" / "permissions" / "kaviratna_english.md").write_text("synthetic test permission\n")
    present = c.permission_files_present(c.load_source_candidates(), tmp_path)
    assert present["kaviratna_english"] is True and present["vidyotini_hindi"] is False


def test_pending_and_blocked_sources_are_never_fetched(tmp_path, monkeypatch):
    registry = json.loads((RAG / "classical_sources.json").read_text(encoding="utf-8"))
    template = dict(registry["sources"][-1])
    sources = []
    for status in ("pending", "blocked"):
        entry = dict(template, source_id=f"test_{status}_source", licence_lane=lane(status))
        sources.append(entry)
    registry["sources"] = sources
    manifest_path = tmp_path / "registry.json"
    manifest_path.write_text(json.dumps(registry, ensure_ascii=False))

    def no_network(*_args, **_kwargs):
        raise AssertionError("a pending/blocked source must not be fetched")

    monkeypatch.setattr(c, "read_or_fetch_source", no_network)
    args = argparse.Namespace(
        sources_manifest=manifest_path, output_dir=tmp_path / "out", refresh=False, timeout=1.0,
        retries=0, backoff=1.0, write_documents=False, public_export_dir=None,
    )
    assert c.ingest(args) == 0
    manifest = json.loads((tmp_path / "out" / "classical_manifest.json").read_text(encoding="utf-8"))
    assert [item["licence_lane"] for item in manifest["skipped_by_licence_lane"]] == ["pending", "blocked"]
    assert manifest["passage_counts"]["total"] == 0


def test_cleared_without_redistribution_is_not_exported():
    passage = {"source": {"source_id": "s", "licence_lane": lane("cleared", False)}, "internal_reference": "r"}
    public, report = c.public_export_passages([passage])
    assert public == [] and list(report["excluded_sources"]) == ["s (licence_lane: cleared, redistribution_allowed: False)"]


def test_review_candidate_needs_owner_and_local_scope(tmp_path):
    path = tmp_path / "candidates.json"
    path.write_text(json.dumps({"candidates": [{"source_id": "abc_source", "licence_lane": lane("review")}]}))
    with pytest.raises(c.IngestError, match="local-only"):
        c.load_source_candidates(path)


def test_siddhanta_kosha_is_a_pending_candidate_not_ingested():
    candidates = {item["source_id"]: item for item in c.load_source_candidates()}
    kosha = candidates["siddhanta_kosha"]
    assert kosha["licence_lane"] == {"status": "pending", "redistribution_allowed": False}
    assert "CC BY 4.0" in kosha["licence_text"] and "zenodo.17481343" in kosha["citation_requested"]
    registry = json.loads((RAG / "classical_sources.json").read_text(encoding="utf-8"))
    assert "siddhanta_kosha" not in {source["source_id"] for source in registry["sources"]}

