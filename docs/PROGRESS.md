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
