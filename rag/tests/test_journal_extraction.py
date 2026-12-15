"""Journal name extraction from Europe PMC records (lite and core result shapes)."""

from __future__ import annotations

import pytest

import build_index as b
from conftest import FakeResponse


def record(**extra):
    base = {
        "id": "1",
        "source": "MED",
        "pmid": "1",
        "title": "Panchakarma trial",
        "abstractText": "Abstract.",
        "pubYear": "2024",
    }
    base.update(extra)
    return base


@pytest.mark.parametrize(
    ("extra", "expected"),
    [
        ({"journalTitle": "  J Ayurveda\n Integr Med "}, "J Ayurveda Integr Med"),
        ({"journalInfo": {"journal": {"title": " Phytomedicine  "}}}, "Phytomedicine"),
        (
            {"journalTitle": "Top Level", "journalInfo": {"journal": {"title": "Nested"}}},
            "Top Level",
        ),
        ({"journalTitle": "  ", "journalInfo": {"journal": {"title": "Nested"}}}, "Nested"),
        ({}, None),
        ({"journalInfo": {}}, None),
        ({"journalInfo": {"journal": {"title": "  "}}}, None),
        ({"journalInfo": None}, None),
    ],
)
def test_extract_journal(extra, expected):
    assert b.extract_journal(record(**extra)) == expected


def test_record_to_paper_reads_core_journal_info(fake_session):
    session = fake_session(lambda url, params: FakeResponse(""))
    paper = b.record_to_paper(
        record(journalInfo={"journal": {"title": "Phytomedicine"}}), session, timeout=5
    )
    assert paper.journal == "Phytomedicine"


def test_record_to_paper_reads_lite_journal_title(fake_session):
    session = fake_session(lambda url, params: FakeResponse(""))
    paper = b.record_to_paper(record(journalTitle="J Ethnopharmacol"), session, timeout=5)
    assert paper.journal == "J Ethnopharmacol"


def test_record_to_paper_without_journal_is_none(fake_session):
    session = fake_session(lambda url, params: FakeResponse(""))
    assert b.record_to_paper(record(), session, timeout=5).journal is None
