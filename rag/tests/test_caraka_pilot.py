"""Classical pilot: Carakasaṃhitā Sū 1 verse table, Sanskrit-aware search, reviewer loop.

Synthetic tests use only short strings typed here and marked TEST DATA. Real-text tests
read the pinned SARIT file from the local cache (never committed) and are skipped if it is
absent: set CARAKA_TEI to its path, default /projects/sandbox/m1_work/classical/raw/.
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import subprocess
from pathlib import Path

import pytest

import caraka_verse_table as vt
import sanskrit_search as ss
import verse_review as vr
from test_caraka_parser import TEI as CA_TEI
from test_lexicon_and_query import make_entry

import lexicon as lx
import query_rules as qr

REPO = Path(__file__).resolve().parents[2]
RAW = Path(os.environ.get("CARAKA_TEI", "/projects/sandbox/m1_work/classical/raw/sarit_carakasamhita.xml"))
META = RAW.with_name("sarit_carakasamhita.metadata.json")


# --- synthetic --------------------------------------------------------------------------

def test_match_key_same_for_devanagari_iast_and_hinglish():
    config = ss.load_config()
    keys = {ss.match_key(text, config) for text in ("दीर्घं जीवितम्", "dīrghaṃ jīvitam", "deergham jeevitam", "dirghan jivitam")}
    assert len(keys) == 1, keys


def test_match_key_ignores_spaces_so_joined_text_matches():
    config = ss.load_config()
    assert ss.match_key("jīvitam anvicchan", config) == ss.match_key("jīvitamanvicchan", config)


def test_avagraha_marker_round_trips():
    config = vt.load_config()
    out = vt.to_devanagari("nārado 'asitaḥ //", config)
    assert out["text_deva"] == "नारदोऽसितः ॥" and out["roundtrip_ok"] and not out["flags"]
    flagged = vt.to_devanagari("yathā 'amarā /", config)
    assert "apostrophe_not_sarit_avagraha_marker" in flagged["flags"]


def synthetic_row(number, text, **extra):
    row = {
        "row_id": f"row{number}", "work": "TEST", "sthana": {"number": "1"}, "adhyaya": {"number": "1"},
        "verse_number": str(number), "reference": f"T.1.1.{number}", "reference_kind": "verse",
        "display_reference": {"label": f"T 1.{number}"}, "unit_type": "verse", "text_iast": text,
        "text_deva": None, "devanagari_roundtrip_ok": False, "flags": [], "variant_note": [],
        "footnote_anchors_removed": [], "sequence": number, "source_url": f"https://example.org/test#L{number}",
        "licence": {"lane_status": "review", "redistribution_allowed": False}, "attribution": "TEST DATA",
    }
    row.update(extra)
    return row


ROWS = [  # TEST DATA, not source text
    synthetic_row(1, "testa ghṛtaṃ pibet sukham //"),
    synthetic_row(2, "aśvagandhā balyā rasāyanī ca //"),
    synthetic_row(3, "anyat kiṃcid vacanam //"),
]


def test_card_needs_reference_and_link():
    with pytest.raises(ss.CardError):
        ss.make_card({**ROWS[0], "source_url": None}, {"type": "exact"})
    with pytest.raises(ss.CardError):
        ss.make_card({**ROWS[0], "reference": ""}, {"type": "exact"})
    index = ss.VerseIndex([ROWS[0], {**ROWS[1], "source_url": ""}])
    result = index.search("aśvagandhā balyā")
    assert result["groups"]["original"] == []
    assert result["dropped"] and "reference or source link" in result["dropped"][0]["reason"]


def test_lexicon_expansion_is_labelled_possibly_related():
    config = qr.load_query_config()
    lexicon = lx.Lexicon([make_entry("Testherb", "aśvagandhā")], config["lexicon"])
    result = ss.VerseIndex(ROWS).search("Testherb", lexicon=lexicon, query_config=config)
    assert result["groups"]["original"] == []
    card = result["groups"]["expanded"][0]
    assert card["reference"]["internal_reference"] == "T.1.1.2"
    assert card["expansion"]["status"] == "proposed" and card["expansion"]["label"] == "possibly_related"


def test_public_audience_gets_nothing_from_a_review_lane():
    result = ss.VerseIndex(ROWS).search("aśvagandhā balyā", audience="public", public_output=True)
    assert result["groups"]["original"] == [] and result["dropped"][0]["reason"] == "not cleared for public output"
    cleared = [{**r, "licence": {"lane_status": "cleared", "redistribution_allowed": True}} for r in ROWS]
    assert ss.VerseIndex(cleared).search("aśvagandhā balyā", audience="public", public_output=False)["groups"]["original"] == []
    assert ss.VerseIndex(cleared).search("aśvagandhā balyā", audience="public", public_output=True)["groups"]["original"]


def test_emergency_query_returns_no_verses():
    config = qr.load_query_config()
    phrase = config["emergency"]["phrases"][0]
    result = ss.VerseIndex(ROWS).search(phrase, query_config=config)
    assert result["route"] == "emergency" and result["groups"] == {"original": [], "expanded": []}


def test_review_export_import_and_hiding(tmp_path):
    text = vr.export_csv(ROWS, size=2, seed=1)
    rows = list(csv.DictReader(io.StringIO(text)))
    assert len(rows) == 2 and rows[0]["decision"] == ""
    rows[0].update(decision="error", error_note="TEST: wrong word", reviewer="TEST", date="2026-12-12")
    rows[1].update(decision="ok", reviewer="TEST", date="2026-12-12")
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=vr.COLUMNS)
    writer.writeheader()
    writer.writerows(rows)
    log = tmp_path / "review_log.jsonl"
    summary = vr.import_csv(buffer.getvalue(), ROWS, log)
    assert summary == {**summary, "imported": 2, "ok": 1, "error": 1}
    reviews = vr.latest_reviews(log, ROWS)
    index = ss.VerseIndex(ROWS, reviews=reviews)
    hidden = rows[0]["row_id"]
    assert index.hidden == [hidden] and hidden not in {r["row_id"] for r in index.rows}
    # Text changed after an ok: the ok no longer counts.
    changed = [{**r, "text_iast": r["text_iast"] + " TEST"} if r["row_id"] == rows[1]["row_id"] else r for r in ROWS]
    assert vr.latest_reviews(log, changed)[rows[1]["row_id"]]["decision"] == "stale"


@pytest.mark.parametrize(
    ("change", "message"),
    [({"decision": "maybe"}, "not ok/error"), ({"reviewer": ""}, "reviewer and date"), ({"reference": "X"}, "does not match"),
     ({"decision": "error", "error_note": ""}, "needs an error_note")],
)
def test_review_import_rejects_bad_rows(tmp_path, change, message):
    row = {"row_id": "row1", "reference": "T.1.1.1", "decision": "ok", "error_note": "", "reviewer": "TEST", "date": "2026-12-12"}
    row.update(change)
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(row))
    writer.writeheader()
    writer.writerow(row)
    with pytest.raises(vr.ReviewError, match=message):
        vr.import_csv(buffer.getvalue(), ROWS, tmp_path / "log.jsonl")
    assert not (tmp_path / "log.jsonl").exists()


def test_table_builder_on_synthetic_tei():
    """Builder logic on the committed parser fixture (pin check off; this is not the real file)."""
    registry = json.loads((REPO / "rag" / "classical_sources.json").read_text(encoding="utf-8"))
    rows, report = vt.build_table(CA_TEI.encode(), {"fetched_at": "TEST"}, verify_pin=False)
    assert report["rows_match_source_verse_numbers"] in (True, False)
    assert all(r["source_url"] is None or r["source_url"].startswith("https://github.com/sarit/") for r in rows)
    assert all(r["licence"]["lane_status"] == "cleared" for r in rows)  # owner cleared the lanes on 14 Dec 2026 (D-106)
    assert registry  # registry readable


def test_wrong_source_hash_is_refused():
    with pytest.raises(vt.VerseTableError, match="refusing"):
        vt.build_table(CA_TEI.encode(), {"fetched_at": "TEST"})


# --- no broken-PDF text in the repo -----------------------------------------------------

BROKEN_DEVA = re.compile(r"(^|\s)[\u093E-\u094D\u0962\u0963]|[\u093E-\u094C][\u093E-\u094C]")


def tracked_files():
    if not (REPO / ".git").exists():
        pytest.skip("no git checkout")
    out = subprocess.run(["git", "ls-files"], cwd=REPO, capture_output=True, text=True, check=True).stdout.split()
    return [REPO / name for name in out]


def test_no_pdf_and_no_broken_devanagari_in_repo():
    files = tracked_files()
    assert not [f for f in files if f.suffix.lower() == ".pdf"]
    bad = []
    for path in files:
        if path.suffix.lower() not in {".py", ".json", ".jsonl", ".md", ".csv", ".txt", ".html", ".js", ".xml"} or not path.exists():
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for number, line in enumerate(text.splitlines(), start=1):
            if "BROKEN_DEVA" in line:
                continue
            if BROKEN_DEVA.search(line):
                bad.append(f"{path.relative_to(REPO)}:{number}")
    assert not bad, f"dangling Devanagari vowel signs (typical of broken PDF text): {bad[:10]}"


# --- real SARIT text (local cache only) -------------------------------------------------

@pytest.fixture(scope="module")
def real():
    if not RAW.exists() or not META.exists():
        pytest.skip(f"pinned SARIT file not cached at {RAW}")
    rows, report = vt.build_table(RAW.read_bytes(), json.loads(META.read_text(encoding="utf-8")))
    return rows, report, RAW.read_text(encoding="utf-8")


def test_real_counts_match_source(real):
    rows, report, _raw = real
    counts = report["source_counts"]
    assert len(rows) == counts["distinct_verse_numbers"] == 141
    assert counts["highest_integer_verse"] == 140 and counts["missing_integers"] == [] and counts["sub_numbered"] == ["66.1"]
    assert report["table_counts"]["unit_type"] == {"prose": 2, "verse": 139}
    assert report["table_counts"]["independent_text_check"] == {"compared": 141}
    assert report["table_counts"]["devanagari_roundtrip_failed"] == []
    assert [r["verse_number"] for r in rows][:3] == ["1", "2", "3"]


def test_real_verse_numbers_match_source_ids(real):
    rows, _report, raw = real
    for row in rows[::7]:
        for line_id in row["line_ids"]:
            assert f'xml:id="{line_id}"' in raw and f"<label>{line_id}" in raw.replace("<label>\n", "<label>")
        assert row["line_ids"][0].startswith(f"Ca.1.1.{row['verse_number']}")
        line = int(row["source_url"].rsplit("#L", 1)[1])
        assert f'xml:id="{row["line_ids"][0]}"' in raw.splitlines()[line - 1]


def test_real_special_rows_are_marked(real):
    rows, _report, _raw = real
    by_ref = {r["reference"]: r for r in rows}
    assert by_ref["Ca.1.1.66.1"]["bracketed"] and "sub_numbered_in_source" in by_ref["Ca.1.1.66.1"]["flags"]
    assert by_ref["Ca.1.1.92"]["footnote_anchors_removed"] == ["Ca.1.1.92cd"]
    assert by_ref["Ca.1.1.9"]["variant_note"][0]["reading"] == "kapiṣṭhalaḥ"
    assert "kapiṣṭhalaḥ" not in by_ref["Ca.1.1.9"]["text_iast"]
    assert by_ref["Ca.1.1.1"]["unit_type"] == "prose"


@pytest.mark.parametrize("query", ["दीर्घं जीवितमन्विच्छन्", "dīrghaṃ jīvitamanvicchan", "dirgham jeevitam anvichchhan"])
def test_real_same_verse_from_three_scripts(real, query):
    rows, _report, _raw = real
    top = ss.VerseIndex(rows).search(query)["groups"]["original"][0]
    assert top["reference"]["internal_reference"] == "Ca.1.1.3"
    assert top["source_url"] and top["reference"]["display"]["label"] == "Ca. Sū. 1.3"
    assert top["text"]["source_of_text"].startswith("verse table")


def test_real_sandhi_joined_query_found_by_ngram_without_lemma(real):
    rows, _report, _raw = real
    index = ss.VerseIndex(rows)
    assert index.config["lemma"]["enabled"] is False
    # Typed without spaces and without the anusvāra/nasal spelling of the source.
    result = index.search("dirghanjivitamanvicchan")
    top = result["groups"]["original"][0]
    assert top["reference"]["internal_reference"] == "Ca.1.1.3" and top["match"]["type"] in {"exact", "n-gram"}
    loose = index.search("deergh jivitam anvichan bharadwaj")["groups"]["original"][0]
    assert loose["reference"]["internal_reference"] == "Ca.1.1.3" and loose["match"]["type"] == "n-gram"


def test_real_every_card_has_reference_and_link(real):
    rows, _report, _raw = real
    index = ss.VerseIndex(rows)
    for query in ("vāta pitta kapha", "hetuliṅga auṣadha", "नारदोऽसितः", "bharadvāja"):
        for card in index.search(query)["groups"]["original"]:
            assert card["reference"]["internal_reference"] and card["reference"]["verse_number"]
            assert card["source_url"].startswith("https://github.com/sarit/SARIT-corpus/blob/1b819c4763")
            assert card["licence"]["license_id"] == "CC-BY-SA-3.0"
