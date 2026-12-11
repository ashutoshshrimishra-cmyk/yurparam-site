"""Regression tests for the commercial-reuse licence gate on Europe PMC full text."""

from __future__ import annotations

import pytest

import build_index as b
from conftest import FakeResponse

JATS = """<?xml version="1.0"?>
<article xmlns:xlink="http://www.w3.org/1999/xlink">
  <front><article-meta>
    <permissions><license license-type="open-access" xlink:href="{href}"><p>{text}</p></license></permissions>
    <abstract><p>Full-text abstract about Panchakarma outcomes.</p></abstract>
  </article-meta></front>
  <body><sec><title>Methods</title><p>Body text that must only be indexed under a reusable licence.</p></sec></body>
</article>"""


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        (("cc by",), "CC-BY"),
        (("CC BY 4.0",), "CC-BY"),
        (("http://creativecommons.org/licenses/by/4.0/",), "CC-BY"),
        (("This is an open access article under the Creative Commons Attribution License",), "CC-BY"),
        (("cc by-sa",), "CC-BY-SA"),
        (("https://creativecommons.org/licenses/by-sa/3.0/",), "CC-BY-SA"),
        (("cc0",), "CC0-1.0"),
        (("https://creativecommons.org/publicdomain/zero/1.0/",), "CC0-1.0"),
        (("cc by-nc",), None),
        (("cc by-nc-sa",), None),
        (("cc by-nc-nd",), None),
        (("cc by-nd",), None),
        (("http://creativecommons.org/licenses/by-nc/4.0/",), None),
        (("Creative Commons Attribution-NonCommercial 4.0 International",), None),
        (("Creative Commons Attribution-NoDerivatives 4.0",), None),
        # A deny term anywhere rejects the set, even if another value looks reusable.
        (("cc by", "http://creativecommons.org/licenses/by-nc-nd/4.0/"), None),
        (("open-access",), None),
        (("",), None),
        ((None,), None),
    ],
)
def test_classify_reuse_license(values, expected):
    assert b.classify_reuse_license(*values) == expected


def record(license_value):
    return {
        "id": "PMC1",
        "source": "PMC",
        "pmcid": "PMC1",
        "pmid": "1",
        "title": "Panchakarma trial",
        "abstractText": "Search abstract only.",
        "isOpenAccess": "Y",
        "license": license_value,
        "pubYear": "2024",
    }


def session_returning(fake_session, href, text):
    return fake_session(lambda url, params: FakeResponse(JATS.format(href=href, text=text)))


def test_reusable_full_text_is_indexed(fake_session):
    session = session_returning(fake_session, "http://creativecommons.org/licenses/by/4.0/", "CC BY")
    paper = b.record_to_paper(record("cc by"), session, timeout=5)
    assert paper.content_source == "europe_pmc_oa_fulltext_xml"
    assert paper.reuse_license == "CC-BY"
    assert any("Body text" in section.text for section in paper.sections)
    assert paper.retrieved_at


def test_nc_record_licence_skips_download(fake_session):
    session = session_returning(fake_session, "http://creativecommons.org/licenses/by/4.0/", "CC BY")
    paper = b.record_to_paper(record("cc by-nc"), session, timeout=5)
    assert session.calls == []
    assert paper.content_source == "abstract_metadata"
    assert [section.text for section in paper.sections] == ["Search abstract only."]
    assert paper.reuse_license is None
    assert paper.license == "cc by-nc"


def test_nc_licence_inside_jats_discards_body(fake_session):
    session = session_returning(
        fake_session, "http://creativecommons.org/licenses/by-nc-nd/4.0/", "Creative Commons BY-NC-ND"
    )
    paper = b.record_to_paper(record("cc by"), session, timeout=5)
    assert len(session.calls) == 1
    assert paper.content_source == "abstract_metadata"
    assert all("Body text" not in section.text for section in paper.sections)
    assert paper.reuse_license is None
    assert "by-nc-nd" in paper.license


def test_unknown_licence_falls_back_to_abstract(fake_session):
    session = fake_session(
        lambda url, params: FakeResponse(
            JATS.replace('<license license-type="open-access" xlink:href="{href}"><p>{text}</p></license>', "")
        )
    )
    paper = b.record_to_paper(record(None), session, timeout=5)
    assert paper.content_source == "abstract_metadata"
    assert paper.reuse_license is None


def test_old_checkpoint_schema_requires_fresh(tmp_path, fake_session):
    (tmp_path / "checkpoint.json").write_text(
        '{"schema_version": "1.0", "query": "q", "next_cursor_mark": "*", "complete": false}'
    )
    with pytest.raises(ValueError, match="--fresh"):
        b.fetch_corpus(tmp_path, "q", 10, 10, fake_session(lambda u, p: FakeResponse("{}")), 5, fresh=False)
