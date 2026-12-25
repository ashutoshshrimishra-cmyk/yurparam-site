# Progress log

Appended after every task (MASTER_PLAN §0). Newest last. Read with AGENT_SPEC.md, MASTER_PLAN.md and DECISIONS.md at the start of every session.

## Before MASTER_PLAN (summary)

- Page 1: `docs/ARCHITECTURE_CURRENT.md`.
- Page 2: audit (`docs/AUDIT_REPORT.md`) and High fixes with Node and pytest suites.
- Page 3: Caraka sources (`docs/CHARAKA_SOURCES.md`), SARIT Caraka parser, Aṣṭāṅgahṛdaya ID fix, passage schema 1.1, citation verifier, display config, public-export gate, A-19 summary logging. Last commit before MASTER_PLAN: `3319ff6`.

## 2026-12-11 — M0: finish current step + licence lane

- **Files:** `docs/MASTER_PLAN.md` (verbatim), `docs/PROGRESS.md`, `docs/DECISIONS.md`, `docs/OWNER_INPUTS_NEEDED.md` (new); `rag/classical_sources.json` (`license_review` → `licence_lane`); `rag/source_candidates.json` (new); `rag/classical_ingest.py` (lane validation, skip pending/blocked before fetch, export gate cleared + redistribution_allowed, permission-file check); `rag/tests/test_licence_lane.py` (new); `rag/ruff.toml` (new); `rag/requirements-dev.txt` (+ruff); tests updated for the lane; `rag/build_index.py` (2 unused imports removed by ruff); docs `rag/CLASSICAL_LIBRARY.md`, `docs/AUDIT_REPORT.md`, `docs/CLASSICAL_LICENCE_REVIEW.md`, `docs/CHARAKA_SOURCES.md`.
- **Already done before this entry (Page 3):** AH ID fix, citation verifier, public-export gate, display config and their tests (commit `b2bfb04`).
- **Tests run:** `pytest rag/tests`: 114 passed, 1 skipped (needs faiss + sentence-transformers). `npm test`: 36/36. `ruff check rag`: clean (after removing 2 unused imports and making 2 `zip()` calls strict). `node --check` on 5 JS/MJS files: ok.
- **Live check:** full classical ingestion of all 13 registry sources exits 0. 25,434 passages (24,578 verse, 571 unnumbered, 285 uncertain). Lanes in the registry: cleared, review. Public export: 10,219 Caraka passages; all 12 review sources excluded.
- **Unverified / not run:** acceptance tests T1–T11 (spec Pages 1–6 not received); hardcode grep check (belongs to M3); no pending source exists in the live registry, so skipping is covered by a unit test only.
- **Next:** M1, the unified index builder.

## 2026-12-11/12 — M1: unified index builder

- **Files:** `rag/unified_index.py` (new: build / check / search CLI, collection writer, Kaggle reuse, startup validation); `rag/index_config.json` (new: embedding, lexical, reranker, chunking, retrieval settings); `rag/build_index.py` (writes `pinned_papers.jsonl` so a build directory is self-contained); `rag/tests/test_unified_index.py` (new, 20 tests); `rag/requirements-dev.txt` (+numpy, faiss-cpu); `rag/README.md` (unified index section); `docs/AUDIT_REPORT.md` (A-24…A-27).
- **Tests run:** `pytest rag/tests`: 134 passed, 0 skipped (numpy and faiss now installed in the dev venv). `npm test`: 36/36. `ruff check rag`: clean. `node --check`: ok.
- **Acceptance (M1):**
  - Build and load work on CPU. `unified_index.py build --run-classical-ingest --fetch-europe-pmc 500` exited 0 in 602 s, building 25,434 classical and 4,026 modern chunks with `intfloat/multilingual-e5-small` (384-d) dense vectors. `check` gives "OK"; load + validate takes 7.1 s; each search pair takes 39–54 ms.
  - Mismatch refuses to start: live, a config with `model_id: …-e5-base` was refused. Covered by the T10 tests: model, dimension, prefix, provider, missing collection, checksum, row count, format, tokenizer, missing manifest, embedder mismatch, CLI exit 1.
  - Kaggle path: tested with a synthetic `build_index.py`-shaped directory (vectors reused in order; model or chunk mismatch refused). Not run on a real Kaggle artifact; none has been provided yet.
