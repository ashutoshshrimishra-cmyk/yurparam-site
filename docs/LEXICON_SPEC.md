# Lexicon specification (M4)

Status 12 Dec 2026, beta. Code: `rag/lexicon.py`, `rag/text_normalize.py`, `rag/query_rules.py`. Source decisions: `rag/lexicon_sources.json`. Owner brief: `docs/AGENT_SPEC.md` ("M4 owner brief").

## Entry schema

`{id, term, script (Deva|IAST|Latn|ASCII-fold), language, concept_id, relation (exact|broader|narrower|related|approximate), target_term, source_id, source_name, source_url, source_licence, licence_url, attribution, tier, retrieved_at, status (proposed|approved|rejected), reviewer, reviewed_at, note, category}`

- `id` is a deterministic hash of source, term, target and relation.
- `category` is `plant_name`, `term` or `disease_bridge`. A `disease_bridge` (modern ↔ classical disease) is refused unless `relation` is `approximate`, until a reviewer changes it.
- All text is NFC. Every entry must carry its source, URL, licence and `retrieved_at`, or the build fails.

## Statuses and display

| Status | Set by | Used for query expansion | UI style (`display.style`) | Text key |
|---|---|---|---|---|
| `proposed` | every source load | yes (config `use_proposed_for_recall`) | `suggestion` | `lexicon.suggestion`: "Suggestion from {source} - not yet reviewed by an expert" |
| `approved` | reviewer CSV import only | yes | `concept_bridge` | `lexicon.concept_bridge`, or `lexicon.possibly_related` when `relation` is `approximate` |
| `rejected` | reviewer CSV import only | no | never shown | — |

- `display.is_equivalence` is true only for an `approved` entry with `relation: exact` that is not a disease bridge.
- `match_score` is a rank aid. Every suggestion carries "rank aid only; not a probability of correctness", and the score must not be shown as a percentage.
- i18n strings live in `rag/i18n/en.json` (owner wording, verbatim) and `rag/i18n/hi.json` (agent draft, needs owner review).

## Import / export flow

1. `python rag/lexicon.py build --out DIR` checks each source in `lexicon_sources.json`. Only `decision: load` sources with an allow-listed licence are loaded; any NC or ND licence is refused even if it is added to the allow-list. The build writes `lexicon.jsonl`, `lexicon_manifest.json` (counts per source and status, SHA-256) and `review_queue.jsonl`.
2. `python rag/lexicon.py export-review --lexicon DIR --out review.csv` exports all `proposed` entries. The template is `docs/reviewer_lexicon_template.csv`.
3. The reviewer fills `decision` (y / n / partial), `reviewer` and `date`, and may correct `relation`.
4. `python rag/lexicon.py import-review --lexicon DIR --csv review.csv` is the **only** path to `approved` or `rejected`. Each change is appended to `status_log.jsonl` with old and new status, relation, reviewer, review date, import time and the CSV's SHA-256. Malformed rows stop the import.

## Matching and best-match ranking

- Forms: NFC; Devanagari ↔ IAST via `indic_transliteration` (MIT, verified on PyPI); ASCII fold (`ś`/`ṣ` → `sh`, `ṛ` → `ri`); and a loose key that merges w/v, sh/s, ch/c and doubled vowels, and drops a final schwa or visarga. `अश्वगन्धा`, `aśvagandhā`, `Ashwagandha` and `ashvagandha` all give `asvagandh`.
- Match tiers: exact (NFC, casefold) > normalised (loose key) > fuzzy (edit distance ≤ 1, or ≤ 2 for keys of 9+ characters; none for keys under 5 characters, all from config).
- Order: match tier > source authority tier (config `source_tiers`: WHO/ICD 1 > NAMASTE 2 > others 3) > number of independent sources agreeing on the concept > edit distance > id. Top N comes from config (5).
- A plant's `concept_id` is its botanical name, so sources that list the same plant agree.
- Contradictions are never resolved silently. When a term points to different concepts, the build writes a `review_queue.jsonl` item: `sources_differ` across sources, `ambiguous_within_source` within one. At query time `sources_differ()` reports it in `explain.sources_differ`.

## Sources and licence decisions (verified 12 Dec 2026)

