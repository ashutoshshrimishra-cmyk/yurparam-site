# Current architecture

Snapshot of `ashutoshshrimishra-cmyk/yurparam-site` on branch `feature/research-explorer-ui` at commit `f78988b` (`feat: add classical TEI ingestion`). This describes the code that is in the repository. It is not a target design, and it does not claim that a full literature index has been built or deployed.

The site is an educational research prototype. It is not a medical device.

## What actually runs together

Three pieces exist, and only the first two are connected at request time.

```text
Browser
  ├─ GET static pages (Vercel, or local server.js)
  └─ POST /api/chat
        └─ api/chat.mjs
              └─ Hugging Face Space 25f3001314/ayurparam-api
                    Gradio endpoint /gradio_api/call/chat
                    model bharatgenai/AyurParam (external; weights are not in this repo)

Offline, not imported by the web server:
  rag/build_index.py        Europe PMC + pinned arXiv paper → FAISS + SQLite
  rag/retriever.py          hybrid search over a local index directory
  rag/prompting.py          turns search hits into a grounded prompt string
  rag/classical_ingest.py   license-gated TEI → separate JSONL, not merged into FAISS
```

Nothing in `server.js` or `api/chat.mjs` imports the RAG modules. Retrieval does not call AyurParam. `prompting.py` builds a prompt; it does not generate an answer. The research dashboard does not call retrieval.

## Tree

Tracked source, omitting `.git` and `__pycache__`:

```text
yurparam-site/
├── LICENSE                          MIT, copyright 2026 ramamishrakanchan-lgtm
├── README.md                        proposal-stage chatbot write-up (predates the explorer UI)
├── package.json                     name ayurparam-chat; only script is "dev": node server.js
├── vercel.json                      static builds and route rewrites
├── server.js                        local static server plus /api/chat adapter
├── index.html                       old full-page chatbot, now served at /chat
├── explore.html                     research explorer; default page
├── api/chat.mjs                     Vercel/Gradio proxy
├── assets/
│   ├── explore.css
│   ├── explore.js
│   ├── image.png                    contemporary-research card image
│   ├── 9028195.jpg
│   └── 9028195-clean.jpg            Ayurveda-card illustration
└── rag/
    ├── build_index.py
    ├── retriever.py
    ├── prompting.py
    ├── classical_ingest.py
    ├── pinned_sources.json
    ├── classical_sources.json
    ├── requirements.txt
    ├── README.md
    ├── kaggle_quickstart.md
    └── CLASSICAL_LIBRARY.md
```

There is no `docs/` history before this file, no test suite, no `CONTRIBUTING.md`, and no Python package (`rag/` has no `__init__.py`; scripts are run as files).

`.gitignore` excludes `.vercel`, `ayurparam-api/`, `*.zip`, `__pycache__/`, `*.py[cod]`, and `rag/index_output/`. Built indexes are not meant to be committed. Only that one path is ignored: `index_output/` created from the repo root, and the classical default `classical_output/` from any directory, are not ignored.

## Entry points

| Entry | How it starts | What it does |
|---|---|---|
| `server.js` | `npm run dev` or `node server.js` | Node `http` server on `0.0.0.0`. Serves an allowlisted set of files and `POST /api/chat`. |
| `api/chat.mjs` | Vercel Node build of `api/*.mjs`, or dynamic `import()` from `server.js` | Forwards a Gradio-shaped body to the Hugging Face Space and returns `{ answer }`. |
| `explore.html` | default web page | Static research dashboard. Script: `assets/explore.js`. |
| `index.html` | `/chat` | Self-contained chatbot page. Inline CSS and script. |
| `python build_index.py` | manual / Kaggle | Fetch, chunk, embed, write index artifacts, optional Hub upload. |
| `python retriever.py "..."` | manual / Kaggle | Print hybrid search hits as JSON. |
| `python classical_ingest.py` | manual / Kaggle | Download and parse the approved TEI files. |
| `prompting.build_grounded_prompt` | import only | No CLI. |

## HTTP routes

Local `server.js` and `vercel.json` agree on the page map. The local server is not a generic static file server: unknown paths are 404. Vercel’s last route sends every other path to `explore.html`.

| Path | Local file | Method | Behavior |
|---|---|---|---|
| `/`, `/index.html`, `/explore`, `/explore.html` | `explore.html` | GET | Research explorer. |
| `/chat`, `/chat.html` | `index.html` | GET | Old chatbot. |
| `/assets/explore.css` | CSS | GET | Explorer stylesheet. |
| `/assets/explore.js` | JS | GET | Explorer behavior. |
| `/assets/image.png`, `/assets/9028195.jpg`, `/assets/9028195-clean.jpg` | images | GET | Card images. |
| `/api/chat` | `api/chat.mjs` | POST | Chat proxy. Other methods: 405. |
| anything else | — | — | Local: GET returns 404, any other method returns 405 (including `POST /api/chat/` with a trailing slash). Vercel: rewritten to `explore.html`. |