- **Pilot facts:** 500 Europe PMC papers fetched in resumable steps, because Europe PMC timed out often; plus the pinned arXiv paper. 109 papers have licence-gated full text and 391 are abstract-only. 470 records produced chunks (A-26). Modern lanes: 3,444 chunks cleared, 582 review. Classical: 10,236 cleared, 15,198 review. `public_export_allowed: false`.
- **Unverified / not run:** T10 is inferred (spec not received). A real Kaggle artifact. Retrieval quality (no gold set yet). No reranker (`provider: none`).
- **Next:** M2, Research API v1.

## 2026-12-12 — M4 (pulled ahead of M2/M3 by the owner): lexicon, rule engine, 3-agent pipeline

- **Files:** `rag/text_normalize.py`, `rag/lexicon.py`, `rag/lexicon_sources.json`, `rag/query_rules.py`, `rag/query_config.json`, `rag/agents.py`, `rag/i18n/{en,hi}.json`; tests `rag/tests/test_lexicon_and_query.py` (60 tests), `rag/tests/test_agents.py` (13 tests); docs `docs/LEXICON_SPEC.md`, `docs/AGENTS.md`, `docs/reviewer_lexicon_template.csv`; `rag/requirements*.txt` (+indic-transliteration, MIT); `.gitignore` (built lexicon).
- **Licence checks (12 Dec 2026):**
  - WHO ISTA: IRIS `dc.rights` CC BY-NC-SA 3.0 IGO → blocked.
  - ICD-11: CC BY-ND 3.0 IGO → blocked.
  - NAMASTE: no licence or terms found → review; not scraped.
  - AI4Bharat glossaries: aggregator licence over unverified upstreams → review.
  - Ayurwiki: no licence → review.
  - NAMASTE-bundling GitHub repos → blocked.
  - Amidha Herb Database: CC BY 4.0 → loaded.
- **Loaded:** 2,004 entries (all `proposed`), 347 concepts, 122 review-queue items (all `ambiguous_within_source`); 0 approved or rejected.
- **Tests run:** `pytest rag/tests`: 207 passed. `npm test`: 36/36. `ruff check rag`: clean.
- **Latency (measured, pilot index, CPU):** pipeline p50 69.5 ms, p95 81.7 ms, max 109.3 ms over 60 runs (30 queries × 2); 0 partial. Lexicon load 38.4 ms; index + model load 6,850 ms.
- **Unverified / not done:**
  - No disease or concept terminology is loaded (all candidate sources are blocked or under review).
  - The emergency message is not written (needs owner wording).
  - Hindi i18n is a draft.
  - The optional generator is not implemented (disabled by design).
  - The UI does not render bridges yet (M3).
  - R1–R9 and T9 come from the missing spec; T9 here covers lexicon and retrieved text only.
  - Retraction data does not exist yet (flagged `not_checked`).
- **Observed:** proposed synonym expansions add noise. For "ashwagandha sleep" the top 5 expansions include "Vajigandha", "Turagi" and "Kushtagandhini", and the expanded group overlaps the original by only 0.33, so both groups are shown labelled. The expanded group comes from proposed entries; an expert review should prune it.
- **Next:** M2, Research API v1 (expose `run_pipeline` through /search), then M3.

## 2026-12-12 — M5: metadata labels, claim check, generator config, research scorer, v3 training script

- **Files:** `rag/evidence.py` + `rag/evidence_config.json`, `rag/claim_check.py`, `rag/generator.py` + `rag/generator_config.json`, `rag/model_eval.json`, `rag/research_prompt.py`, `rag/research_scorer.py` + `rag/research_scorer_config.json`, `rag/requirements-generator.txt`; `rag/agents.py` (response key `summary`); `training/research_v3_colab.py`; tests `rag/tests/test_evidence_and_claims.py`, `rag/tests/test_research_scorer.py`, `training/tests/test_research_v3_smoke.py`; docs `docs/TRAINING_V3.md`, `docs/doctor_keyword_review_template.csv`, `docs/AGENTS.md`.
- **Website:** generator off by default. When on: private HF adapter via config (token from env `HF_TOKEN`), AyurParam config patch, system prompt file, ≤ 3 cards, 2048-token context, claim check on every output, source cards only on any failure.
- **Tests run:** `pytest rag/tests training/tests`: 270 passed. `npm test`: 36/36. `ruff check rag training`: clean. `node --check`: clean.
- **Smoke (CPU, tiny random Llama, synthetic data):** the whole v3 script ran: train, checkpoints 2/4/6 to a local hub, resume, val report, v2 vs v3 test, single-use guard.
- **Observed:** e5-small similarity for 4 synthetic sentences: correct Hindi 0.873, correct Hinglish 0.859, unrelated ~0.80. The 0.88 threshold looks too high; calibrate with `data_check` on the real gold answers.
- **Not run:** real AyurParam, real adapter, real Data v2.4, any GPU run (no HF token or data here). No v3 result exists.

