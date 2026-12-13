# Research API (M2): retrieval-only

Code: `rag/research_api.py` + `rag/research_api_config.json` (core), `rag_space/` (Hugging Face Space, Docker + FastAPI, CPU basic), `tools/upload_rag_index.py`, `tools/deploy_rag_space.py`. Website proxy: `api/chat.mjs`. Tests: `rag/tests/test_research_api.py`, `tests/node/chat.test.mjs`, `tests/node/server.test.mjs`.

## Endpoints

- `GET /health`: `{ready, error, index_repo, audience, index_built_at, index_chunks, lexicon, classical_lanes, mode}`
- `POST /search` `{"question": "..."}` → 200 with the body below; 400 `{error, message}` for an invalid question; 422 for a malformed body; 503 `{error: "index_not_ready"}` while starting.

```json
{
  "answer": "fixed-template sentence, or \"\" when nothing was retrieved",
  "sources": [{"number": 1, "title": "", "journal": null, "year": 2024, "study_type": "rct", "url": "https://…", "pmid": "", "doi": "", "abstract_only": false}],
  "classical_refs": [{"work": "", "reference": "AH Sū. 2.1 (SARIT Ah.1.2.001)", "text": "", "licence": "CC-BY-SA-3.0", "attribution": ""}],
  "findings": [{"text": "verbatim sentence from source [n]", "source": 1}],
  "gaps": ["fixed sentences chosen by rules"],
  "meta": {"route": "", "audience": "public", "mode": "retrieval_only", "expansions": [], "classical_withheld_by_licence": 0}
}
```

The website proxy passes only `answer, sources, classical_refs, findings, gaps` on, with types and URLs checked (`sanitizeResearch`).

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
