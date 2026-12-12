TITLE: ANVESHA / AYURPARAM — MASTER WORKFLOW (autonomous mode)
BRANCH: feature/research-explorer-ui

0) HOW TO USE THIS FILE
Save this verbatim as docs/MASTER_PLAN.md and commit it. Together with docs/AGENT_SPEC.md (rules, Pages 1-6) it is the source of truth. Your chat context can reset at any time, so:
- At the start of every session read AGENT_SPEC.md, MASTER_PLAN.md, docs/PROGRESS.md, docs/DECISIONS.md.
- After every task append to docs/PROGRESS.md: date, milestone, files changed, tests run + exact results, what is unverified, next step.
- Record every technical decision (choice + reason) in docs/DECISIONS.md.
Reply to the owner in Hindi (Devanagari) with English technical terms, as before.

AUTONOMY
Proceed WITHOUT asking permission for: reading/editing repo files, adding tests, installing dev dependencies, running linters/tests/local servers, commits and pushes to feature/research-explorer-ui, refactors inside scope, and choosing between technical options (decide, then log in DECISIONS.md). Do not wait for approval between milestones: finish one, report, start the next.
STOP and ask the owner only for: (a) any licence, legal or permission decision; (b) anything that publishes data or a model publicly (Hugging Face push, deployment); (c) merge to main, force-push, deleting data; (d) secrets, tokens, paid services; (e) changes to medical-safety wording; (f) two sources contradicting each other on a fact.
If blocked, do not stop: log the blocker, move to the next unblocked task, and list blockers in your report.

1) PRODUCT GOAL (what the visitor sees)
A visitor types any keyword or question in English, Hindi, Sanskrit/IAST or Hinglish (e.g. "ashwagandha sleep", "वात दोष", "kapha and obesity"). Within a few seconds the site shows:
A. Classical Ayurveda: matching passages from Caraka, Suśruta, Aṣṭāṅgahṛdaya with Sanskrit/IAST text, exact reference (work, sthāna, adhyāya, verse, edition), and translation/commentary ONLY if licence-cleared.
B. Modern research: relevant papers with title, journal, year, study-design badge, PMID/DOI/PMCID link, and a short summary grounded in the abstract, labelled "abstract-based summary; full text not reviewed".
C. Comparison: what the classical texts say vs what modern studies actually tested; consistent / contradictory / not tested; evidence gaps; limitations. Never say a modern study proves a classical concept unless it tested that concept.
D. Optional downloadable research report (13 sections from the spec).
This is a research tool, not a patient advisor: no diagnosis, no dosing, no prescriptions.

2) ARCHITECTURE (keep it layered)
- Ingestion: classical TEI parsers; fetchers for Europe PMC, PubMed, OpenAlex, Crossref, ClinicalTrials.gov. Output: normalised chunk schema + manifest.json.
- Index: two separate collections (classical, modern), each hybrid (dense + keyword, with character n-grams for Sanskrit) + reranker. Never compare raw scores across collections.
- Query understanding: language detection, transliteration (IAST / Devanagari / ASCII), lexicon expansion; show the user which expansions were applied.
- Research API v1 with OpenAPI: search, report, sources/{id}, stats, config/public, health.
- Generation layer (pluggable): extractive summaries by default; AyurParam or a tuned adapter behind the adapter interface; the citation verifier ALWAYS runs afterwards.
- Frontend: search strip -> API; cards; tabs Classical / Modern / Comparison / Contradictory; EN/HI i18n; no hardcoded data.
- Expert-review layer: gold set, verification flags, lexicon approval.

3) LICENCE LANE (so legal work never blocks engineering)
Every source in the registry has a status:
- cleared: licence verified (CC0, CC BY, CC BY-SA with attribution + share-alike tracked, OGL-India). Can be indexed, shown with attribution, and exported only if redistribution_allowed.
- review: open licence in the header, but an open question remains (e.g. SARIT "Availability: restricted" for Suśruta and Aṣṭāṅgahṛdaya). May stay in the LOCAL dev index; excluded from public export; the owner decides before public launch.
- pending: no permission yet (e.g. Gulabkunverba 1949, Vidyotini 1962, Kaviratna scans, AIKosh, SARIT Āyurvedadīpikā header conflict). Build the parser, registry entry, schema mapping and tests using tiny synthetic fixtures typed into the tests and labelled as test data. Do NOT download, commit or ingest the real text. When the owner adds docs/permissions/<source_id>.md (who granted, scope: private use / public display / redistribution, date, link or letter), flip the status to cleared within that scope and ingest.
- blocked: no legal path (non-commercial-only for a commercial site, sites whose terms forbid scraping such as the Wisdomlib viewer text). Never ingest.
The public/Hugging Face export gate stays: only cleared + redistribution_allowed. Do not remove any licence check anywhere. The lane exists so that work continues.