## 2026-12-12 — Classical pilot: SARIT Caraka Sū 1 end to end (owner brief "M5 classical")

Note: MASTER_PLAN's M5 is the summary generator; this brief is logged as the classical pilot.
- **Files:** `rag/caraka_verse_table.py`, `rag/caraka_pilot_config.json`, `rag/sanskrit_search.py`, `rag/sanskrit_search_config.json`, `rag/verse_review.py`, `rag/tests/test_caraka_pilot.py`; `rag/classical_sources.json` (Caraka lane → review); tests updated for the lane; `docs/CLASSICAL_SOURCES.md`, `docs/SANSKRIT_RETRIEVAL.md`; `.gitignore`.
- **Licence recheck:** header read in full at the pinned commit; repo has no LICENSE; 80/85 SARIT files carry `status="restricted"` together with CC BY-SA. ambuda-org/dcs has no Caraka. Questions sent to the owner.
- **Counts (Sū 1):** 141 rows = 141 distinct source verse numbers (1–140 + 66.1); 139 verse, 2 prose; 7 with editor notes; 1 footnote anchor; 1 bracketed; Devanagari round trip 141/141; independent text check 141/141.
- **Search:** same verse (Ca.1.1.3) found from Devanagari, IAST and Hinglish; sandhi-joined and loosely spelled queries found by exact/n-gram with no lemma layer.
- **Review:** 20-verse sample exported to `/projects/sandbox/caraka_pilot/verse_review_su1_sample20.csv` (outside the repo). No reviewer decisions yet.
- **Tests run:** `pytest rag/tests training/tests`: 294 passed (real-text tests ran against the local cache). ruff clean. `npm test` 36/36.
- **Not verified:** retrieval quality (no gold set); any verse against the printed book; Trikamji's death year; whether `status="restricted"` is a template value (inference only).
- **Next:** owner licence decision → reviewer CSV → wire the verse index into the API (M2).

## 2026-12-12 — Research model: inference-side fixes (no retraining)

- **Live Space spot check:** 3 of 8 questions ran before the anonymous ZeroGPU limit: findings/en FAIL ("study type not specified", metadata says RCT), limits/hi FAIL ("sample size not stated", abstract says 28 studies), compare/en PASS. abstain, proof_guard, design, dosing, Hinglish findings: not run (no HF token in this sandbox).
- **Claim check:** citation-after-full-stop and initials fixed; PMID digits excluded from number check; language-agnostic number and absence-claim checks (both real errors above are now caught).
- **Generator:** `prompt_layout` (v2_single_user for v2), eos stop, no token_type_ids.
- **Scorer:** parses Data v2.4 string source blocks; learns template lines from train gold; reports the failed lines.
- **Training script:** `eval_only` (v2 baseline on val), kind × language counts in data_check.
- **Node:** tests updated to the Space's one-input `/chat` schema; HF_TOKEN-header test added.
- **Tests run:** pytest 310 passed; npm 37/37; ruff clean.
- **Not run:** remaining 5 Space questions; v2 baseline on val (needs a T4 + token).

## 2026-12-14 — Part 3: ports from AACHARYA (MIT, code only)

- **Commits:** gitignore for sandbox artifacts and private eval inputs; Gulabkunverba → review (local); `rag/eval_retrieval.py` (+9 tests); `rag/answer_guards.py` wired into claim_check (+8 tests); `rag/evidence_tiers.py` wired into research_api and eval (+4 tests, research_api tests updated); emergency message proposal in OWNER_INPUTS_NEEDED (not enabled); Siddhanta Kosha pending candidate (+1 test).
- **Real-data smoke:** eval CLI on m1_index with a 2-item synthetic gold set (adapter works; not a result). The three live Space answers keep the same verdicts under the new guards. "Brahma Muhurta" API: tier strong, same sources.
- **Tests:** pytest 345 passed; ruff clean.
- **Not done:** real gold questions (owner); threshold calibration on dev.

## 2026-12-14 — Part 4: missing blueprint modules (M6/M7)

