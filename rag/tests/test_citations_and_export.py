"""Citation verifier, public export rules and the Suśruta empty-stanza summary."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import classical_ingest as c
from citations import ClassicalCitationIndex, format_classical_citation
from conftest import with_cleared_lane
from test_caraka_parser import ALLOWLIST as CA_ALLOWLIST, TEI as CA_TEI

REGISTRY = Path(__file__).resolve().parents[1] / "classical_sources.json"


def registry_source(source_id):
    registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
    return next(source for source in registry["sources"] if source["source_id"] == source_id)


@pytest.fixture
def caraka_passages():
    records, _ = c.parse_source(
        CA_TEI.encode(), with_cleared_lane(registry_source("sarit_carakasamhita")), {"sha256": "0", "fetched_at": "t"}, CA_ALLOWLIST
    )
    return records


def test_verse_citation_is_accepted(caraka_passages):
    check = ClassicalCitationIndex(caraka_passages).verify("Ca.1.1.3")
    assert check.ok and check.reason == "verse" and check.canonical_reference == "Ca.1.1.3"
    assert check.cite_as == "Ca. Sū. 1.3 (SARIT Ca.1.1.3)"


def test_half_line_id_resolves_to_its_verse(caraka_passages):
    check = ClassicalCitationIndex(caraka_passages).verify("Ca.1.1.3cd")
    assert check.ok and check.reason == "line_of_verse" and check.canonical_reference == "Ca.1.1.3"


def test_internal_unnumbered_reference_cannot_be_cited_as_verse(caraka_passages):
    check = ClassicalCitationIndex(caraka_passages).verify("Ca.1.1.14+1", language="hi")
    assert not check.ok
    assert check.reason == "internal_reference_not_a_verse_number"
    assert check.canonical_reference is None
    assert check.cite_as == "Ca. Sū. 1.14 के बाद, बिना number का पाठ (SARIT Ca.1.1.14 के बाद)"


def test_unknown_and_empty_references(caraka_passages):
    index = ClassicalCitationIndex(caraka_passages)
    assert index.verify("Ca.9.9.9").reason == "not_found"
    assert index.verify("  ").reason == "empty_reference"


def test_uncertain_ah_line_cannot_be_cited_as_verse():
    from test_astangahrdaya_parser import ALLOWLIST as AH_ALLOWLIST, TEI as AH_TEI

    records, _ = c.parse_source(
        AH_TEI.encode(), registry_source("sarit_astangahrdayasamhita"), {"sha256": "0", "fetched_at": "t"}, AH_ALLOWLIST
    )
    index = ClassicalCitationIndex(records)
    for cited in ("Ah.1.1.029and-1-a", "Ah.1.1.029and-1-c"):
        check = index.verify(cited)
        assert not check.ok and check.reason == "reference_uncertain"
    assert index.verify("Ah.1.1.029").ok


def test_format_falls_back_without_display():
    assert format_classical_citation({"internal_reference": "X.1"}) == "X.1"


def test_public_export_withholds_pending_sources_and_footnote_fields(caraka_passages):
    pending = dict(caraka_passages[0])
    pending["source"] = {
        **pending["source"],
        "source_id": "sarit_astangahrdayasamhita",
        "licence_lane": {"status": "review", "redistribution_allowed": False},
    }
    public, report = c.public_export_passages([*caraka_passages, pending])
    assert all(record["source"]["source_id"] == "sarit_carakasamhita" for record in public)
    assert report["excluded_sources"] == {
        "sarit_astangahrdayasamhita (licence_lane: review, redistribution_allowed: False)": 1
    }
    assert all(field not in record for record in public for field in c.PUBLIC_WITHHELD_FIELDS)
    exported = {record["internal_reference"] for record in public}
    assert "Ca.1.1.16" not in exported  # text is a printed-edition footnote
    assert "Ca.2.7.11" not in exported and "Ca.2.7.12" not in exported  # unresolved footnote span
    assert report["excluded_passages"] == {
        "text is a printed-edition footnote": 1,
        "text may contain printed-edition footnote text": 2,
    }


def test_registry_lanes_follow_the_owner_decision():
    """All 13 classical sources were cleared by the owner on 14 Dec 2026, with attribution shown (D-106)."""
    registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
    lanes = {source["source_id"]: source["licence_lane"] for source in registry["sources"]}
    assert len(lanes) == 13 and "sarit_carakasamhita" in lanes
    assert {lane["status"] for lane in lanes.values()} == {"cleared"}
    assert all(lane["redistribution_allowed"] for lane in lanes.values())
    assert all(str(lane.get("note", "")).startswith("Owner decision") for lane in lanes.values())


def test_write_public_export_files(tmp_path, caraka_passages):
    report = c.write_public_export(caraka_passages, tmp_path / "public")
    assert (tmp_path / "public" / "classical_passages.jsonl").exists()
    manifest = json.loads((tmp_path / "public" / "public_manifest.json").read_text(encoding="utf-8"))
    assert manifest["exported_passages"] == report["exported_passages"] > 0
    assert manifest["sources"][0]["licence_lane"]["status"] == "cleared"
    text = (tmp_path / "public" / "classical_passages.jsonl").read_text(encoding="utf-8")
    assert "variant_readings" not in text and "edition_footnotes" not in text


SUSHRUTA_TEI = """<TEI xmlns="http://www.tei-c.org/ns/1.0"><teiHeader><fileDesc><publicationStmt>
<availability status="restricted"><p><ref target="http://creativecommons.org/licenses/by-sa/3.0/">
Creative Commons Attribution-ShareAlike 3.0 Unported License.</ref></p></availability>
</publicationStmt></fileDesc></teiHeader><text><body>
<div type="sthana" n="1"><div type="adhyaya" n="1">
<lg xml:id="SS.1.1.1"><l>athāto vedotpattim adhyāyaṃ vyākhyāsyāmaḥ</l></lg>
<lg xml:id="SS.1.1.2"><l/></lg>
<lg xml:id="SS.1.1.3"><l/></lg>
<lg xml:id="SS.1.1.4"><l>yathovāca bhagavān dhanvantariḥ</l></lg>
</div></div></body></text></TEI>"""


def test_sushruta_empty_stanzas_are_one_summary(caplog):
    source = registry_source("sushruta_saktumiva2_sutrasthana_01_31")
    with caplog.at_level("INFO", logger="classical_ingest"):
        records, metadata = c.parse_source(SUSHRUTA_TEI.encode(), source, {"sha256": "0", "fetched_at": "t"}, CA_ALLOWLIST)
    assert [record["internal_reference"] for record in records] == ["SS.1.1.1", "SS.1.1.4"]
    assert metadata["diagnostics"]["skipped_empty_stanzas"] == {"count": 2, "first_ids": ["SS.1.1.2", "SS.1.1.3"]}
    messages = [record.getMessage() for record in caplog.records]
    assert sum("skipped 2 empty stanzas" in message for message in messages) == 1
    assert not any(record.levelname == "WARNING" for record in caplog.records)
    assert records[0]["display_reference"]["label"] == "Su. Sū. 1.1"
