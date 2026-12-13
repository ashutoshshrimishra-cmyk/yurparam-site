---
title: Anvesha Research API
emoji: 📚
colorFrom: green
colorTo: gray
sdk: docker
app_port: 7860
pinned: false
---

Retrieval-only research API for the AyurParam / Anvesha site (M2). No language model.

- `POST /search` with `{"question": "..."}` returns `{answer, sources, classical_refs, findings, gaps, meta}`.
- `GET /health` reports index and lexicon status.

The index is downloaded at start-up from the private dataset in `ANVESHA_INDEX_REPO`
using the Space secret `HF_TOKEN`. Only licence-cleared, redistributable items are returned.
Code: https://github.com/ashutoshshrimishra-cmyk/yurparam-site (`rag/`, `rag_space/`).
