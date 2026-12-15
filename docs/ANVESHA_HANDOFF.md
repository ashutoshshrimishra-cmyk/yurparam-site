# ANVESHA handoff (for any agent or person picking this up)

Written 2026-12-15. Contains no secrets. Never put tokens, keys or env values in this repo, in commits or in chat.

## 1. What this is
- ANVESHA: Ayurveda research-intelligence website, built on AyurParam, for team **Kayakalp** (AyushTech Innovate finale, 15-18 Dec 2026).
- It is a **separate project** from AACHARYA (another team's clinical project). Do not mix their files, tokens, repos or Spaces.
- Owner: Ashutosh Shri Mishra. Ayurveda content reviewer: Dr. Apurva (ITRA Jamnagar).

## 2. Where things are
- Repo: `ashutoshshrimishra-cmyk/yurparam-site` (private). Work branch: `feature/research-explorer-ui` (PR #1). `main` is the old chat site; nobody pushes to `main` without the owner.
- Backup of old main: tag `pre-explorer-main` (commit cdd3c32).
- Latest known commits on the branch: fbac35a (merge of Kiro audit fixes + live panels), 8cf538a (finding relevance counts approved expansions).
- Pages: `explore.html` (Explorer, 6 tabs), `index.html` (chat). Scripts: `assets/explore.js`, `assets/cards-live.js`, `assets/live-panels.js` (fills every tab from the live payload, no hard-coded topic text), `assets/filters.js`.
- Proxy: `api/chat.mjs` (forwards research fields incl. a small `meta`); local server: `server.js` (serves only listed pages; probes for /data, /rag, /.git, /.env return 404).
- Research API: `rag/` (pipeline) and `rag_space/` (FastAPI app: `GET /health`, `POST /search`). Retrieval only, no language model. Audience fixed to `public`.
- Index: `m1_index/` (about 268 MB, 25,434 classical + 2,351 modern chunks). Never commit it. Private HF dataset `ashutoshshrimishra/ayurparam-rag-index` (private, commit f8f79ad, 10 files, built 2026-12-14T15:51:59Z).
- Deploy tools: `tools/upload_rag_index.py`, `tools/deploy_rag_space.py` (private Docker Space, CPU basic; asks for a read token with getpass).

## 3. Hugging Face accounts (as stated by the owner)
- `25f3001314`: older account; AyurParam chat Space (Gradio, ZeroGPU) and the clinical pre-trained / fine-tuned model work. ZeroGPU quota is currently exhausted, so model-mode chat fails.
- `ashutoshshrimishra`: newer account; holds the private RAG index dataset and the planned private research Space. A Kaggle upload to it failed earlier (account age); the index was uploaded from the Codespace instead.

## 4. How to run locally (Codespace, repo root)
1. RAG: `ANVESHA_RAG_DIR=$PWD/rag ANVESHA_INDEX_DIR=$PWD/m1_index setsid nohup python3 -m uvicorn app:app --app-dir rag_space --host 127.0.0.1 --port 7860 >/tmp/rag.log 2>&1 < /dev/null &` (needs about 45-70 s to load).
2. Site: `PORT=3000 AYURPARAM_RAG_API_URL=http://127.0.0.1:7860 AYURPARAM_RAG_TIMEOUT_MS=60000 setsid nohup node server.js >/tmp/server.log 2>&1 < /dev/null &`
3. Open `/explore.html` on forwarded port 3000.
4. Production (Vercel) has NO research backend yet: set `AYURPARAM_RAG_API_URL` (and `AYURPARAM_RAG_TOKEN` for a private `.hf.space` host) only after the research Space exists. Deploy with `npx vercel --prod --force`, and only after the owner says so.
5. Tests: `npm test`; `python -m pytest rag/tests training/tests anvesha_modules`; `npm run lint:py`.

## 5. Owner decisions already made
- Licence lanes: cleared / review (local index only) / pending / blocked. Public export only for cleared and redistributable sources.
- 15 Dec: SARIT-based sources `sushruta_saktumiva2_uttaratantra_58_66`, `sarit_astangahrdayasamhita`, `sarit_carakasamhita` stay **cleared**. Basis: each TEI header states CC BY-SA 3.0 (checked 15 Dec). ShareAlike applies to derivatives; attribution + licence notice must show with every passage; the underlying printed editions were not checked; not legal advice. The Gulabkunverba 1949 Charaka translation stays `review`; Siddhanta Kosha stays `pending`.
- Language policy: users type English or Hindi (Devanagari). No Hinglish support. Loose romanised Sanskrit verses are the one exception.
- No fine-tuning of AyurParam now. Do not use `eval_private/` for keyword data. The doctor's keyword sheet goes only to the doctor and stays out of the repo.

## 6. Rules for every agent
- Commit messages: `-m` only, no `Co-Authored-By`, no `Claude-Session` lines.
- Push only to `feature/research-explorer-ui`, fast-forward only (`git pull --ff-only` first). Never force-push, never rewrite history, never touch `main`.
- Never print or store tokens. Mask `hf_...` patterns in output.
- Never promise "zero hallucination", "100% recall" or "never used for AI training". No accuracy claims without a measurement. Say "not found in the searched sources", never "no research exists". Thresholds stay "uncalibrated".
- Public UI shows title, journal, year, PMID/DOI link and an "N records not displayed" count, never abstract text of review-lane records.
- Do not weaken emergency handling (112; Tele-MANAS 14416). Emergency wording is not approved yet; do not invent it.
- Stop and ask the owner for: licence changes, anything public (HF push of a public repo, deploy), merge to main, secrets or paid services, medical-safety wording, contradicting sources, switching the production default mode, verse attributions.
- Parallel work: before editing, run `git status` and `git pull --ff-only`. If a file is modified by someone else, do not overwrite it.

## 7. Known gaps and open items
- Production has no research backend (see 4.4). Next step: create the private research Space with `tools/deploy_rag_space.py`, then set the Vercel env vars.
- 5 pytest tests still expect the old `review` lane for the three SARIT sources; being aligned (tests only, data unchanged).
- Retrieval coverage is thin for many queries (for example, "Giloy liver injury" returns one loosely related case report). That is an index-size limit, not a UI fault.
- Open owner decisions: production default mode (research vs model); approved emergency wording EN + HI; Charaka Su 5.79 verse check; romanised-shloka folding in the index; whether approved approximate keywords may enter search.
- An HF token appeared earlier in an agent chat and a log: the owner must revoke it and create a new one.
