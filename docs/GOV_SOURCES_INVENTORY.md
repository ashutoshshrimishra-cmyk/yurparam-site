# Government research sources: what was actually verified, 2026-12-25

Checked from this cloud container. The machine-readable form is `rag/research_sources.json`; `rag/tests/test_research_sources.py` holds the rule below so a later change cannot quietly break it.

**No government source was harvested. Of the sources listed here, only Europe PMC has a published API.**

> **Update, 2026-12-26.** Still true of every source in this table. Four research sources *outside* it — PubMed
> (E-utilities), Crossref, OpenAlex and the classical TEI editions — do publish APIs, and each has now been fetched
> from for real and its records stored: see `docs/SOURCE_HARVEST_REPORT.md` and `tools/harvest_sources.py`. The
> verdicts below were re-probed in that run and none changed. CCRAS fails TLS verification
> (`self-signed certificate in certificate chain`) and DRAVYA answers `TLSV1_UNRECOGNIZED_NAME`; verification was
> again not disabled to get past either.

| Source | Reachable | Published API | Verdict today |
|---|---|---|---|
| **Europe PMC** | REST on `www.ebi.ac.uk` works | **Yes**, documented | **Already integrated** (the modern lane). The `europepmc.org` front end answers 403 to automated clients; that is expected and irrelevant — the REST service is the documented route. |
| **AYUSH Research Portal** (`arp.ayush.gov.in`) | Yes | **No** | Manual link only. See below. |
| **NAMASTE** (`namaste.ayush.gov.in`) | Yes | **No** on the landing page | Manual link. Terminology and manual pages not yet read in detail. |
| **CTRI** (`ctri.nic.in`) | Search page yes, root redirects to login | **No** | **Excluded from automation.** See below. |
| **e-Charak** (`echarak.ayush.gov.in`) | Yes | **No** | Recommend exclusion: a trading and sector portal, not research evidence. |
| **CCRAS** (`ccras.nic.in`) | **No** — TLS chain does not verify | Unknown | Blocked. `docs/CCRAS_STATUS.md`. |
| **DRAVYA** (`dravya.ccras.res.in`) | **No** — connection failed | Unknown | Blocked. |

## The two findings that decide what may be built

**The AYUSH Research Portal has no API, but it does have internal endpoints.** Its public advance-search page submits a GET to `/arp/View_Res_Landing_Url` with the fields `jsonData`, `keyword`, `keyword_string`, `medicalsystem`, `rp6`, `rpreportname`, `rptypeReport`, `search`; and its own script `admin/js/Research_Portal/researchlanding.js` names `getFilter_Search_dataCount_home_page`, `getFilter_Search_data_home1`, `advance_search_home1` and `getCategoryBySystem`. It would be easy to call these. **It would also be wrong**: a search page is not an API, and these are the site's own interface, not something the Ministry published for reuse. Nothing is called until they have been asked.

**CTRI is off limits to automation.** Its advance-search form carries a `csrf_token` and an `__ncforminfo` anti-automation token. Automating it means working around an access control, which the brief forbids. A CTRI number found in a publication may be linked to; the registry may not be harvested.

## The rule now enforced in the test suite

> A source may be marked `integrated` only if its `api_status` is `documented_public_api`, and it must then name both an `api_base` and `api_docs`. A source that is not integrated must name a `next_step` and must not carry an `api_base` at all. A source recorded as unreachable may not also carry observations of its pages.

Today exactly one source passes that bar: Europe PMC. The test asserts that too, so adding a second one is a deliberate act with a visible diff.

## What to ask for, and from whom

1. **Ministry of AYUSH** — API or bulk-metadata access to the Research Portal, and whether the NAMASTE terminology list may be reused, under what terms. Non-commercial research index; say so.
2. **CCRAS** — the clinical and literary research project lists in any machine-readable form, and the DRAVYA plant data.
3. **CTRI** — whether registry metadata is available for research reuse.

Record each answer in `rag/research_sources.json` next to the source it concerns. Until an answer arrives, the honest UI wording is "manual search link", not "integrated".

## Note on the two unreachable hosts

`ccras.nic.in` and `dravya.ccras.res.in` failed from **this** container. That is evidence about this network path, not proof that the sites are down — both may well be fine from an ordinary connection. Certificate verification was not disabled to get past the CCRAS failure.
