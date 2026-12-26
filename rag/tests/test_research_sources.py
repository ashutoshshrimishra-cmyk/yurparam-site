"""The external source registry: shape, and the rule that keeps an unverified source out of the pipeline."""

import json
from pathlib import Path

import pytest

REGISTRY = Path(__file__).resolve().parents[1] / "research_sources.json"
API_STATUS = ("documented_public_api", "no_api_found", "unknown_not_reachable")
REQUIRED = ("source_id", "name", "collection", "homepage", "api_status", "access_status", "integrated", "integration_note")


@pytest.fixture(scope="module")
def registry():
    return json.loads(REGISTRY.read_text(encoding="utf-8"))


def test_every_source_has_the_required_fields(registry):
    ids = [s["source_id"] for s in registry["sources"]]
    assert len(ids) == len(set(ids)), "source_id must be unique"
    for source in registry["sources"]:
        missing = [key for key in REQUIRED if key not in source]
        assert not missing, f"{source.get('source_id')} is missing {missing}"
        assert source["api_status"] in API_STATUS, source["api_status"]
        assert isinstance(source["integrated"], bool)


def test_only_a_documented_public_api_may_be_integrated(registry):
    """A source is wired into the pipeline only when its owner publishes an API for it.

    This is the rule that stops a later change from quietly harvesting a government portal's internal
    endpoints or working around a CSRF or anti-automation token. Changing it needs the owner's word,
    recorded in the source's integration_note.
    """
    for source in registry["sources"]:
        if source["integrated"]:
            assert source["api_status"] == "documented_public_api", (
                f"{source['source_id']} is marked integrated but its API is {source['api_status']}"
            )
            assert source.get("api_base"), f"{source['source_id']} is integrated with no api_base"
            assert source.get("api_docs"), f"{source['source_id']} is integrated with no api_docs"


def test_a_source_that_is_not_integrated_says_what_is_still_needed(registry):
    for source in registry["sources"]:
        if not source["integrated"]:
            assert source.get("next_step"), f"{source['source_id']} has no next_step"
            assert source.get("api_base") is None, f"{source['source_id']} names an api_base it may not call"


# This was once "the only integrated source today is europe_pmc", so that adding a second would be a deliberate act
# with a visible diff. Four were added on 2026-12-26, which is that act. The bar it guarded is kept, and made into a
# condition rather than a count: a source counts as integrated only where a real fetch was made and stored records,
# and that fetch is named in its note. A list would go stale; this does not.
def test_every_integrated_source_was_verified_by_a_real_fetch(registry):
    integrated = [s for s in registry["sources"] if s["integrated"]]
    assert integrated, "the registry claims no integrated source at all"
    for source in integrated:
        note = source["integration_note"].lower()
        assert "verified by a real fetch" in note or "already the modern lane" in note, (
            f"{source['source_id']} is marked integrated without saying that a real fetch was made and stored records")


def test_no_government_portal_is_marked_integrated(registry):
    # None of these publishes an API. One of them, CTRI, defends itself against automation. A future change that
    # marks any of them integrated has to delete this test, which is the point of it.
    for source in registry["sources"]:
        if source["source_id"] in {"ayush_research_portal", "namaste", "ctri", "echarak", "ccras", "dravya"}:
            assert not source["integrated"], f"{source['source_id']} must not be marked integrated"


def test_an_unreachable_source_claims_nothing_about_its_api(registry):
    for source in registry["sources"]:
        if source["api_status"] == "unknown_not_reachable":
            assert source["access_status"].startswith("not_reachable"), source["source_id"]
            assert not source.get("observed"), f"{source['source_id']} reports observations of a site it could not read"