- **Commits:** `rag/study_extraction.py` (+9 tests), `rag/gap_engine.py` (+7), `rag/concept_mapping.py` (+8), search log in `research_api` and proxy pass-through (+2 Python tests, Node tests updated), `rag/eval_abc.py` (+10), Space staging updated. Status table: `docs/BLUEPRINT_STATUS.md`.
- **Real-data smoke (sandbox, public audience):** "Brahma Muhurta" via the staged Space app: 24 items screened, 3 included; tier strong; gap candidates INT-1, OUT-1, MET-1, MET-3, MET-4; no concept bridges (none reviewed). Extraction on 3 real abstracts: every span verbatim. Not results.
- **Tests:** pytest 382 passed; npm 47/47; ruff clean.
- **Not run:** any expert evaluation; Space deploy; A/B wiring to the real generator.

## 2026-12-14 — Owner keyword file: loader, review outputs, demo fetch (code only)

- **Code:** `rag/keyword_mapping.py` (parser; names split on " / ", keywords on ";"), lexicon loader `keyword_mapping_text`, `tools/keyword_mapping_outputs.py` (local reviewer CSV, proposed mapping labels, classical search terms), `tools/demo_fetch.py` (Europe PMC demo fetch, merged with the pilot corpus, search log; `--build-only`, `--reuse-vectors`), `unified_index.vectors_with_reuse` (copies vectors only for same chunk ID and same text).
- **Data:** the owner file, its outputs, the demo corpus and the demo index stay outside the repository until the owner confirms the repository is private.
- **Blocked:** registering the keyword source in the lexicon needs a licence id for owner-supplied content; the allow-list has none (stop rule).
- **Demo index:** pilot + demo topics, 676 papers; classical 25,434 chunks (all vectors reused), modern 5,771 chunks (4,026 reused, 1,745 embedded); manifest validation clean.
- **Rank test:** the target paper was not retrieved by the topic query, so it is not in the index; rank not available for either audience. No ranking change was made.
- **Tests:** pytest 395 passed; npm 47/47; ruff clean.

## 2026-12-14 — Owner decisions: lexicon import, spelling rule, licence-review metadata, gap fix

- **Lexicon** (local build `/projects/sandbox/lexicon_local`, `--include-local`): `anvesha_demo_keywords_v1` gives 367 keyword pairs (252 approved, 115 proposed) and 36 spelling variants (proposed). Amidha has 2,004 proposed entries. 3 new review-queue items: Dantadhavana, Sharada and Virechana also match Amidha plant synonyms. The public Space build skips the source (local_only).
- **Spelling rule:** demo run3 = the run1 topics plus `--spelling-variants`. Brahma Muhurta hits went from 531 to 532 (+1 = PMID 23781653, fetch rank 32). Ritucharya stayed at 51; Virechana and Nasya have no variants. Outside the demo topics (names only, unscreened): Vasanta +8, Basti +2, Hemanta +1.
- **Rank test** (query "Brahma Muhurta", run3 index): local rank 1 of 3 sources; public: not a source (licence review), position 1 of 1 in `withheld_records`. The rule was added after the paper's spelling was known, so this is not independent evidence.
- **Public display and gaps:** `withheld_records` (metadata only, one switch) and gap checks on all records (D-81, D-82). Proxy and browser updated.
- **Tests:** pytest 401 passed; npm 48/48; ruff clean.

## 2026-12-15 — anvesha_modules revision 2 and second-review sample

- **Fixes 1–5:** per-item shuffle seeds; `--seeds 0` refused; tests work from any directory; ruff clean; NLI labels from `config.json`. 17 new tests (31 in the folder). Commands: `npm run test:py`, `npm run lint:py`.
- **Second-review sample:** the proposed rows plus control items, in `data/owner/review/` (v2 replaces v1; counts only in the private key). Key in `/projects/sandbox/owner_private/` (not in git). The lexicon SHA-256 is unchanged (`e0019712…`). No reviewer has labelled it yet, so 0 decoys are scored.
- **Tests:** pytest 433 passed (rag, training, anvesha_modules); npm 48/48; ruff clean.

## 2026-12-15 — Audit fixes (website, retrieval, claims, gaps)