Local path matching is exact. `/explore/` (trailing slash) is 404, and `/assets/../server.js` is 404. A query string such as `/explore?x=1` is ignored and serves the page.

`POST /api/chat` body expected by both frontends:

```json
{ "data": ["<question>", []] }
```

That shape is the Gradio `chat` call (`data[0]` is the question, `data[1]` is unused history). The local server reads `body.data[0]`, rejects a non-string, empty, or longer-than-600-character question (400), rejects bodies over 64 KiB (413), then passes the original body to `chat.mjs`. The Vercel function does not repeat the length check.

`chat.mjs` POSTs to:

```text
https://25f3001314-ayurparam-api.hf.space/gradio_api/call/chat
```

It reads `event_id`, GETs `{that URL}/{event_id}`, and parses SSE. A `complete` event’s first array element becomes `{ "answer": ... }`. Missing `event_id` or a Gradio `error` event returns 502 and includes the upstream detail. Network failures return 500. No Hugging Face token is sent. The Space URL is a constant, not an environment variable.

## Frontend behavior that is real versus presentational

`explore.js` wires four kinds of interaction:

- Tabs (`data-tab`, `data-open-tab`) show and hide panels that are already in `explore.html`. Copy for sleep, skin, and the other views is static HTML.
- Focus-area buttons (`data-topic`) only change the active class and show a toast. They do not load a topic.
- The Ask strip (`#askStrip`) prevents submit and toasts: “Search isn't connected yet. This is the interface only.”
- The right-edge chat drawer and the `/chat` page both POST to `/api/chat`. That reaches AyurParam with no retrieval context.
- Sign-in validates the form in the browser, then resets it and toasts that no authentication backend is connected. Nothing is stored.
- Notes, favourites, and personalise buttons only toast.

## Models

| Role | Identity | Where it lives | Used by this repo today |
|---|---|---|---|
| Answer generation | `bharatgenai/AyurParam`, about 2.9B, fine-tuned from Param-1-2.9B-Instruct | Hugging Face Space `25f3001314/ayurparam-api`, ZeroGPU. Weights are not in git. | Yes, through `/api/chat`, with no retrieved context. |
| Dense retrieval | `intfloat/multilingual-e5-small` | Downloaded by `sentence-transformers` at index-build and search time. | Only if someone runs the RAG scripts. Not on the website. |
| Official model facts | arXiv `2511.02374`, DOI `10.48550/arXiv.2511.02374`, HTML `https://arxiv.org/html/2511.02374v2`, license CC BY 4.0 | `rag/pinned_sources.json` | Indexed only when `build_index.py` runs without `--no-pinned-sources`. |

Embedding dimension is read from the loaded model (`get_sentence_embedding_dimension()`), not hardcoded. The intended model is 384-dimensional. Passage text is embedded as `passage: {title}\n{section}\n{text}`. Queries are embedded as `query: {query}`. Vectors are normalized. The FAISS index is `IndexFlatIP`.

There is no local generation model, no LoRA, and no fine-tuning script in this repository.

## Environment variables

| Variable | Read by | Required | Effect |
|---|---|---|---|
| `PORT` | `server.js` | No | Listen port. Default `5173`. |
| `HF_TOKEN` | `build_index.push_to_hub` | Only with `--push-to-hub` | Hugging Face token for `HfApi.upload_folder`. Must be able to write the dataset. Never printed. |

No other environment variables are read. In particular:

- `api/chat.mjs` has no token, timeout, or Space-URL setting.
- `classical_ingest.py` imports `os` only for atomic file replace. It has no secrets.
- Kaggle secret loading is documented in `rag/kaggle_quickstart.md` (`UserSecretsClient().get_secret("HF_TOKEN")` assigned to `os.environ`). That cell is not code in this repo.

## RAG build

`python build_index.py` defaults:

| Flag | Default |
|---|---|
| `--query` | `TITLE_ABS:(Ayurveda OR Ayurvedic OR Panchakarma OR Rasayana OR Prakriti)` |
| `--max-papers` | `500` |
| `--output-dir` | `index_output` (gitignored when it is `rag/index_output/`) |
| `--model` | `intfloat/multilingual-e5-small` |
| `--batch-size` | `64` |
| `--page-size` | `100` (allowed 1–1000) |
| `--timeout` | `45` seconds |
| `--retries` | `5` |
| `--backoff` | `1.0` |
| `--chunk-words` / `--chunk-overlap` / `--min-chunk-words` | `220` / `40` / `50` |
| `--repo-id` | `ashutoshshrimishra/Anvesha` |
| `--pinned-sources` | `rag/pinned_sources.json` |
| `--user-agent` | `AyurParam-RAG/1.0 (+https://github.com/ashutoshshrimishra-cmyk/yurparam-site)` |

