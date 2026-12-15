# Research API (M2): retrieval-only, with an optional grounded answer

Code: `rag/research_api.py` + `rag/research_api_config.json` (core), `rag_space/` (Hugging Face Space, Docker + FastAPI, CPU basic), `tools/upload_rag_index.py`, `tools/deploy_rag_space.py`. Website proxy: `api/chat.mjs`. Tests: `rag/tests/test_research_api.py`, `tests/node/chat.test.mjs`, `tests/node/server.test.mjs`.

## Endpoints

- `GET /health`: `{ready, error, index_repo, audience, index_built_at, index_chunks, lexicon, classical_lanes, mode}`
- `POST /search` `{"question": "...", "generate": false}` → 200 with the body below; `generate` is optional (default `false`) and only asks for a grounded answer (see "Grounded answer"); 400 `{error, message}` for an invalid question; 422 for a malformed body; 503 `{error: "index_not_ready"}` while starting.

```json
{
  "mode": "retrieval_only",
  "answer": "fixed-template sentence, or \"\" when nothing was retrieved",
  "sources": [{"number": 1, "title": "", "journal": null, "year": 2024, "study_type": "rct", "url": "https://…", "pmid": "", "doi": "", "abstract_only": false}],
  "classical_refs": [{"work": "", "reference": "AH Sū. 2.1 (SARIT Ah.1.2.001)", "text": "", "licence": "CC-BY-SA-3.0", "attribution": ""}],
  "findings": [{"text": "verbatim sentence from source [n]", "source": 1}],
  "gaps": ["fixed sentences chosen by rules"],
  "meta": {"route": "", "audience": "public", "mode": "retrieval_only", "expansions": [], "classical_withheld_by_licence": 0}
}
```

Added in M6/M7 (14 Dec 2026):

- `evidence_matrix`: `{studies: [{evidence_id, design, population_n, population_unit, population_group, exposure_intervention, comparator, outcomes, result_direction, abstract_only, stated_fields}], classical: [{evidence_id, work, reference}]}` from `rag/study_extraction.py` (every stated field has a verbatim abstract span, or comes from Europe PMC metadata).
- `gap_candidates`: `[{category, rule_id, statement, evidence_ids, coverage: {databases, query, index_query, date, number_screened, number_included}, status: "candidate", expert}]` from `rag/gap_engine.py`; six categories; status changes only through expert flags.
- `concept_bridges`: reviewer-approved mappings only (`rag/concept_mapping.py`; log outside the repo via `ANVESHA_CONCEPT_MAPPINGS`).
- `meta.evidence_tier`: strong / weak / none → evidence_found / related_evidence_only / insufficient_evidence (`rag/evidence_tiers.py`, thresholds uncalibrated).
- `meta.search_log`: databases (with index query and build date), queries used, request date, and an included/excluded decision with reason for every retrieved item.

Added on 14 Dec 2026 (owner decisions):

- `withheld_records`: `{count, label: "N records not displayed (licence review)", fields, records: [{title, journal, year, pmid, doi, url}]}` for public-audience modern records in licence lane `review` (abstract-only), or `null`. Abstract text is never included. Switch: `research_api_config.json` `public_review_metadata.enabled` (on). When it is on, the answer also gets one sentence with the count. The arbiter keeps these cards in `licence_withheld`, apart from the shown groups, so the generator never sees them.
- Gaps on all retrieved records: the gap sentences, the evidence tier and the gap rules use every retrieved record that covers the question, including records over the display limit and records hidden by licence. If records that are not displayed change a result, the gap says so ("based on N displayed records; M more not displayed"). Matching gap candidates get a `basis_note`, and records that are not displayed are referenced as `N1, N2, …`. `evidence_matrix` still lists displayed rows only. `meta.gap_rules_not_true_for_all_records` lists rules that fire on displayed rows but not on all records.

The website proxy passes `answer, sources, classical_refs, findings, gaps, gap_candidates, concept_bridges, withheld_records, search_log` (summary counts only) on, with types and URLs checked (`sanitizeResearch`). A gap status other than an expert flag is forced to `candidate`. `withheld_records` passes metadata fields only, whatever upstream sends. The browser (`assets/explore.js`, `index.html`) appends the list as plain text under the answer.

## Grounded answer (15 Dec 2026; off by default)

`mode` is `"retrieval_only"` (everything above; no model writes any field) or `"grounded_answer"`.

Flow: question → retrieval (as above) → the displayed modern sources (the same cards as `sources`, same order, so `[n]` is source n on screen; at most `generation.max_sources`, 3) → the generator (`rag/generator.py`; provider `gradio_space` calls the research Space) writes from exactly those sources → `claim_check.verify_claims` keeps only sentences that cite a displayed source and pass the checks → `mode: "grounded_answer"`.