| Source | Owner / institution | Coverage | Script | Licence (as read) | Decision |
|---|---|---|---|---|---|
| Amidha Ayurveda Herb Database v2.0 | Sparsh Varshney (individual); Zenodo DOI 10.5281/zenodo.17475351 | 360 medicinal plants: name, botanical name, English name, Sanskrit synonyms (also indications and properties, **not loaded**) | ASCII romanisation only | CC BY 4.0 (README + LICENSE legal code), [github](https://github.com/sciencewithsaucee-sudo/herb-database), commit `1cabe83b`, `herb.json` SHA-256 `93a7dd1f…4140` | **Loaded** as `proposed`. Caveat: the compiler does not state the underlying sources of the names. |
| WHO international standard terminologies on Ayurveda (2022) | WHO | 3,617 terms (4,258 with synonyms), per the IRIS abstract | English, Sanskrit | IRIS `dc.rights`: CC BY-NC-SA 3.0 IGO ([record](https://iris.who.int/handle/10665/365543)) | **Blocked** (NC). Not downloaded. |
| ICD-11 Traditional Medicine chapter (TM2) + ICD-11 mappings | WHO | TM2 disorders and patterns | English | CC BY-ND 3.0 IGO ([ICD API licence page](https://icd.who.int/icdapi/docs2/license/)); the API needs registered credentials | **Blocked** (ND: mappings are adaptations). Not downloaded. |
| NAMASTE portal: morbidity codes and Standardised Ayurveda Terminologies | Ministry of Ayush | Morbidity codes (e.g. "पाण्डुरोगः (pāṇḍurogaḥ) — Anaemia disorder (TM2)" on the home page) and SAT-A…D terms | Devanagari, IAST, English | **No licence or terms found**; footer: "Website content owned by Ministry of Ayush, Government of India". Data served only via portal JavaScript. | **Review**: not scraped; needs an owner decision or written permission. |
| AI4Bharat Indic-Glossaries | AI4Bharat (aggregator of IndoWordNet, Bharatavani, CSTT, OSF, NLPC, Anuvaad) | General glossaries, e.g. 852,324 English–Hindi and 130,042 English–Sanskrit pairs | Indic + English | Datasets declared CC BY 4.0 by the aggregator; the upstream sources' own terms not verified | **Review**: not downloaded. |
| GitHub projects bundling NAMASTE / ICD-11 data (`Not-Buddy/CodeVedas_SIH`, `bhusareMayur/Namaste-ICD11`) | individuals | NAMASTE ↔ ICD-11 mappings | mixed | Code MIT or none; no licence for the Ministry or WHO data | **Blocked** |
| Ayurwiki (`hpnadig/ayurwiki`) | H. P. Nadig | Herbs and practices wiki | English | No licence in the repository | **Review** |
| Āyurjñānam, IIT Kanpur | IIT Kanpur | Classical corpus | Devanagari | CC BY-NC-SA 4.0 (owner-verified) | **Blocked** (NC) |
| Wisdomlib glossary | Wisdomlib | Glossary pages | — | Viewer site | **Blocked** (link only, never scraped) |

## Counts actually built (12 Dec 2026)

`python rag/lexicon.py build` produced:
- 2,004 entries, all `proposed`, all from `amidha_herb_database_v2`;
- 347 concepts (360 plants; 13 pairs share a botanical name);
- relations: 2,004 `exact`; scripts: 2,004 `ASCII-fold`; 0 Devanagari or IAST entries;
- 0 approved, 0 rejected;
- 122 review-queue items, all `ambiguous_within_source`. Example: the synonym "Amrita" is listed for both Giloy (*Tinospora cordifolia*) and Haritaki (*Terminalia chebula*).

The built lexicon is not committed (third-party data in a public repository; publishing needs owner approval). Rebuild it with the command above; the source data URL is pinned to a commit and its checksum is verified.

## Limits

- No disease, dosha or concept terminology is loaded. The only clearly reusable source is a plant-name list. WHO ISTA, ICD-11 TM2 and NAMASTE would provide that terminology but are blocked or under review.
- English and Hinglish words for common concepts ("sleep", "neend") have no lexicon mapping.
