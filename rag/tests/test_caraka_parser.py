"""SARIT Carakasaṃhitā parser: ID defects, variant notes, footnote spans, unnumbered text."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import classical_ingest as c

REGISTRY = Path(__file__).resolve().parents[1] / "classical_sources.json"

# Shapes copied from the real carakasamhita.xml, including its defects.
TEI = """<TEI xmlns="http://www.tei-c.org/ns/1.0"><teiHeader><fileDesc><publicationStmt>
<availability status="restricted"><p><ref target="http://creativecommons.org/licenses/by-sa/3.0/" type="licence">
Distributed by SARIT under a Creative Commons Attribution-ShareAlike 3.0 Unported License.</ref></p></availability>
</publicationStmt></fileDesc></teiHeader><text><body>
<div type="level1" n="1"><head>sūtrasthānam /</head>
  <div type="level2" n="1"><head>prathamo 'adhyāyaḥ /</head>
    <p xml:id="Ca.1.1.1ab"><label>Ca.1.1.1ab </label>athāto dīrghañjīvitīyamadhyāyaṃ vyākhyāsyāmaḥ // </p>
    <lg>
      <l xml:id="Ca.1.1.3ab"><label>Ca.1.1.3ab </label>dīrghaṃ jīvitamanvicchan / </l>
      <l xml:id="Ca.1.1.3cd"><label>Ca.1.1.3cd </label>indramugratapā buddhvā // </l>
    </lg>
    <lg>
      <l xml:id="Ca.1.1.14ab"><label>Ca.1.1.14ab </label>brahmajñānasya nidhayo <note> yamasya</note>damasya niyamasya ca / </l>
      <l/>
      <l>tapasastejasā dīptā // </l>
    </lg>
    <lg><l>guru piṣṭamayaṃ tasmāt/ </l><l>na jātu bhuktavān// </l></lg>
    <lg><l>doṣāṇāṃ bahusaṃsargāt/ </l><l>ṣaṭtvaṃ tu nātivartante// </l></lg>
    <p xml:id="Ca.1.1.15"><label>Ca.1.1.15 </label>saṃgraheṇodāhṛtya; (&amp;tatra) trayaḥ&amp; kaṣāyāḥ//</p>
    <p>(&amp;yantraniṣpīḍitāddravyādrasaḥ/ </p>
    <p>kṣiptvoṣṇatoye mṛditaṃ//) teṣāṃ yathāpūrvaṃ balādhikyam// </p>
    <p xml:id="Ca.1.1.16"><label>Ca.1.1.16 </label>(&amp;nānādravyaiḥ samāyuktaḥ//)</p>
    <p xml:id="Ca.1.1.17 "><label>Ca.1.1.17 </label>mānama<app><lem wit="#Ācārya">b</lem><rdg wit="#Wujastyk">v</rdg></app>ahitamanasā//</p>
    <p xml:id="Ca.1.2-1"><label>Ca.1.2-1</label>kṣayaḥ śoṣasyāyatanam//</p>
    <trailer>ityagniveśakṛte tantre carakapratisaṃskṛte sūtrasthāne dīrghañjīvitīyo nāma prathamo 'adhyāyaḥ /</trailer>
  </div>
</div>
<div type="level1" n="2"><head>nidānasthānam/</head>
  <div type="level2" n="7"><head>saptamo 'adhyāyaḥ/</head>
    <p xml:id="Ca.2.7.71"><label>Ca.2.7.7,(1) </label>tato 'anantaram//</p>
    <p xml:id="Ca.2.7.7.2"><label>Ca.2.7.7,(2) </label>tatredam//</p>
    <p xml:id="Ca.2.7.8.-1"><label>Ca.2.7.8.-1</label>ayaṃ tvatra viśeṣaḥ//</p>
    <p xml:id="Ca.2.7.8-2"><label>Ca.2.7.8-2</label>dvitīyaḥ//</p>
    <p xml:id="Ca.2.7.9a"><label>Ca.2.7.9a </label>nīlaśyāvatāmra/</p>
    <p>iti prakṛtivikṛtivarṇāḥ//</p>
    <p xml:id="Ca.2.7.9b"><label>Ca.2.7.9b </label>tatra prakṛtivarṇam//</p>
    <lg xml:id="Ca.2.7.10"><l><label>Ca.2.7.10 </label>netrabastipraṇetṝṇāṃ/ </l><l>vetti yastena// </l></lg>
    <p xml:id="Ca.2.7.13"><label>Ca.2.7.13</label>bhavanti cātra--- <lg>
        <l>naiva devā na gandharvā/</l>
        <l>na cānye svayamakliṣṭam//</l>
      </lg></p>
    <lg><l xml:id="Ca.2.7.14"><label>Ca.2.7.14 </label>śete yadaucityādokaḥsātmyaṃ&amp;{ṅ.okasātmyaṃ} taducyate //</l></lg>
    <p xml:id="Ca.2.7.15"><label>Ca.2.7.16</label>mislabelled//</p>
    <p xml:id="Ca.2.7.11"><label>Ca.2.7.11 </label>(&amp;open span/</p>
    <p xml:id="Ca.2.7.12"><label>Ca.2.7.12 </label>still inside//)</p>
    <trailer>ityagniveśakṛte tantre carakapratisaṃskṛte nidānasthāne nāmāṣṭamo 'adhyāyaḥ/</trailer>
  </div>
</div>
<div type="level1" n="6"><head>cikitsāsthānam/</head>
  <div type="level2" n="1">
    <div type="level3" n="2"><head>rasāyanādhyāye dvitīyaḥ pādaḥ/</head>
      <p xml:id="Ca.6.1.2.1"><label>Ca.6.1.2.1 </label>athātaḥ prāṇakāmīyaṃ rasāyanapādaṃ vyākhyāsyāmaḥ//</p>
      <trailer>ityagniveśakṛte tantre cikitsāsthāne rasāyanādhyāye prāṇakāmīyo nāma dvitīyaḥ pādaḥ/</trailer>
    </div>
  </div>
</div>
</body></text></TEI>"""

ALLOWLIST = [
    {
        "license_id": "CC-BY-SA-3.0",
        "required_phrases": ["creative commons attribution-sharealike 3.0", "creativecommons.org/licenses/by-sa/3.0"],
    }
]


@pytest.fixture
def caraka_source():
    registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
    return next(source for source in registry["sources"] if source["source_id"] == "sarit_carakasamhita")


@pytest.fixture
def passages(caraka_source):
    records, metadata = c.parse_source(
        TEI.encode(), caraka_source, {"sha256": "0" * 64, "fetched_at": "2026-12-11T00:00:00Z"}, ALLOWLIST
    )
    return {record["internal_reference"]: record for record in c.deduplicate_and_sort(records)}, metadata


def test_registry_entry_is_valid_and_records_owner_review(caraka_source):
    c.validate_source_config(caraka_source)
    assert caraka_source["parser"] == "caraka"
    assert caraka_source["url"].endswith("/sarit/SARIT-corpus/master/carakasamhita.xml")
    # Reopened on 12 Dec 2026, then cleared by the owner on 14 Dec 2026 with attribution shown (D-106).
    assert caraka_source["licence_lane"]["status"] == "cleared"
    assert caraka_source["licence_lane"]["redistribution_allowed"] is True
    assert caraka_source["licence_lane"]["note"].startswith("Owner decision")


def test_licence_and_review_are_carried_into_metadata(passages):
    _records, metadata = passages
    assert metadata["license"]["license_id"] == "CC-BY-SA-3.0"
    assert metadata["license"]["availability_status"] == "restricted"
    assert metadata["licence_lane"]["status"] == "cleared"  # D-106


def test_half_verses_group_and_labels_are_stripped(passages):
    records, _ = passages
    verse = records["Ca.1.1.3"]
    assert verse["line_ids"] == ["Ca.1.1.3ab", "Ca.1.1.3cd"]
    assert verse["text"] == "dīrghaṃ jīvitamanvicchan / indramugratapā buddhvā //"
    assert all("Ca." not in record["text"] for record in records.values())
    assert records["Ca.1.1.1"]["line_ids"] == ["Ca.1.1.1ab"]


def test_variant_note_removed_from_text_and_kept_with_location(passages):
    records, _ = passages
    verse = records["Ca.1.1.14"]
    assert verse["text"] == "brahmajñānasya nidhayo damasya niyamasya ca / tapasastejasā dīptā //"
    (variant,) = verse["variant_readings"]
    assert variant["type"] == "note"
    assert variant["reading"] == "yamasya"
    assert variant["line_id"] == "Ca.1.1.14ab"
    assert variant["following_text"].startswith("damasya")


def test_app_keeps_lemma_and_records_reading(passages):
    records, _ = passages
    verse = records["Ca.1.1.17"]
    assert verse["text"] == "mānamabahitamanasā//"
    (variant,) = verse["variant_readings"]
    assert (variant["type"], variant["lemma"], variant["reading"], variant["witness"]) == ("rdg", "b", "v", "#Wujastyk")


def test_unnumbered_verse_groups_get_their_own_references(passages):
    records, _ = passages
    first, second = records["Ca.1.1.14+1"], records["Ca.1.1.14+2"]
    assert first["numbered"] is False and first["follows_reference"] == "Ca.1.1.14"
    assert first["text"] == "guru piṣṭamayaṃ tasmāt/ na jātu bhuktavān//"
    assert second["text"] == "doṣāṇāṃ bahusaṃsargāt/ ṣaṭtvaṃ tu nātivartante//"
    assert first["line_ids"] == [] and first["xml_id"] is None


def test_footnote_span_and_anchor_are_separated(passages):
    records, _ = passages
    assert records["Ca.1.1.15"]["text"] == "saṃgraheṇodāhṛtya; trayaḥ kaṣāyāḥ//"
    assert records["Ca.1.1.15"]["edition_footnotes"] == ["tatra"]
    prose = records["Ca.1.1.15+1"]
    assert prose["text"] == "teṣāṃ yathāpūrvaṃ balādhikyam//"
    assert prose["edition_footnotes"] == ["yantraniṣpīḍitāddravyādrasaḥ/ kṣiptvoṣṇatoye mṛditaṃ//"]
    assert all("&" not in record["text"] for record in records.values())


def test_numbered_verse_wholly_in_footnote_is_kept_and_flagged(passages):
    records, _ = passages
    verse = records["Ca.1.1.16"]
    assert verse["text"] == "nānādravyaiḥ samāyuktaḥ//"
    assert verse["text_is_edition_footnote"] is True
    assert records["Ca.1.1.15"]["text_is_edition_footnote"] is False


def test_footnote_span_crossing_passages_is_flagged_not_dropped(passages):
    records, _ = passages
    assert records["Ca.2.7.11"]["edition_footnote_unresolved"] is True
    assert records["Ca.2.7.12"]["edition_footnote_unresolved"] is True
    assert "still inside" in records["Ca.2.7.12"]["text"]
    assert records["Ca.2.7.10"]["edition_footnote_unresolved"] is False


def test_id_defects_are_corrected_and_logged(passages):
    records, _ = passages
    fixed = records["Ca.2.7.7.1"]
    assert fixed["line_ids"] == ["Ca.2.7.7.1"]
    assert fixed["id_corrections"][0]["original"] == "Ca.2.7.71"
    assert "label" in fixed["id_corrections"][0]["rule"]
    assert records["Ca.1.1.17"]["id_corrections"][0]["original"] == "Ca.1.1.17 "
    assert records["Ca.2.7.8-1"]["id_corrections"][0]["original"] == "Ca.2.7.8.-1"
    assert "Ca.2.7.8-2" in records


def test_id_outside_its_division_is_rejected_but_text_kept(passages):
    records, _ = passages
    assert "Ca.1.2-1" not in records
    (kept,) = [record for record in records.values() if record["rejected_xml_ids"]]
    assert kept["internal_reference"] == "Ca.1.1.17+1"
    assert kept["canonical_reference"] is None
    assert kept["rejected_xml_ids"][0]["xml_id"] == "Ca.1.2-1"
    assert kept["text"] == "kṣayaḥ śoṣasyāyatanam//"


def test_single_letter_suffix_is_not_a_half_verse(passages):
    records, _ = passages
    assert records["Ca.2.7.9a"]["text"] == "nīlaśyāvatāmra/"
    assert records["Ca.2.7.9a+1"]["text"] == "iti prakṛtivikṛtivarṇāḥ//"
    assert records["Ca.2.7.9b"]["text"] == "tatra prakṛtivarṇam//"


def test_lg_level_id_and_pada_structure(passages):
    records, _ = passages
    assert records["Ca.2.7.10"]["line_ids"] == ["Ca.2.7.10"]
    assert records["Ca.2.7.10"]["text"] == "netrabastipraṇetṝṇāṃ/ vetti yastena//"
    pada = records["Ca.6.1.2.1"]
    assert pada["sthana"]["number"] == "6" and pada["adhyaya"]["number"] == "1"
    assert pada["pada"]["number"] == "2" and pada["pada"]["name"] == "prāṇakāmīyo"


def test_names_come_from_heads_and_colophons_only(passages):
    records, _ = passages
    assert records["Ca.1.1.3"]["sthana"]["name"] == "sūtrasthānam"
    assert records["Ca.1.1.3"]["adhyaya"]["name"] == "dīrghañjīvitīyo"
    # Fused sandhi ("nāmāṣṭamo") gives no safe name; the colophon text is kept instead.
    assert records["Ca.2.7.7.1"]["adhyaya"]["name"] is None
    assert records["Ca.2.7.7.1"]["adhyaya"]["colophon"].endswith("nāmāṣṭamo 'adhyāyaḥ/")


def test_output_keeps_document_order_and_unique_ids(passages):
    records, _ = passages
    ordered = sorted(records.values(), key=lambda record: record["sequence"])
    references = [record["internal_reference"] for record in ordered]
    assert references.index("Ca.1.1.14") < references.index("Ca.1.1.14+1") < references.index("Ca.1.1.15")
    assert references.index("Ca.2.7.9a") < references.index("Ca.2.7.9a+1") < references.index("Ca.2.7.9b")
    assert len({record["passage_id"] for record in records.values()}) == len(records)
    assert all(record["evidence_category"] == "classical_tradition" for record in records.values())


def test_duplicate_reference_rejects_source(caraka_source):
    duplicated = TEI.replace('xml:id="Ca.2.7.7.2"', 'xml:id="Ca.2.7.7.1"').replace("Ca.2.7.7,(2)", "Ca.2.7.7,(1)")
    with pytest.raises(c.SourceRejectedError, match="occurs twice"):
        c.parse_source(duplicated.encode(), caraka_source, {"sha256": "0", "fetched_at": "t"}, ALLOWLIST)


def test_retrieval_documents_keep_every_reference(passages):
    records, _ = passages
    documents = c.passages_to_retrieval_documents(list(records.values()))
    cited = {reference["internal_reference"] for document in documents for reference in document["references"]}
    assert cited == set(records)


def test_lg_nested_in_numbered_prose_stays_with_that_passage(passages):
    records, _ = passages
    verse = records["Ca.2.7.13"]
    assert verse["text"] == "bhavanti cātra--- naiva devā na gandharvā/ na cānye svayamakliṣṭam//"
    assert not any(record["text"].startswith("naiva devā") for record in records.values() if not record["numbered"])


def test_inline_brace_variant_is_moved_out_of_text(passages):
    records, _ = passages
    verse = records["Ca.2.7.14"]
    assert verse["text"] == "śete yadaucityādokaḥsātmyaṃ taducyate //"
    (variant,) = verse["variant_readings"]
    assert (variant["type"], variant["siglum"], variant["reading"]) == ("inline_brace", "ṅ", "okasātmyaṃ")
    assert variant["following_text"].startswith("taducyate")


def test_label_mismatch_is_logged_and_xml_id_kept(passages):
    records, _ = passages
    verse = records["Ca.2.7.15"]
    assert verse["line_ids"] == ["Ca.2.7.15"]
    (entry,) = verse["id_corrections"]
    assert entry["original"] == "Ca.2.7.16" and "label differs" in entry["rule"]


def test_documents_mark_footnote_and_unnumbered_text(passages):
    records, _ = passages
    documents = c.passages_to_retrieval_documents(list(records.values()))
    text = "\n".join(document["text"] for document in documents)
    assert "[Ca. Sū. 1.16; printed-edition footnote] nānādravyaiḥ" in text
    assert "[after Ca. Sū. 1.14, unnumbered text] guru piṣṭamayaṃ" in text
    flags = {ref["internal_reference"]: ref for document in documents for ref in document["references"]}
    assert flags["Ca.1.1.16"]["text_is_edition_footnote"] is True
    assert flags["Ca.1.1.14+1"]["numbered"] is False
    assert flags["Ca.1.1.14+1"]["canonical_reference"] is None
    assert flags["Ca.1.1.14+1"]["citable_as_verse"] is False


def test_unnumbered_passages_have_no_canonical_reference(passages):
    records, _ = passages
    for record in records.values():
        if record["numbered"]:
            assert record["reference_kind"] == "verse"
            assert record["canonical_reference"] == record["internal_reference"]
            assert record["citable_as_verse"] is True
        else:
            assert record["reference_kind"] == "unnumbered"
            assert record["canonical_reference"] is None
            assert record["citable_as_verse"] is False


def test_display_uses_sthana_names_from_config(passages):
    records, _ = passages
    verse = records["Ca.1.1.3"]["display_reference"]
    assert verse["label"] == "Ca. Sū. 1.3"
    assert verse["source_label"] == "SARIT Ca.1.1.3"
    pada = records["Ca.6.1.2.1"]["display_reference"]
    assert pada["label"] == "Ca. Ci. 1.2.1"
    after = records["Ca.1.1.14+1"]["display_reference"]
    assert after["text_hi"] == "Ca. Sū. 1.14 के बाद, बिना number का पाठ (SARIT Ca.1.1.14 के बाद)"
    assert after["text_en"] == "Unnumbered text after Ca. Sū. 1.14 (SARIT Ca.1.1.14)"
    assert "Ca.1.1.14+1" not in after["text_hi"] + after["text_en"] + after["label"]


def test_display_config_drives_names_not_code(caraka_source):
    config = c.load_display_config()
    config["works"]["Carakasaṃhitā"]["sthanas"]["1"]["abbreviation"] = "Sūtra"
    records, _ = c.parse_source(
        TEI.encode(), caraka_source, {"sha256": "0", "fetched_at": "t"}, ALLOWLIST, display_config=config
    )
    first = next(record for record in records if record["internal_reference"] == "Ca.1.1.3")
    assert first["display_reference"]["label"] == "Ca. Sūtra 1.3"


def test_edition_and_attribution_come_from_header(passages):
    records, metadata = passages
    source = records["Ca.1.1.3"]["source"]
    assert source is not None and metadata["license"]["license_id"] == "CC-BY-SA-3.0"
    # The test TEI has no sourceDesc/respStmt, so nothing is invented.
    assert source["edition"] is None
    assert source["responsibilities"] == []


def test_unnumbered_origin_is_recorded(passages):
    records, _ = passages
    assert records["Ca.1.1.14+1"]["unnumbered_origin"] == "verse_group"
    assert records["Ca.1.1.15+1"]["unnumbered_origin"] == "prose"
    assert records["Ca.1.1.17+1"]["unnumbered_origin"] == "prose"  # text of a rejected ID
    assert records["Ca.1.1.3"]["unnumbered_origin"] is None