Corpus source is the Europe PMC REST API at `https://www.ebi.ac.uk/europepmc/webservices/rest`. Cursor progress is stored in `corpus.jsonl` and `checkpoint.json`. `--fresh` deletes those two files and refetches. A later run with the same query and output directory resumes. Pinned papers are added after the paper cap and replace a Europe PMC row with the same `paper_id`.

Full text (`fullTextXML`) is requested only when Europe PMC marks the record open access and it has a PMCID. Other records keep abstract metadata. Publisher PDFs are not downloaded. JATS parsing drops acknowledgments, references, tables, supplementary material, and author/contact blocks. If the pinned arXiv HTML fetch fails, the short `fallback_summary` in `pinned_sources.json` is indexed instead.

Chunk IDs and dense row order are deterministic. Tiny and exact-duplicate chunks are dropped.

### Index artifacts

One output directory is one index. These files must stay together:

| File | Contents |
|---|---|
| `corpus.jsonl` | Normalized papers. Also the resume store. |
| `checkpoint.json` | Query, cursor, counts, completion. |
| `metadata.sqlite3` | `papers`, `chunks`, and FTS5 `chunk_fts` (`unicode61 remove_diacritics 2`). |
| `index.faiss` | `IndexFlatIP` vectors. |
| `chunk_ids.npy` | Row index → `chunk_id`. Length must equal `index.ntotal`. |
| `manifest.json` | Schema `1.0`, query, model, measured dimension, counts, chunk settings, timestamps. |

`HybridRetriever` refuses to open a directory missing `manifest.json`, `index.faiss`, `chunk_ids.npy`, or `metadata.sqlite3`, and it refuses a dimension or row-count mismatch.

### Retrieval and prompting

`python retriever.py QUERY` defaults: `--index-dir index_output`, `--top-k 8`, `--candidates 50`, `--max-chunks-per-paper 2`. `--model` overrides the manifest model name.

`HybridRetriever.search` embeds the query, takes a dense candidate list and an FTS5 candidate list, and fuses them with reciprocal rank fusion, `1 / (rrf_k + rank)`, default `rrf_k = 60`. FTS input is at most 32 unique Unicode word tokens, each quoted, joined with `OR`, so user text cannot inject FTS operators.

If the query matches `is_model_identity_query` (markers include `ayurparam`, `आयुरपरम`, `who are you`, `तुम कौन`, `आप कौन`, and a few romanized variants), pinned chunks are forced above ordinary hits. Those pinned papers may contribute up to `max(max_chunks_per_paper, 4)` chunks.

`build_grounded_prompt(question, hits, context_char_budget=12000)` numbers the hits that fit the budget, tells the model to cite only those sources, to separate evidence strength, to answer model-identity questions only from `is_pinned` sources, and not to diagnose or prescribe. Nothing in the web app calls this function.

## Classical library

Separate from the Europe PMC index. `classical_sources.json` lists 11 Saktumiva 2 provisional `_new.xml` files from `sushrutaproject1/Sushrutasamhita_Saktumiva2` at ref `main`, plus SARIT `astangahrdayasamhita.xml` from `sarit/SARIT-corpus` at ref `master`. Wisdomlib, Saktumiva 1, alignment files, and other repo files are not in the registry.

Each TEI file is accepted only when its own `teiHeader` availability text matches `license_allowlist` (CC BY-SA 3.0, CC BY-SA 4.0, CC BY 4.0, or public domain). A registry claim does not bypass that check. A rejected source is recorded and the process exits non-zero (`main` returns 2). Suśruta edition status stays `provisional` unless the TEI edition statement itself says otherwise. Passages are `evidence_category: classical_tradition`.

Defaults: `--output-dir classical_output`, `--timeout 45`, `--retries 3`, `--backoff 1.0`. `--refresh` refetches. Without it, `raw/<source_id>.xml` plus its metadata sidecar is reused. `--write-documents` also writes chapter-grouped `classical_documents.jsonl` via `passages_to_retrieval_documents()`.

Outputs: `raw/`, `classical_passages.jsonl`, `classical_manifest.json`, and optionally `classical_documents.jsonl`. These are not copied into `metadata.sqlite3` or `index.faiss`.

## Kaggle artifact exchange

The scripts do not special-case Kaggle paths. The docs assume this layout:

```text
/kaggle/working/yurparam-site/rag/          code (clone or Kaggle input)
/kaggle/working/ayurveda_index/             modern hybrid index
/kaggle/working/classical_library/          classical JSONL and raw TEI
```

Recommended order in `rag/kaggle_quickstart.md` and `rag/README.md`:

1. Install `rag/requirements.txt` (`requests`, `numpy`, `faiss-cpu`, `sentence-transformers`, `huggingface-hub`, `beautifulsoup4`). No LangChain.
2. Pilot with `--max-papers 500`.
3. Search with `retriever.py` against that directory.
4. Resume the same directory with `--max-papers 8000` and without `--fresh`. The live Europe PMC hit count is not pinned in code; 8000 is only the documented upper target.
5. Optional upload: same build command plus `--push-to-hub --repo-id ashutoshshrimishra/Anvesha`, after `HF_TOKEN` is placed in the environment from a Kaggle Secret. `upload_folder` sends the whole output directory as a dataset. Commit message: `Upload Ayurveda literature RAG index`.

There is no download-from-Hub function, no job that copies a Kaggle index back into Vercel, and no server path that reads `index.faiss`. A built index can be searched only by pointing `retriever.py` or `HybridRetriever` at its directory.

Classical and modern outputs are different directories and different schemas. Merging them is not implemented.

## Dependencies and deploy

- Node: no runtime dependencies in `package.json`. Node standard library plus the platform `fetch` used by `api/chat.mjs`.
- Python: only the RAG CLIs need `rag/requirements.txt`.
- Production hosting documented in `README.md`: Vercel for the static site and `/api/chat`, Hugging Face Space for generation. `vercel.json` uses the legacy `builds`/`routes` form (`version: 2`).
- Local and Vercel page routing can diverge for unknown URLs, as noted above.
- The README’s architecture section still describes the site as “a single `index.html`”. That is stale: `/` is `explore.html`, and `/chat` is the old page.

## Boundaries for later work

Observed, not changed in this snapshot:

- The website never retrieves. Ask-a-Question is a toast. Chat is an ungrounded Gradio call.
- Classical passages are not in the hybrid index.
- `prompting.py` is not connected to AyurParam.
- The Space URL, Gradio body shape, and dataset repo id are constants.
- Index build has not been run as part of this snapshot; `rag/index_output/` is absent and gitignored.
- No automated tests are in the tree.

## Issues found while verifying this document

These findings are now tracked, with severities and fix status, in [`AUDIT_REPORT.md`](AUDIT_REPORT.md). The rest of this file still describes commit `f78988b`.

Checked on 11 Dec 2026 by running `server.js` locally and probing every route, and by exercising the Python helpers directly. These are inputs for the Page 2 audit. None is fixed here, and severity is not yet assigned.

1. **Vercel deep links likely lose their CSS and JS.** `explore.html` uses relative URLs (`assets/explore.css`, `assets/explore.js`, `assets/…jpg`). The catch-all route serves `explore.html` for paths such as `/explore/` or `/a/b`, where the browser then requests `/explore/assets/explore.css`. That path also hits the catch-all and returns HTML. This follows from `vercel.json`. It has not been reproduced on a Vercel deployment.
2. **The Vercel chat function has no input validation.** The 1–600 character question check and the 64 KiB body cap exist only in `server.js`. On Vercel, any JSON body is forwarded to the Space.
3. **The chat proxy has no upstream timeout.** Neither `fetch` call in `api/chat.mjs` sets a timeout or abort signal, so a stalled Space holds the request until the platform kills it.
4. **The chat proxy returns internal detail to the browser.** A Gradio error returns the full upstream SSE text as `raw`, and an exception returns `String(err)`.
5. **README author order is wrong.** `README.md` lists “Mohd Nauman, Sravan Gvm, …”. The arXiv API record for 2511.02374 lists Sravan Gorugantu first, then Mohd Nauman, matching `rag/pinned_sources.json`.
6. **Chunk deduplication is global across papers.** `chunk_papers` drops a chunk whose text matches an earlier chunk from any paper. A second record with identical text, such as a duplicate or reprint, therefore gets no chunks and can never be cited. This matches the documented rule but may not be the intended citation behavior.
7. **The classical output directory is not gitignored.** A default run writes about 3 MB of CC BY-SA TEI under `classical_output/raw/`, which `git add .` would pick up.

Verified as described above, with no issue found: page and asset routes and content types; 405, 400, 413 API errors; a live `/api/chat` answer from the Space; FTS input capped at 32 quoted tokens with operator text neutralised; model-identity detection; deterministic chunk IDs; tiny-section drop; the prompt context budget; classical ingestion returning status 2 when any source is rejected.
