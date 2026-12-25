"""SARIT Aṣṭāṅgahṛdaya parser: irregular IDs are kept as uncertain, not fatal (audit A-18)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import classical_ingest as c

REGISTRY = Path(__file__).resolve().parents[1] / "classical_sources.json"

# Line shapes copied from the live astangahrdayasamhita.xml.
TEI = """<TEI xmlns="http://www.tei-c.org/ns/1.0"><teiHeader><fileDesc>
<titleStmt><title>Aṣṭāṅgahṛdayasaṃhitā</title>
<respStmt><persName>Richard Mahoney</persName><resp>Editing and conversion to TEI markup</resp></respStmt>
</titleStmt>
<publicationStmt><availability status="restricted"><p><ref target="http://creativecommons.org/licenses/by-sa/3.0/" type="licence">
Distributed by SARIT under a Creative Commons Attribution-ShareAlike 3.0 Unported License.</ref></p></availability></publicationStmt>
<sourceDesc><bibl><title>A machine-readable transcription of the Aṣṭāṅgahṛdaya</title><editor>R. P. Das and R. E. Emmerick</editor>
<pubPlace>London</pubPlace><publisher>INDOLOGY</publisher><date>1997</date><note>Born digital</note></bibl></sourceDesc>
</fileDesc></teiHeader><text><body>
<div type="part" n="1"><head>Part 1</head>
 <div type="chapter" n="1"><head>Chapter 1</head>
  <lg type="stanza">
   <l xml:id="Ah.1.1.029a"><label>Ah.1.1.029a </label>pūrvārdha |</l>
   <l xml:id="Ah.1.1.029c"><label>Ah.1.1.029c </label>uttarārdha || 29 ||<note type="variants" resp="editor" place="bottom">Ah.1.1.029v/ 1-29cv pāṭhāntara</note></l>
  </lg>
  <lg type="stanza">
   <l xml:id="Ah.1.1.029and-1-a"><label>Ah.1.1.029and-1-a </label>sādhyo '-sādhya iti |</l>
   <l xml:id="Ah.1.1.029and-1-c"><label>Ah.1.1.029and-1-c </label>su-sādhyaḥ kṛcchra-sādhyaḥ || 29+(1) ||</l>
  </lg>
  <lg type="stanza">
   <l xml:id="Ah.1.1.048ū̆"><label>Ah.1.1.048ū̆ </label>ity adhyāya-śataṃ viṃśaṃ || 48ū̆ ||</l>
  </lg>
 </div>
 <div type="chapter" n="8"><head>Chapter 8</head>
  <note place="margin"><ref cRef="Ah-K.1-60">K edn 1-60</ref>, <ref cRef="Ah-V.44-81">V edn 44-81</ref></note>
  <lg type="stanza">
   <l xml:id="Ah.1.8.055ab"><note place="margin"><ref cRef="Ah-K.1-176">K edn 1-176</ref></note><label>Ah.1.8.055ab </label>pītvā bhuktvā || 55ab ||</l>
   <l xml:id="Ah.1.8.055c"><label>Ah.1.8.055c </label>tṛtīya |</l>
   <l xml:id="Ah.1.8.055f"><label>Ah.1.8.055f </label>antima || 55f ||</l>
  </lg>
 </div>
 <div type="chapter" n="3"><head>Chapter 3</head>
  <lg type="stanza"><l xml:id="Ah.1.3.002a"><label>Ah.1.3.002a </label>dvitīya || 2 ||</l></lg>
  <lg type="stanza"><l xml:id="Ah.1.3.058c"><label>Ah.1.3.058c </label>pūrva || 58 ||</l></lg>
  <lg type="stanza"><l xml:id="Ah.1.3.002"><label>Ah.1.3.002 </label>a-sātmya-jā hi rogāḥ || 58ū̆ ||</l></lg>
 </div>
</div>
<div type="part" n="4"><head>Part 4</head>
 <div type="chapter" n="6"><head>Chapter 6</head>
  <lg type="stanza">
   <l xml:id="Ah.4.6.025a"><label>Ah.4.6.025a </label>hṛd-roge tailaṃ || 25 <label>sic ? </label>||</l>
   <l xml:id="Ah.4.6.025c"><label>Ah.4.6.025c </label>lavaṇaiḥ siddhaṃ || 26 <label>sic ? </label>||</l>
  </lg>
 </div>