4) MILESTONES (do in order; report after each)
M0 Finish the current step: Aṣṭāṅgahṛdaya ID fix, citation verifier, public-export gate, display config, tests. Report.
M1 Unified index builder: one command builds classical + modern collections plus manifest.json from (a) local Europe PMC pilot (500 papers) and (b) Kaggle artifacts when the owner provides them. Backend validates manifest vs config at startup.
  Accept: build + load works on CPU; mismatch refuses to start; tests for T10.
M2 Research API v1: /search (grouped results, query expansions shown), /sources/{id}, /stats from manifest, /config/public, /health, OpenAPI + generated TS types. Retrieval-only mode and extractive summaries work with NO model.
  Accept: T1-T6 from the spec pass in retrieval-only mode.
M3 Frontend wiring: search strip -> API; classical verse cards (Sanskrit/IAST fonts, exact reference, copy-reference button), paper cards (link, study-design badge, summary, retraction flag), tabs, loading/empty/error/insufficient-evidence states; remove every hardcoded number, citation, claim, disclaimer (spec 5.3).
  Accept: T11 grep/lint check passes; no sample data in the bundle.
M4 Query understanding: language routing incl. Hinglish, transliteration library, lexicon expansion (each mapping carries source + status proposed/approved; only approved mappings shown as "concept bridge" in the UI).
M5 Grounded summaries + report generator: 13-section JSON, generator adapter (AyurParam via HF endpoint / local / OpenAI-compatible), citation verifier after every generation; fall back to retrieval-only on any failure.
  Accept: T7 (fake DOI flagged), T9 (prompt injection ignored).
M6 Evaluation + expert review: gold-set tooling (see 5), evaluation harness from spec 4.7, fixed dev/test split, test split never used for tuning.
M7 Modern-literature alignment: second retrieval pass for safety/null/negative findings; retraction check via Crossref/OpenAlex; ClinicalTrials.gov linking; comparison tab with labels: consistent / contradictory / not tested / insufficient evidence.
M8 Deployment readiness: API separable via API_BASE_URL, env config, rate limiting, request IDs, structured logs without secrets, README run instructions. Sign-in: design note only.

5) EXPERT REVIEW (the owner's PhD-qualified Ayurveda researcher will review)
- Provide a simple CSV export/import (or small admin page) with columns: query, result_id, relevance 0-3, reference_correct y/n, summary_faithful y/n, note, reviewer, date.
- Imported reviews set expert_verified on passages/papers and feed the gold set. Keep gold vs silver labels separate.
- Lexicon mappings and "concept bridge" entries need reviewer approval before the UI shows them as approved.
- Never train or tune on the test split.

6) QUALITY GATES (before every push)
Run all Node and pytest tests, lint/type-check, the hardcode grep check, and the relevant acceptance tests T1-T11. If something cannot be run, say so explicitly. Never write "done" without evidence.

7) MODEL LAYER AND KAGGLE HANDOFF
- Generator, embedding model, reranker and any LoRA adapter IDs are config values, not code constants.
- The owner trains and benchmarks in Kaggle separately. The artifact contract is manifest.json + chunks + indexes + eval results (spec 4.1). Until the owner provides a trained adapter, run in retrieval-only mode with extractive summaries.
- Never claim benchmark numbers in code or UI. Read them from the eval results file via the API, or show "Not available yet".

8) SAFETY
- Patient-style questions ("I have fever, what should I take") get literature on the topic plus the single configurable disclaimer. No dosing, no prescriptions, no diagnosis.
- Emergency phrases (e.g. unconsciousness, chest pain, severe bleeding, suicidal thoughts) get a short emergency message (India: 112) instead of research results. Phrases and text live in config and have tests.
- Do not change safety wording without owner approval.

9) DEFINITION OF DONE
Typing any keyword returns classical passages with exact references plus modern papers with verified PMID/DOI links, grounded summaries and a comparison tab; every claim traces to a source; unverified items are marked; licence lane enforced; all tests pass; docs/PROGRESS.md, DECISIONS.md and OWNER_INPUTS_NEEDED.md are current; a README explains how to run the API and the site locally.

10) REPORT FORMAT (after each milestone)
What changed (files); tests run + results; what could not be verified; blockers; decisions logged; next milestone. Keep it short.
