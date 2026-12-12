# Technical decisions

One entry per decision: choice and reason. Newest last. Earlier decisions (before MASTER_PLAN) are summarised in D-01 to D-06.

| ID | Date | Decision | Reason |
|---|---|---|---|
| D-01 | 2026-12-11 | Modern knowledge via RAG over Europe PMC, not fine-tuning. | Papers change; citations must stay traceable. |
| D-02 | 2026-12-11 | Full text only for CC0 / CC BY / CC BY-SA without NC/ND terms; otherwise abstract metadata. | Commercial target; NC/ND excluded (owner rule). |
| D-03 | 2026-12-11 | The official AyurParam paper is fetched from arXiv by pinned version (v2) with `retrieved_at`; no hardcoded authors or claims. | Owner rule; v2 changed the author order. |
| D-04 | 2026-12-11 | Identical chunk text is embedded once; other papers become `chunk_aliases`. | Keeps every paper citable without duplicate vectors. |
| D-05 | 2026-12-11 | Caraka from SARIT `carakasamhita.xml` only; IDs repaired only when the file itself shows the right value. | Owner approval; no invented references. |
| D-06 | 2026-12-11 | Passage schema 1.1 separates `internal_reference` from `canonical_reference`; display labels come from `rag/classical_display.json`; `rag/citations.py` refuses internal and uncertain references. | Internal IDs such as `Ca.1.4.7+1` must never be cited as verse numbers (owner rule 3b/3c). |
| D-07 | 2026-12-11 | Licence lane stored per registry entry as `licence_lane {status, redistribution_allowed, scope, decided_by, decided_on, permission_file, note}`; candidates not yet ingestable live in `rag/source_candidates.json`, which may hold only `pending`/`blocked`. | MASTER_PLAN §3. A separate candidates file keeps the ingestable registry free of entries without a parser or URL, and validation makes it impossible to mark a candidate `cleared` by accident. |
| D-08 | 2026-12-11 | `pending`/`blocked` registry entries are skipped before any network call; the export gate requires `cleared` **and** `redistribution_allowed`. | "Do NOT download … the real text"; "only cleared + redistribution_allowed". |
| D-09 | 2026-12-11 | Caraka `redistribution_allowed: true` carried over from the owner's 11 Dec acceptance (which already allowed the Caraka public subset). Footnotes/variants stay withheld. | Keeps the previous, owner-reviewed behaviour; confirmation requested in OWNER_INPUTS_NEEDED.md. |
| D-10 | 2026-12-11 | Parsers for pending sources (Gulabkunverba, Vidyotini, Kaviratna, AIKosh, Āyurvedadīpikā) are deferred. | Their real formats are scanned PDF/OCR, except Āyurvedadīpikā (TEI). A parser written only against invented fixtures would encode guesses about layout. Āyurvedadīpikā is the first candidate once its header question is answered. |
| D-11 | 2026-12-11 | Lint gate: `ruff` with `rag/ruff.toml` selecting E4/E7/E9/F/B (correctness only); Node files checked with `node --check`. | Ruff 0.17 defaults add style rules (import order, pyupgrade). Enforcing them now would churn files without finding bugs. |
