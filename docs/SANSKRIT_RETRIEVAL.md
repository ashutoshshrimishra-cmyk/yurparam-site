# Sanskrit-aware retrieval (classical pilot)

Pilot scope: Carakasaṃhitā, Sūtrasthāna 1 (Dīrghañjīvitīya), SARIT only. Code: `rag/caraka_verse_table.py` (table), `rag/sanskrit_search.py` + `rag/sanskrit_search_config.json` (search), `rag/verse_review.py` (reviewer loop). Tests: `rag/tests/test_caraka_pilot.py`.

## Verse table (what users see)

Built from the pinned SARIT file (commit + SHA-256 in `rag/caraka_pilot_config.json`; a different hash is refused). One row per verse or prose unit:

| Field | Content |
|---|---|
| `work`, `sthana`, `adhyaya`, `verse_number` | `verse_number` exactly as the source ID: `Ca.1.1.3ab/cd` → `3`, `Ca.1.1.66.1` → `66.1`. No renumbering. |
| `unit_type` | `verse` (TEI `<lg>/<l>`) or `prose` (`<p>`) as SARIT marked it |
| `text_iast` | SARIT text, NFC, labels and notes removed. Checked against an independent re-extraction from the raw TEI; any difference stops the build. |
| `text_deva` | Machine transliteration (indic_transliteration, MIT). Kept only if Devanagari → IAST gives back exactly `text_iast`. Daṇḍas `/`, `//` → `।`, `॥`; SARIT's avagraha marker `o 'a` → `ोऽ`. Not the printed page. |
| `variant_note`, `edition_footnotes`, `footnote_anchors_removed` | Editor's notes and removed `&` anchors, kept apart from the text |
| `bracketed`, `bracketed_lines`, `flags` | Parentheses/brackets in the source, sub-numbered verses, apostrophes that are not the avagraha marker (Devanagari then not shown) |
| `source_url`, `source_page_url`, `source_commit`, `source_sha256`, `retrieved_at`, `licence`, `attribution`, `edition` | Provenance on every row |

The table holds third-party text. It is written outside the repo (default `/projects/sandbox/caraka_pilot/out/`). Verse text shown to users comes only from this table, never from a model.

### Sū 1 counts (measured 12 Dec 2026)

| | Source (TEI chapter) | Table |
|---|---|---|
| Distinct verse numbers | 141 (1–140, no gaps, plus 66.1) | 141 rows |
| `<lg>` / `<p>` | 139 / 2 | 139 verse / 2 prose |
| `<l>` with ID / empty `<l/>` | 280 / 4 | — |
| `<note>` | 7 | 7 rows with `variant_note` |
| Footnote anchors `&` | 1 (92cd) | 1 row flagged |
| Bracketed | 66.1 (parentheses unbalanced per line in the e-text) | 1 row flagged |
| Apostrophes not the avagraha marker | — | 5 rows (34, 68, 82, 124, 131): Devanagari not shown |
| Devanagari round trip | — | 141 / 141 exact |
| Independent text check | — | 141 / 141 identical |

## What is indexed

All matching runs on a **match key** built the same way for verses and queries:
NFC → Devanagari to IAST → casefold → IAST folded to common romanisation (ś/ṣ → sh, ṛ → ri, long vowels short) → spaces and punctuation removed → spelling rules (w→v, chh/ch→c, sh→s, ee/ii→i, oo/uu→u, aa→a) → m/n before a consonant → n (anusvāra vs. nasal spelling) → doubled letters collapsed. Each verse is keyed twice: with SARIT's restored vowel (`'a`) and with it elided as printed.

These are spelling and script conventions. **No Sanskrit grammar or sandhi rule is written here.** Removing spaces is what lets a joined query (`jivitamanvicchanbharadvaja`) meet spaced text and the reverse.

| Layer | How | Status |
|---|---|---|
| a. Exact normalised text | query key is a substring of a verse key (min 5 characters) → `match.type = exact`, score 1.0 | on |
| b. Character n-grams | sizes 3 and 4 (config); score = IDF-weighted share of the query's n-grams found in the verse, averaged over sizes; kept if ≥ 0.55 and ≥ 3 grams → `match.type = n-gram` | on |
| c. Lemma / sandhi split | — | **off.** No licence-verified data covers Caraka: OliverHellwig DCS dropped by the owner (11 Dec), ambuda-org/dcs has no Caraka file, and the Sanskrit split tools we know of are trained on DCS. Not replaced by hand-written rules. |
| Dense (e5) | — | not used in the pilot; the main index (`unified_index.py`) still has it |

Merge rule: exact hits first (in text order), then n-gram hits by score, ties by text order. Scores carry `score_scope: classical-verse` and are never compared with modern results.

## Query side

- `query_rules.validate_query`, `detect_language` (en / hi / sa-Deva / sa-IAST / hinglish / mixed) and `emergency_check` (an emergency query returns no verses).
- Devanagari, IAST and Hinglish reach the same key without lexicon help.
- Lexicon expansions (M4) with status `proposed` or `approved` are searched as a separate **expanded** group; the automatic transliteration expansion is skipped (the key already covers it). Each expanded card shows the term, status, relation and source. Anything not `approved` is labelled `possibly_related`; classical ↔ modern pairs are never shown as equal.

## Evidence card

`reference` (work, sthāna, adhyāya, verse_number, display label such as "Ca. Sū. 1.3"), `text.iast`, `text.devanagari` (or null with the reason), `source_url` (GitHub permalink to the exact line at the pinned commit), `source_page_url`, `licence`, `attribution`, `match` (type, score, scope, query variant), `expansion` (with status), `review`, `flags` (`verification_status:unverified` until a reviewer says ok). A row without reference or source link raises `CardError` and is listed in `dropped`, never shown. For `audience=public`, nothing is shown unless the lane is `cleared` + `redistribution_allowed` **and** `public_output` is on (both off now).

## Reviewer loop

`python rag/verse_review.py export --table …/verse_table.jsonl --out sample.csv` writes 20 seeded random verses (reference, IAST, machine Devanagari, link). The reviewer fills `decision` ok/error, `error_note` (required for error), `reviewer`, `date`. `import` validates every row (nothing is imported if one row is bad) and appends to an append-only log. The latest decision per row wins; `error` rows are hidden from search; an `ok` for text that changed later becomes `stale`.

## Not done / not verified

- Retrieval quality has no gold set; the example queries in the tests are hand-picked.
- English queries ("long life") find nothing unless a lexicon entry maps them to a Sanskrit term; there is no translation layer.
- Only Sū 1. The parser handles all of Caraka, but the independent text check and counts were only run on Sū 1.
- Not yet wired into `agents.py` / the unified index; that needs the licence decision and M2 (API).
- No reviewer has checked any verse yet.
