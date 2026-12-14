# Owner-supplied data (private repository only)

Licence id: **OWNER-PROVIDED**. Project content supplied by the repository owner; internal use; not redistributed.
Approved by the owner on 2026-12-14. Do not copy these files into a public repository, a public Space or a public release.
The lexicon source that reads this folder has `scope: local_only`, so `lexicon.build_lexicon` skips it unless `include_local=True`. The public Space never loads it.

| File | What it is |
|---|---|
| `anvesha_demo_keyword_mapping_v1.txt` | ANVESHA Demo Keyword Mapping, as pasted by the owner (consolidated file dated 2026-12-14). SHA-256 `b1a1c7d5cce335d72bbbdd25ec007d5de9fcdb41b05c11054f2a629e0a9aec39`. Lexicon source `anvesha_demo_keywords_v1`. |
| `outputs/review_part1_original.csv` | Reviewer CSV: decision `y` for STATUS O rows except "Ritu-anusara Ahara-Vihara". Reviewer "Dr. Apurva (ITRA Jamnagar, PhD)", date 2026-05-10, owner-reported. The approval covers the original keyword document. Keywords added later inside original rows are not individually marked. |
| `outputs/concept_mapping_proposals.jsonl` | Part 3 labels as **proposed** mapping labels (P = partial, D = direct with scope note, others unclear). The file author's suggestion, not a reviewer decision. |
| `outputs/classical_search_terms.json` | Part 2 chapter pointers and spelling variants: proposed classical-side search terms only, never verified references. |
| `demo_topics_run*.json` | Demo fetch topic specs (`tools/demo_fetch.py`). Run 3 uses the run 1 topics with `--spelling-variants`. |
| `demo_runs/*_search_log.json` | Europe PMC demo fetch logs: query, date, database, hit count and a screening decision per fetched item. |
| `demo_runs/*_rank_test*.json`, `rank_test.py` | Rank test results for PMID 23781653 (query "Brahma Muhurta") and the script used. Local = lexicon with this source; public = the Space lexicon (this source skipped). |
| `review/second_review_sample_v2.csv` + `_INSTRUCTIONS.txt` | Second-review sample: the rows still proposed plus control items, shuffled. Built by `anvesha_modules/second_review_sample.py`. The key (which rows are controls, and the seed) is **not** in the repository: `/projects/sandbox/owner_private/second_review_key_v2.json` (mode 600). Keep a private copy; without it the sample cannot be scored. Never import this file directly: run `score` first (`lexicon.py import-review` refuses it). v1 is superseded and removed. |
| `demo_runs/spelling_variant_hits.json` | Europe PMC hit counts per name, with and without the spelling variants (names only, not screened). |

Part 4 of the owner file is not evidence and is not stored anywhere else. Only its PMID is used, for the rank test.