A grounded response differs from the retrieval-only one in these fields, everything else is unchanged:

- `answer`: only the kept sentences, joined (each ends with its `[n]`).
- `grounded_claims`: `[{text, sources: [n, …]}]`, the same sentences one by one.
- `answer_label`: fixed wording (`rag/i18n/en.json` / `hi.json`, key `answer.grounded_label`; Hindi for Hindi questions, English otherwise): "AyurParam wrote this answer only from the sources listed below; every sentence was checked against its source."
- `retrieval_answer`: the fixed retrieval-only line, so a client can fall back to it.
- `meta.generation`: `{requested, outcome, …}`; `outcome` is one of `grounded`, `not_requested`, `generator_disabled`, `no_sources`, `emergency_route`, `model_failed`, `nothing_verified`, `model_abstained`. Only `grounded` gives `grounded_answer`; every other outcome returns exactly the retrieval-only response (`mode: "retrieval_only"`).

Rules:

1. The model is given only the displayed, licence-cleared modern sources. Not its own knowledge, not classical passages, never review-lane records (their text is not shown to the model either).
2. A sentence without `[n]`, with an unknown `[n]`, with a number, PMID or DOI that is not in the cited source, with a study-design word the metadata contradicts, with a quote that is not in the source, or with the opposite negation or direction of the source sentence it matches best, is dropped. The check is deterministic and lexical; its thresholds are uncalibrated. It is not a measure of accuracy.
3. No sources, an emergency route, or `generate` not set: the model is not called.
4. Timeout (`generation.timeout_ms`, 20 s), any provider error (including a used-up ZeroGPU quota), nothing verified, or an answer that only says "not enough evidence": `retrieval_only`.
5. The website proxy sends `generate: true` only when `AYURPARAM_GROUNDED_ANSWER=1`. It shows `grounded_answer` only if every sentence cites a displayed source and `answer` is exactly those sentences; if the call fails it asks again without `generate`.

To switch it on (owner decision, nothing is deployed by the code): (1) the research Space (`app_research.py`, Gradio endpoint `research`) must be running; (2) on the RAG host set `ANVESHA_GENERATOR_SPACE_URL` (its `https://….hf.space` address) and `HF_TOKEN`, and in `rag/generator_config.json` set `"enabled": true` and `"provider": "gradio_space"`; (3) on Vercel set `AYURPARAM_GROUNDED_ANSWER=1`. `GET /health` shows `generator: "on (gradio_space)"` or the reason it is off.

## Rules (no model writes any field)

- Index: `UnifiedIndex` (`rag/unified_index.py`: words + character n-grams + e5 dense, RRF per collection). `retriever.HybridRetriever` reads the older single-folder `build_index.py` format and cannot open the unified index.
- Pipeline: `agents.run_pipeline` with audience fixed to `public`; only cleared + redistributable cards pass.
- Classical licence lanes are re-read from `rag/classical_sources.json` at start-up (`LaneOverrideIndex`), so a stale `cleared` in the index cannot leak a source whose lane changed.
- `study_type` from `evidence.card_evidence` (Europe PMC publication type).
- `classical_refs` only for passages whose reference passes `citations.ClassicalCitationIndex.verify`.
- `findings`: the first sentence of each shown source that matches the result pattern and not the aim/background pattern, copied verbatim.
- Results from the expanded query are used only if every expansion is `approved`; proposed expansions (e.g. "Brahma" → "Brahmi") are listed in `meta.expansions` but their hits are not sources.
- Nothing retrieved: empty lists and `answer: ""`.

## Deploy

1. Index → private dataset (owner-approved 13 Dec 2026): `python3 tools/upload_rag_index.py --index-dir <index>` (logged in as ashutoshshrimishra). Refuses if the dataset is public.
2. Space: `python3 tools/deploy_rag_space.py` → private Space `ashutoshshrimishra/ayurparam-rag-api`, CPU basic, secret `HF_TOKEN` (read access to the dataset).
3. Vercel: `AYURPARAM_RAG_API_URL=https://ashutoshshrimishra-ayurparam-rag-api.hf.space`, `AYURPARAM_RAG_TOKEN=<read token of ashutoshshrimishra>`; optional `AYURPARAM_RAG_TIMEOUT_MS` (default 20000). Without `AYURPARAM_RAG_API_URL` the proxy keeps using the clinical Space (`HF_TOKEN`, `AYURPARAM_CHAT_API_URL`).
