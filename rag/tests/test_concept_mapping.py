"""Concept mapping: proposals stay 'unclear' and hidden until a reviewer approves. TEST DATA only."""

from __future__ import annotations

import csv
import io

import pytest

import concept_mapping as cm
import lexicon as lx
import query_rules as qr
from test_lexicon_and_query import make_entry


def review_csv(rows):
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=cm.REVIEW_COLUMNS)
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()


def test_proposals_default_to_unclear_and_are_not_shown():
    item = cm.propose("TESTnidra", "TEST sleep", "direct", "ayurparam")
    assert item["status"] == "proposed" and item["label"] == "unclear" and item["proposed_label"] == "direct"
    assert cm.propose("a", "b", "nonsense")["proposed_label"] == "unclear"
    assert cm.displayable([item]) == []


def test_model_can_only_propose():
    proposals = cm.propose_from_model(lambda c, m: {"label": "direct", "reason": "TEST reason"}, [("TESTagni", "TEST digestion")])
    assert proposals[0]["proposed_by"] == "ayurparam" and proposals[0]["status"] == "proposed"
    assert cm.displayable(proposals) == []


def test_lexicon_entries_become_proposals_with_hints():
    entries = [make_entry("TESTterm", "TEST target", relation="exact"),
               make_entry("TESTroga", "TEST disease", relation="exact", category="disease_bridge")]
    proposals = cm.from_lexicon(entries)
    assert [p["proposed_label"] for p in proposals] == ["direct", "unclear"]
    assert all(p["status"] == "proposed" for p in proposals)


def test_reviewer_import_approves_and_bridges_are_shown(tmp_path):
    proposal = cm.propose("Nidra", "sleep", "direct", "lexicon:test")
    rows = list(csv.DictReader(io.StringIO(cm.export_review_csv([proposal]))))
    rows[0].update(label="partial", decision="approve", reviewer="TEST", date="2026-12-14")
    log = tmp_path / "concept_mappings" / "log.jsonl"
    assert cm.import_review(review_csv(rows), log)["approved"] == 1
    reviewed = cm.load_reviewed(log)
    shown = cm.displayable(reviewed)
    assert shown == [{**shown[0], "classical_term": "Nidra", "modern_term": "sleep", "label": "partial",
                      "text_key": "concept.label.partial"}]
    config = {"evidence_tiers": {"question_stopwords": ["what", "is", "about"]}}
    assert cm.bridges_for("What is nidra about", reviewed, config)[0]["label"] == "partial"
    assert cm.bridges_for("agni", reviewed, config) == []
    rows[0].update(decision="reject", date="2026-12-15")
    cm.import_review(review_csv(rows), log)
    assert cm.displayable(cm.load_reviewed(log)) == []          # latest decision wins


@pytest.mark.parametrize(
    ("change", "message"),
    [({"decision": "maybe"}, "approve or reject"), ({"label": "same"}, "needs a label"),
     ({"reviewer": ""}, "reviewer and date"), ({"modern_term": "other"}, "does not match")],
)
def test_invalid_review_rows_import_nothing(tmp_path, change, message):
    proposal = cm.propose("Nidra", "sleep")
    row = {**{k: proposal.get(k) or "" for k in cm.REVIEW_COLUMNS}, "label": "partial", "decision": "approve",
           "reviewer": "TEST", "date": "2026-12-14", **change}
    log = tmp_path / "log.jsonl"
    with pytest.raises(cm.MappingError, match=message):
        cm.import_review(review_csv([row]), log)
    assert not log.exists()


def test_research_api_shows_only_approved_bridges():
    import asyncio

    import research_api as ra
    from test_research_api import CLASSICAL, LANES, FakeIndex

    config = qr.load_query_config()
    approved = {**cm.propose("early waking", "fatigue"), "status": "approved", "label": "partial", "reviewer": "TEST", "date": "x"}
    proposed = cm.propose("fatigue", "TEST other", "direct", "ayurparam")
    out = asyncio.run(ra.answer_question(
        "early waking fatigue", index=ra.LaneOverrideIndex(FakeIndex(), LANES), lexicon=lx.Lexicon([], config["lexicon"]),
        query_config=config, citation_index=ra.citation_index_from_chunks(CLASSICAL), concept_mappings=[approved, proposed]))
    assert [b["label"] for b in out["concept_bridges"]] == ["partial"]
