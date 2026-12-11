"""The pinned AyurParam paper must come from arXiv for an exact version, never from local text."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import build_index as b
from conftest import FakeResponse

ATOM = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <id>http://arxiv.org/abs/{versioned}</id>
    <title>Fetched Title</title>
    <updated>2026-10-08T06:52:47Z</updated>
    <published>2025-11-04T08:53:21Z</published>
    <summary>API abstract for this version.</summary>
    <author><name>First Author</name></author>
    <author><name>Second Author</name></author>
  </entry>
</feed>"""

OAI = """<?xml version="1.0"?>
<OAI-PMH xmlns="http://www.openarchives.org/OAI/2.0/"><GetRecord><record><metadata>
  <arXiv xmlns="http://arxiv.org/OAI/arXiv/"><license>{license}</license></arXiv>
</metadata></record></GetRecord></OAI-PMH>"""

HTML = """<html><body>
<div class="ltx_abstract"><p>Fetched abstract text.</p></div>
<section><h2>Model</h2><p>Fetched model section.</p></section>
<section><h2>References</h2><p>Should be dropped.</p></section>
</body></html>"""

REGISTRY = Path(__file__).resolve().parents[1] / "pinned_sources.json"


def arxiv_handler(versioned="2511.02374v2", license_url="http://creativecommons.org/licenses/by/4.0/", html=HTML):
    def handler(url, params):
        if url == b.ARXIV_ATOM_API:
            return FakeResponse(ATOM.format(versioned=versioned))
        if url == b.ARXIV_OAI_API:
            return FakeResponse(OAI.format(license=license_url))
        if url.startswith("https://arxiv.org/html/"):
            return FakeResponse(html)
        return FakeResponse("", status_code=404)

    return handler


def test_registry_stores_identifiers_not_claims():
    registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
    assert registry["schema_version"] == b.SCHEMA_VERSION
    (spec,) = registry["sources"]
    assert spec["arxiv_id"] == "2511.02374"
    assert spec["arxiv_version"] == "v2"
    for forbidden in ("title", "authors", "year", "citation_count", "fallback_summary", "license", "doi"):
        assert forbidden not in spec, forbidden


def test_pinned_paper_uses_fetched_metadata_version_and_retrieved_at(fake_session):
    session = fake_session(arxiv_handler())
    (paper,) = b.load_pinned_papers(REGISTRY, session, timeout=5)

    assert paper.title == "Fetched Title"
    assert paper.author_string == "First Author, Second Author"
    assert paper.year == 2025
    assert paper.source_version == "v2"
    assert paper.retrieved_at and paper.retrieved_at.endswith("+00:00")
    assert paper.source_url == "https://arxiv.org/abs/2511.02374v2"
    assert paper.doi == "10.48550/arXiv.2511.02374"
    assert paper.license == "http://creativecommons.org/licenses/by/4.0/"
    assert paper.reuse_license == "CC-BY"
    assert paper.is_pinned and paper.content_source == "arxiv_oa_html"
    assert [section.name for section in paper.sections] == ["Abstract", "Model"]

    requested = {url: params for url, params in session.calls}
    assert requested[b.ARXIV_ATOM_API] == {"id_list": "2511.02374v2"}
    assert "https://arxiv.org/html/2511.02374v2" in requested


def test_wrong_version_from_arxiv_fails(fake_session):
    with pytest.raises(RuntimeError, match="2511.02374v2"):
        b.load_pinned_papers(REGISTRY, fake_session(arxiv_handler(versioned="2511.02374v1")), timeout=5)


def test_network_failure_has_no_local_fallback(fake_session):
    session = fake_session(lambda url, params: FakeResponse("", status_code=503))
    with pytest.raises(RuntimeError, match="--no-pinned-sources"):
        b.load_pinned_papers(REGISTRY, session, timeout=5)


def test_non_reusable_licence_is_rejected(fake_session):
    handler = arxiv_handler(license_url="http://creativecommons.org/licenses/by-nc-nd/4.0/")
    with pytest.raises(RuntimeError, match="not commercially reusable"):
        b.load_pinned_papers(REGISTRY, fake_session(handler), timeout=5)


def test_registry_schema_must_match(tmp_path, fake_session):
    old = tmp_path / "pinned.json"
    old.write_text(json.dumps({"schema_version": "1.0", "sources": []}))
    with pytest.raises(ValueError, match="schema"):
        b.load_pinned_papers(old, fake_session(arxiv_handler()), timeout=5)


def test_api_abstract_used_when_html_has_none(fake_session):
    html = HTML.replace('<div class="ltx_abstract"><p>Fetched abstract text.</p></div>', "")
    (paper,) = b.load_pinned_papers(REGISTRY, fake_session(arxiv_handler(html=html)), timeout=5)
    assert paper.sections[0].name == "Abstract"
    assert paper.sections[0].text == "API abstract for this version."


def test_html_abstract_is_not_duplicated(fake_session):
    (paper,) = b.load_pinned_papers(REGISTRY, fake_session(arxiv_handler()), timeout=5)
    abstracts = [section.text for section in paper.sections if section.name == "Abstract"]
    assert abstracts == ["Fetched abstract text."]