- **Website:** every `/api/chat` response has `mode` (`research` or `model`). Model mode is unchanged as the default. The pages show "Generated by the AyurParam model; not checked against sources; not medical advice." Keyboard-mash input is answered by the proxy. A real question is no longer swallowed by the greeting check. Research sources, findings and gaps are rendered. An empty retrieval shows the gap text, not a connection error. Live answers stay in the dialog, not inside the sample cards. `/chat` has a disclaimer; the hard-coded "Online" label is gone.
- **Queries:** Hinglish prose is `unsupported` (English words "me", "se", "ka" no longer mark English as Hinglish). Hindi emergency phrases are detected. `message_approved` stays false; the API shows an interim sentence, not medical advice. An English keyword does not expand to an Ayurveda procedure. `approximate` relations are not added to the expanded query. A study word plus IAST still searches modern papers. Approved lexicon entries sort ahead of proposed ones.
- **Claims and gaps:** negation, a reversed "reduced … compared with", a number word in the claim, and a clause after ";" no longer pass. An uncited "sources do not address" sentence is kept. Gap text says "labelled as" an RCT in the metadata. Coverage stopwords include common English and Hindi function words. `classical_withheld` counts unique chunks. Retracted and preprint flags are on the source card.
- **Not done:** romanised-shloka detection in the unified index (it mislabelled ordinary English). The generator stays off. Emergency wording is not approved. The Charaka Sū 5.79 line in explore.html was not changed.
- **Tests:** pytest 442 passed; npm 51/51; ruff clean.

## 2026-12-24 — Generator on, reranker, BGE-M3 profile (branch `claude/project-thread-xr69nx`, from `feature/research-explorer-ui` at `d037f76`)

- **Generator:** `rag/generator_config.json` `enabled: true`, provider `gradio_space` (D-104). Tests that exercise `local_peft` now set that provider themselves.
- **Reranker:** `unified_index.py` (`CrossEncoderReranker`, `score_in_batches` with a time budget, `safe_make_reranker`, `SearchHit.rrf_rank`, `open_unified_index(load_reranker=…)`, CLI `search --no-rerank`); `index_config.json` `reranker` block; `/health` shows `reranker`; `agents.py` takes `score_scope` from the cards; `LaneOverrideIndex.reranker_status` (D-105).
- **BGE-M3:** `rag/index_config.bge-m3.json`, `ANVESHA_INDEX_CONFIG`, `embedding.max_seq_length`; added to `tools/deploy_rag_space.py`.
- **Tests run:** `rag/tests/test_reranker.py` 10 passed (new). `npm test` 166/166. Python suite with `--continue-on-collection-errors`: 329 passed, the same 4 failures as before this change (licence-registry tests), 16 files not collected because `indic_transliteration` is not installed in this container, so `test_agents.py`, `test_evidence_and_claims.py` and `test_grounded_answer.py` (both edited) were **not run**. ruff not run (not installed).
- **Not done / unverified:** no model downloaded (Hugging Face is not reachable from this container); reranker speed and RAM on EC2 unmeasured; no BGE-M3 index built; nothing deployed.

## 2026-12-24 (later) — Full test run, confidence on bridges, classical references in chat

- **Tests:** installed `rag/requirements-dev.txt` (owner's yes). pytest 669 passed, 23 skipped (pinned SARIT file not cached, no sentence-transformers, no fastapi); npm 166/166; `ruff check rag` clean. `ruff` on `tools/` still reports 8 style errors in `tools/build_evidence_map.py` (from the other branch's work; left as is to avoid a conflict).
- **Stale licence tests:** five tests updated to the owner's cleared lanes (D-106).
- **Concept bridges:** `confidence {score, band, basis}` (D-107); proxy passes score and band; explorer shows the band.
- **Chat references:** `/chat` and the explorer drawer listed only modern sources; classical passages (`classical_refs`) are now listed under them, numbered after the studies (the numbers the AyurParam summary cites). Cache versions bumped (`explore.js?v=3`, `live-panels.js?v=7`).
- **Local smoke test:** `node server.js`: `/`, `/chat`, `/explore`, assets and evidence maps 200; unknown path 404; `/api/chat` greeting answered.
- **Sanskrit OCR (owner asked about an IIT Bombay tool):** nothing from IIT Bombay is in the repository; OCR here is Tesseract `san` + Vidyut (`tools/ocr_pdf.py`, `tools/sanskrit_vidyut.py`). The closest IIT Bombay work found is the post-OCR correction benchmark (Maheshwari et al., arXiv 2211.07980, github.com/ayushbits/pe-ocr-sanskrit): data and training scripts, no trained model and no licence stated, so it was not added. The Jamnagar (Gulabkunverba Society, 1949) Caraka edition stays excluded (CHARAKA_SOURCES.md: rights reserved, US copyright to 2044).
