"""Keyword-mapping parser and lexicon loader. ALL DATA IS SYNTHETIC TEST DATA (not the owner's file)."""

from __future__ import annotations

import csv
import hashlib
import io
import json

import pytest

import keyword_mapping as km
import lexicon as lx

TEXT = """## PART1 TESTGROUP
O | Testa Kala | TEST gloss | first keyword; second keyword (e.g., inner); biofilm / microbial load; a and b; first keyword
A | Testb / Testc | TEST added | alpha; beta
O | Testd Nirlekhan |  | gamma
## PART2 (pointers)
TestTopic | Test / Tést; Book Sutrasthana (Test, ch. 5) | Testa / Testaa; Testd Nirlekhana
## PART3 (labels)
P | Testa Kala | TEST note partial.
D | Testd Nirlekhana | TEST note direct.
"""


def test_parse_sections_and_rules():
    parsed = km.parse(TEXT)
    rows = parsed["part1"]
    assert [r["row_status"] for r in rows] == ["original", "added", "original"]
    assert rows[1]["names"] == ["Testb", "Testc"] and rows[2]["gloss"] is None
    assert rows[0]["keywords"] == ["first keyword", "second keyword (e.g., inner)", "biofilm / microbial load", "a and b", "first keyword"]
    assert parsed["part3"][1] == {**parsed["part3"][1], "label": "direct", "term": "Testd Nirlekhana"}
    assert parsed["part2"][0]["spellings"] == [["Testa", "Testaa"], ["Testd Nirlekhana"]]
    assert km.search_form("second keyword (e.g., inner)") == "second keyword"


def test_pairs_one_per_name_deduplicated_with_aliases():
    pairs = km.pairs(km.parse(TEXT)["part1"], {"Testd Nirlekhan": "Testd Nirlekhana"})
    assert len(pairs) == 4 + 2 * 2 + 1                 # duplicate "first keyword" dropped; two names share a list
    assert {p["concept"] for p in pairs if p["name"].startswith("Testd")} == {"Testd Nirlekhana"}


@pytest.mark.parametrize("bad", ["O | only two | fields", "X | a | b | c", "## PART9 nope", "O | a | b | c"])
def test_format_errors(bad):
    text = bad if bad.startswith("##") else ("## PART1 G\n" + bad if bad != "O | a | b | c" else bad)
    with pytest.raises(km.KeywordFormatError):
        km.parse(text)


def source(tmp_path):
    path = tmp_path / "owner.txt"
    path.write_text(TEXT, encoding="utf-8")
    return {
        "source_id": "test_owner_keywords", "name": "TEST owner keywords", "decision": "load", "tier": "other",
        "licence_id": "CC-BY-4.0", "licence_text": "TEST", "licence_url": "https://example.org/l", "source_url": "https://example.org",
        "retrieved_at": "2026-12-14", "attribution": "TEST", "loader": "keyword_mapping_text", "category": "term",
        "data_path": str(path), "data_sha256": hashlib.sha256(TEXT.encode("utf-8")).hexdigest(),
        "aliases": {"Testd Nirlekhan": "Testd Nirlekhana"},
    }


def test_loader_builds_approximate_proposed_entries(tmp_path):
    src = source(tmp_path)
    manifest = lx.build_lexicon(tmp_path / "lex", {"allowed_licences": ["CC-BY-4.0"], "sources": [src]})
    everything = lx.read_entries(tmp_path / "lex")
    entries = [e for e in everything if e.category == "term"]
    variants = [e for e in everything if e.category == "spelling_variant"]
    assert manifest["entry_count"] == len(everything) == len(entries) + len(variants) and len(entries) == 9
    assert {e.relation for e in entries} == {"approximate"} and {e.status for e in everything} == {"proposed"}
    assert {e.concept_id for e in entries if e.term == "Testd Nirlekhan"} == {"ayurveda:testd_nirlekhana"}
    assert all("row_status:" in e.note for e in entries)
    assert {e.relation for e in variants} == {"exact"}
    assert {(e.term, e.target_term) for e in variants if e.target_term == "Testa Kala"} == {
        ("Testa-Kala", "Testa Kala"), ("Thestha Kala", "Testa Kala"), ("Thestha-Kala", "Testa Kala")}


def test_spelling_rule_is_general():
    assert km.spelling_variants("Brahma Muhurta") == ["Brahma-Muhurta", "Brahma Muhurtha", "Brahma-Muhurtha"]
    assert km.spelling_variants("Swasthavritta") == ["Swastavritta"]   # 'th' → 't'; doubled 'tt' kept
    assert km.spelling_variants("Pitta") == [] and km.spelling_variants("Nasya") == []
    assert "Ritu anusara" in km.spelling_variants("Ritu-anusara")


def test_local_only_source_is_skipped_unless_asked(tmp_path):
    src = {**source(tmp_path), "scope": "local_only"}
    decisions = {"allowed_licences": ["CC-BY-4.0"], "sources": [src]}
    assert lx.build_lexicon(tmp_path / "public", decisions)["entry_count"] == 0
    assert lx.build_lexicon(tmp_path / "local", decisions, include_local=True)["entry_count"] > 0