</div>
<div type="part" n="6"><head>Part 6</head>
 <div type="chapter" n="16"><head>Chapter 16</head>
  <lg type="stanza">
   <l xml:id="Ah.6.16.012and1a"><label>Ah.6.16.012and1a </label>lodhrāmalaka-rasāñja<label>na </label>-bimbitikā |</l>
   <l xml:id="Ah.6.16.012and1c"><label>Ah.6.16.012and1c </label>āścyotanam idam || 12+1 ||</l>
  </lg>
 </div>
</div>
</body></text></TEI>"""

ALLOWLIST = [
    {
        "license_id": "CC-BY-SA-3.0",
        "name": "Creative Commons Attribution-ShareAlike 3.0 Unported",
        "required_phrases": ["creative commons attribution-sharealike 3.0", "creativecommons.org/licenses/by-sa/3.0"],
    }
]


@pytest.fixture
def ah_source():
    registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
    return next(source for source in registry["sources"] if source["source_id"] == "sarit_astangahrdayasamhita")


@pytest.fixture
def parsed(ah_source):
    records, metadata = c.parse_source(TEI.encode(), ah_source, {"sha256": "0" * 64, "fetched_at": "t"}, ALLOWLIST)
    return {record["internal_reference"]: record for record in records}, metadata


def test_irregular_ids_do_not_reject_the_file(parsed):
    records, metadata = parsed
    assert len(records) == 9
    assert metadata["diagnostics"]["reference_kinds"] == {"verse": 4, "uncertain": 5}


def test_regular_stanza_gets_canonical_reference_and_variants(parsed):
    records, _ = parsed
    verse = records["Ah.1.1.029"]
    assert verse["canonical_reference"] == "Ah.1.1.029"
    assert verse["reference_kind"] == "verse" and verse["citable_as_verse"] is True
    assert verse["line_ids"] == ["Ah.1.1.029a", "Ah.1.1.029c"]
    assert verse["text"] == "pūrvārdha | uttarārdha || 29 ||"
    assert verse["printed_number"] == "29"
    (variant,) = verse["variant_readings"]
    assert variant["reading"] == "Ah.1.1.029v/ 1-29cv pāṭhāntara" and variant["line_id"] == "Ah.1.1.029c"
    assert verse["display_reference"]["label"] == "AH Sū. 1.29"


def test_undocumented_pattern_is_uncertain_with_native_ids(parsed):
    records, _ = parsed
    extra = records["uncertain:Ah.1.1.029and-1-a"]
    assert extra["reference_kind"] == "uncertain" and extra["reference_uncertain"] is True
    assert extra["canonical_reference"] is None and extra["citable_as_verse"] is False
    assert extra["line_ids"] == ["Ah.1.1.029and-1-a", "Ah.1.1.029and-1-c"]
    assert extra["printed_number"] == "29+(1)"
    assert "not documented" in extra["uncertainty_reasons"][0]
    assert extra["display_reference"]["text_hi"] == (
        "AH Sū. 1, SARIT line Ah.1.1.029and-1-a, छपा अंक “29+(1)”; reference अनिश्चित"
    )
    assert records["uncertain:Ah.1.1.048ū̆"]["reference_kind"] == "uncertain"


def test_ab_and_extra_line_letters_are_the_documented_scheme(parsed):
    records, _ = parsed
    verse = records["Ah.1.8.055"]
    assert verse["reference_kind"] == "verse"
    assert verse["line_ids"] == ["Ah.1.8.055ab", "Ah.1.8.055c", "Ah.1.8.055f"]
    assert verse["printed_number"] == "55f"
    assert verse["edition_page_references"][0]["crefs"] == ["Ah-K.1-176"]
    assert "K edn" not in verse["text"]


def test_id_contradicting_printed_number_is_uncertain(parsed):
    records, _ = parsed
    # The stray ID is spelled like verse 2; the uncertain key must not collide with a verse.
    assert records["Ah.1.3.002"]["line_ids"] == ["Ah.1.3.002a"]
    assert records["Ah.1.3.002"]["reference_kind"] == "verse"
    odd = records["uncertain:Ah.1.3.002"]
    assert odd["reference_kind"] == "uncertain"
    assert odd["printed_number"] == "58ū̆"


def test_editor_sic_mark_makes_stanza_uncertain(parsed):
    records, _ = parsed
    (passage,) = [record for record in records.values() if record["line_ids"][0] == "Ah.4.6.025a"]
    assert passage["reference_kind"] == "uncertain"
    assert passage["editorial_remarks"][0]["remark"] == "sic ?"
    assert "sic" not in passage["text"]
    assert any("printed verse number" in reason for reason in passage["uncertainty_reasons"])


def test_sanskrit_inside_label_is_kept_in_text(parsed):
    records, _ = parsed
    passage = records["uncertain:Ah.6.16.012and1a"]
    assert "lodhrāmalaka-rasāñjana -bimbitikā" in passage["text"] or "rasāñjana-bimbitikā" in passage["text"].replace(" ", "")
    assert passage["label_text_kept_inline"] == [{"text": "na", "line_id": "Ah.6.16.012and1a"}]


def test_duplicate_xml_id_rejects_file(ah_source):
    duplicated = TEI.replace('xml:id="Ah.1.1.048ū̆"', 'xml:id="Ah.1.1.029a"')
    with pytest.raises(c.SourceRejectedError, match="occurs twice"):
        c.parse_source(duplicated.encode(), ah_source, {"sha256": "0", "fetched_at": "t"}, ALLOWLIST)


def test_duplicate_verse_reference_rejects_file(ah_source):
    second = (
        '<lg type="stanza"><l xml:id="Ah.1.1.029b"><label>Ah.1.1.029b </label>punaḥ |</l>'
        '<l xml:id="Ah.1.1.029d"><label>Ah.1.1.029d </label>punar api || 29 ||</l></lg>'
    )
    duplicated = TEI.replace('<lg type="stanza">\n   <l xml:id="Ah.1.1.029and-1-a">', second + '<lg type="stanza">\n   <l xml:id="Ah.1.1.029and-1-a">')
    assert duplicated != TEI
    with pytest.raises(c.SourceRejectedError, match="reference Ah.1.1.029 occurs twice"):
        c.parse_source(duplicated.encode(), ah_source, {"sha256": "0", "fetched_at": "t"}, ALLOWLIST)


def test_edition_and_attribution_from_header(parsed):
    records, metadata = parsed
    edition = metadata["edition"]
    assert edition["editors"] == ["R. P. Das and R. E. Emmerick"]
    assert (edition["pub_place"], edition["publisher"], edition["date"]) == ("London", "INDOLOGY", "1997")
    assert metadata["responsibilities"] == [
        {"resp": "Editing and conversion to TEI markup", "names": ["Richard Mahoney"]}
    ]
    assert metadata["attribution_statement"] == (
        "Editing and conversion to TEI markup: Richard Mahoney; distributed by SARIT; "
        "Creative Commons Attribution-ShareAlike 3.0 Unported"
    )
    assert records["Ah.1.1.029"]["source"]["licence_lane"]["status"] == "cleared"  # D-106


def test_text_letters_are_conserved(parsed):
    records, _ = parsed
    import re
    import unicodedata
    import xml.etree.ElementTree as ET

    def letters(value):
        return sorted(re.sub(r"[^\w]", "", unicodedata.normalize("NFC", value)))

    root = ET.fromstring(TEI.encode())
    source_text = ""
    for line in root.iter():
        if c.local_name(line.tag) != "l":
            continue
        content = c.ah_line_content(line, line.get(c.XML_ID))
        source_text += content["text"]
        source_text += "".join(item["remark"] for item in content["remarks"])
    output = "".join(record["text"] for record in records.values())
    output += "".join(item["remark"] for record in records.values() for item in record["editorial_remarks"])
    assert letters(source_text) == letters(output)


def test_chapter_margin_page_references_are_kept(parsed):
    records, _ = parsed
    refs = records["Ah.1.8.055"]["chapter"]["edition_page_references"]
    assert refs == [{"text": "K edn 1-60, V edn 44-81", "crefs": ["Ah-K.1-60", "Ah-V.44-81"]}]
    assert "K edn" not in records["Ah.1.8.055"]["text"]
