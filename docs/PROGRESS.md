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