def test_local_data_checksum_is_enforced(tmp_path):
    src = {**source(tmp_path), "data_sha256": "0" * 64}
    with pytest.raises(lx.LexiconError, match="SHA-256"):
        lx.build_lexicon(tmp_path / "lex", {"allowed_licences": ["CC-BY-4.0"], "sources": [src]})


def test_review_import_keeps_relation_and_logs_note(tmp_path):
    lx.build_lexicon(tmp_path / "lex", {"allowed_licences": ["CC-BY-4.0"], "sources": [source(tmp_path)]})
    exported = list(csv.DictReader(io.StringIO(lx.export_review_csv(lx.read_entries(tmp_path / "lex")))))
    originals = [row for row in exported if row["term"] == "Testa Kala"]
    for row in originals:
        row.update(decision="y", reviewer="TEST reviewer", date="2026-05-10", note="TEST owner-reported approval")
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(exported[0]))
    writer.writeheader()
    writer.writerows(originals)
    result = lx.import_review(tmp_path / "lex", buffer.getvalue(), imported_by="owner-reported")
    assert result["changed"] == 4 and result["unmatched"] == []
    entries = {(e.term, e.target_term): e for e in lx.read_entries(tmp_path / "lex")}
    approved = entries[("Testa Kala", "first keyword")]
    assert approved.status == "approved" and approved.relation == "approximate" and "TEST owner-reported approval" in approved.note
    assert entries[("Testb", "alpha")].status == "proposed"
    log = [json.loads(line) for line in (tmp_path / "lex" / "status_log.jsonl").read_text().splitlines()]
    assert {item["imported_by"] for item in log} == {"owner-reported"} and log[0]["note"] == "TEST owner-reported approval"


def test_review_import_refuses_second_review_sample_with_controls(tmp_path):
    lx.build_lexicon(tmp_path / "lex", {"allowed_licences": ["CC-BY-4.0"], "sources": [source(tmp_path)]})
    before = (tmp_path / "lex" / "lexicon.jsonl").read_bytes()
    sample = "sample_id,term,target_term,relation,decision,reviewer,date,note\ns1,Testa Kala,gamma,approximate,y,TEST,2026-12-15,\n"
    with pytest.raises(lx.LexiconError, match="sample_id"):
        lx.import_review(tmp_path / "lex", sample)
    assert (tmp_path / "lex" / "lexicon.jsonl").read_bytes() == before


def test_outputs_tool_on_synthetic_text(tmp_path):
    import importlib.util

    spec = importlib.util.spec_from_file_location("kmo", km.__file__.replace("rag/keyword_mapping.py", "tools/keyword_mapping_outputs.py"))
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    parsed = km.parse(TEXT)
    aliases = {"Testd Nirlekhan": "Testd Nirlekhana"}
    csv_text, counts = tool.review_rows(parsed, aliases, "TEST reviewer", "2026-05-10", {"Testd Nirlekhan"}, "TEST note")
    assert counts == {"approve_rows": 4, "kept_proposed_added": 4, "kept_proposed_excluded": 1}
    assert all(row["decision"] == "y" and row["relation"] == "approximate" for row in csv.DictReader(io.StringIO(csv_text)))
    proposals = {p["classical_term"]: p for p in tool.mapping_proposals(parsed, aliases, "test_src")}
    assert proposals["Testa Kala"]["proposed_label"] == "partial" and proposals["Testb / Testc"]["proposed_label"] == "unclear"
    assert proposals["Testd Nirlekhan"]["proposed_label"] == "direct" and proposals["Testd Nirlekhan"]["scope"] == tool.DIRECT_SCOPE
    assert all(p["status"] == "proposed" and p["label"] == "unclear" for p in proposals.values())
    terms = tool.classical_terms(parsed)
    assert terms[0]["pointers"][1] == {**terms[0]["pointers"][1], "status": "proposed", "verified": False}
    assert tool.main(["--data", str(tool.ROOT / "README.md"), "--out", str(tmp_path), "--source-id", "x",
                      "--reviewer", "r", "--review-date", "d"]) == 2


def test_demo_query_rules_are_fixed_and_use_part1_only():
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
    import demo_fetch as d

    assert d.search_terms("non-alcoholic thing (NAT)") == ["non-alcoholic thing", "NAT"]
    assert d.search_terms("headache (e.g., inner)") == ["headache", "inner"]
    rows = {name: row for row in km.parse(TEXT)["part1"] for name in row["names"]}
    single = d.build_query({"kind": "single", "rows": ["Testa Kala"], "extra_keywords": ["extra"], "guard": ["G1", "G2"]}, rows)
    assert single == ('TITLE_ABS:("Testa Kala") OR (TITLE_ABS:("first keyword" OR "second keyword" OR "inner" OR '
                      '"biofilm / microbial load" OR "a and b" OR "extra") AND TITLE_ABS:(G1 OR G2))')
    pair = d.build_query({"kind": "pair", "rows": ["Testb"], "y_terms": ["thing (TH)"]}, rows)
    assert pair == 'TITLE_ABS:("Testb" OR "Testc" OR "TEST added") AND TITLE_ABS:("thing" OR "TH")'
    assert "Testaa" not in single  # PART2 spellings are never used
