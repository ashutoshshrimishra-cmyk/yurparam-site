# ANVESHA

A chatbot and research explorer for learning basic Ayurveda concepts and classical Sanskrit/Ayurvedic terminology.

Built by **Team Kayakalp** (Ashutosh Shri Mishra, Shravani Gawade) as a proposal submission for **Techfest 2026-27's AyushTech Innovate: National Open Ayurveda AI Challenge** (IIT Bombay, Ministry of Ayush, AIIA).

> This README was written with AI assistance (Claude) based on this project's own test results and the model publisher's own published paper, as an honest, evidence-backed account of the project — not marketing copy.

## Contents

1. [Status](#1-status) · 2. [Live links](#2-live-links) · 3. [Scope](#3-scope) · 4. [Model and evidence](#4-model-and-evidence)
5. [Repository map](#5-repository-map) · 6. [Research papers and sources](#6-research-papers-and-sources) · 7. [Fine-tuning](#7-fine-tuning)
8. [Where everything runs](#8-where-everything-runs) · 9. [Hugging Face tokens](#9-hugging-face-tokens)
10. [Deploy step by step](#10-deploy-step-by-step) · 11. [Infrastructure limits](#11-infrastructure-limits) · 12. [Troubleshooting](#12-troubleshooting)
13. [Local development](#13-local-development-and-tests) · 14. [Team](#14-team) · 15. [Disclaimer](#15-disclaimer)

---

## 1. Status

A **proposal-stage research prototype**. It is **not a finished product** and **not a medical tool**. It shows, with evidence, where an off-the-shelf Ayurveda LLM is and isn't reliable today, and what a responsible next step (source-grounded retrieval) looks like.

## 2. Live links

| What | Link |
|---|---|
| Website — research explorer at `/`, chatbot at `/chat` | https://yurparam-site.vercel.app |
| Model backend (Hugging Face Space, Gradio, ZeroGPU) | https://huggingface.co/spaces/25f3001314/ayurparam-api |
| Base model | https://huggingface.co/bharatgenai/AyurParam |
| Research paper | https://arxiv.org/abs/2511.02374 |
| Source code | https://github.com/ashutoshshrimishra-cmyk/yurparam-site |

## 3. Scope

**For:** basic curiosity about Ayurveda concepts (Dosha, Dhatu, Agni, Panchamahabhuta); learners of Sanskrit/classical vocabulary; students and researchers wanting a non-prescriptive introduction; a starting point for further reading, not a source of final answers.

**Not for (today):** practitioner-facing or clinical use; diagnosis, treatment planning, remedy or medication guidance; accuracy claims on Panchakarma, procedural or disease-specific questions; replacing a qualified practitioner or doctor. This limit is based on the publisher's own benchmark and our own testing (Section 4).

## 4. Model and evidence

- **Base model:** [`bharatgenai/AyurParam`](https://huggingface.co/bharatgenai/AyurParam), 2.9B parameters, fine-tuned from Param-1-2.9B-Instruct ([arXiv:2507.13390](https://arxiv.org/abs/2507.13390)) by the BharatGen Team on digitized classical texts (Charaka, Sushruta, Ashtanga Hridaya), clinical guidance and about 4.75M generated English + Hindi question–answer pairs (SFT on H100s).
- **Paper:** "AyurParam: A State-of-the-Art Bilingual Language Model for Ayurveda" — Sravan Gorugantu, Mohd Nauman, Vijay Devane, Shyam Pawar, Viraj Thakur, Kundeshwar Pundalik, Piyush Sawarkar, Rohit Saluja, Maunendra Desarkar, Ganesh Ramakrishnan. Submitted 4 Nov 2025; v2 posted 8 Oct 2026 (author order as listed by arXiv for v2). 📄 https://arxiv.org/abs/2511.02374v2

**Publisher's benchmark** — BhashaBench-Ayur, 14,963 questions (9,348 English + 5,615 Hindi):

| Split | Accuracy |
|---|---|
| Overall | 39.97% |
| English / Hindi | 41.12% / 38.04% |
| Easy / Hard | 43.93% / 31.21% |

Best in its size class, but still wrong on about 6 of every 10 structured questions. The authors' own limitations: no safety mechanism against harmful medical advice; not clinically validated; ignores patient history and contraindications; training texts predate 2024; inherits cultural biases of classical sources; Hindi lags English.

**Our independent test:** 251 live questions, **150 (59.8%) flagged** as likely off-topic, hallucinated or self-contradicting. Failure patterns: (1) ignores "answer only in Hindi"; (2) repetition collapse on short prompts such as "hii"; (3) invents and answers its own follow-up questions; (4) training-data leakage (once claimed to be "an AI developed by OpenAI"); (5) confident fabrication despite a "say don't know" instruction; (6) no topic restriction (answers unrelated requests). Classical-terminology questions are the most reliable, Panchakarma/procedural the least. The Hindi gap is a property of the model, not of this frontend; it can only be partly mitigated here (re-prompting, language detection and retry). Full evidence: [Honest Positioning & Safety Evidence document](https://claude.ai/artifact/YU18Xuz9yQ4gAggQdxrG77).

**Planned fix:** ground answers in retrieval over classical texts and literature, so every statement traces to a cited passage. This is the retrieval-only research API described in Section 8–10.

---

## 5. Repository map

```
yurparam-site/
├── index.html            chatbot page, served at /chat
├── explore.html          research explorer, the default page (/)
├── assets/               explore.js, cards-live.js, live-panels.js, filters.js, personal.*, CSS, images
├── api/                  Vercel serverless functions: chat.mjs (proxy), upload.mjs, upload_templates.mjs, sanskrit_check.mjs
├── server.js             local static server + /api/chat adapter (npm run dev)
├── vercel.json           routes and builds        .vercelignore  keeps private folders out of the deploy
├── rag/                  the RAG pipeline (see below)
├── rag_space/            FastAPI app (app.py), Dockerfile, requirements.txt for the research API
├── tools/                deploy_rag_space.py, upload_rag_index.py, demo_fetch.py, keyword_mapping_outputs.py, ...
├── training/             research_v3_colab.py (adapter training/eval), space_check.py, tests/
├── anvesha_modules/      review helpers: mapping_guard, reviewer_agreement, study_design_tiers.md, ...
├── tests/node/           Node tests for the proxy, server and upload
└── docs/                 specs and logs: RESEARCH_API.md, ARCHITECTURE_CURRENT.md, ANVESHA_HANDOFF.md,
                          DECISIONS.md, PROGRESS.md, TRAINING_V3.md, classical-source licence reviews, ...
```

### What is inside `rag/`

| Group | Files |
|---|---|
| Building the index | `build_index.py` (Europe PMC + pinned arXiv paper), `classical_ingest.py` (licence-gated TEI texts), `unified_index.py` (classical + modern collections, hybrid words + character n-grams + dense, RRF), `index_config.json` |
| Searching and the API core | `research_api.py` + `research_api_config.json`, `retriever.py`, `query_rules.py`, `lexicon.py`, `sanskrit_search.py`, `keyword_mapping.py`, `concept_mapping.py` |
| Literature search and gap analysis | `literature_search.py`, `literature_sources.py`, `literature_vocab.py`, `research_gaps.py`, `literature_config.json`, `literature_concepts.json` (Section 10.8) |
| Evidence and safety rules | `evidence.py`, `evidence_tiers.py`, `study_extraction.py`, `gap_engine.py`, `claim_check.py`, `citations.py`, `answer_guards.py`, `agents.py`, `*_config.json` |
| Classical sources and licence lanes | `classical_sources.json` (13 sources, `licence_lane.status` each), `classical_display.json`, `pinned_sources.json`, `source_candidates.json`, `caraka_*`, `verse_review.py` |
| Generator / adapter side | `generator.py`, `prompting.py`, `research_prompt.py`, `research_scorer.py`, `eval_abc.py`, `eval_retrieval.py`, `model_eval.json` |
| Other | `i18n/` (en, hi), `tests/` (30 test files), `README.md`, `CLASSICAL_LIBRARY.md`, `kaggle_quickstart.md`, `requirements*.txt` |

Generated data (indexes, downloaded corpora, vectors) is **never committed**; see Section 6.

## 6. Research papers and sources

| What | Count | Where |
|---|---|---|
| Modern literature, pilot corpus (Europe PMC) | **500 papers**: 109 with licence-gated full text, 391 abstract-only | raw records in a local `m1_work_500/` folder (`corpus.jsonl` + `checkpoint.json`) |
| Modern literature, demo index | **676 papers** (pilot + demo topics) | built index |
| Pinned official paper | 1 (arXiv 2511.02374, v2) | fetched at build time by `rag/pinned_sources.json` |
| Classical texts | **13 sources**: 11 Suśruta Saktumiva 2 files, SARIT Aṣṭāṅgahṛdaya, SARIT Caraka; **25,434 passages** | registry `rag/classical_sources.json`; downloads under `classical_library/raw/` |
| Full literature corpus | about **8,000 papers**: planned, **not built** | — |

The index folders (`m1_index/`, `m1_index_500/`, `classical_library/`) are git-ignored and are shared only through the private dataset `ashutoshshrimishra/ayurparam-rag-index`. Chunk counts differ between builds (the docs record 4,026 and 5,771 modern chunks for the pilot and demo indexes, and 2,351 in the index last uploaded); **the number that is live is reported by `GET /health` → `index_chunks`**.

Full text is indexed only for open-access papers with a PMCID and a CC0 / CC BY / CC BY-SA licence; non-commercial or no-derivative papers are indexed as abstract metadata only. Publisher PDFs are never downloaded.

## 7. Fine-tuning

- **The website's research mode uses no language model.** It is retrieval only. AyurParam itself is **not** fine-tuned here, and the current decision is not to fine-tune it now.
- **What exists:** a small *research adapter* (QLoRA 4-bit, LoRA r=16) trained to answer a question **from numbered sources with citations** (or abstain). Training data is a private set of 1,000 train and 100 validation records (not in this repo). The v2 adapter lives in the private model repo `ashutoshshrimishra/ayurparam-research-adapters`. The v3 training/evaluation script is `training/research_v3_colab.py` (one T4 GPU, Colab or Kaggle); its design and metric are in [`docs/TRAINING_V3.md`](docs/TRAINING_V3.md). No v3 results are recorded in the repo.
- **What the numbers mean:** the owner-reported v2 eval on 40 questions (strict 65%, basic 100%, invented IDs 0, findings 56%) is **not reproduced** here. The scorer (`rag/research_scorer.py`) measures answer format and faithfulness to the given sources — **not** scientific or medical accuracy. The doctor-reviewed target of 70% has not been measured.
- **What it can do:** write a source-grounded answer with citations in English or Hindi from retrieved passages, and say when sources do not support a claim. **What it cannot do:** give dosing, diagnosis or treatment, or claim medical accuracy.

---

## 8. Where everything runs

```
Browser ── Vercel: explore.html (/), index.html (/chat), api/*.mjs
              │
              ├─ research mode (AYURPARAM_RAG_API_URL set) ──▶ RAG research API  ──▶ index (private HF dataset)
              │                                                 FastAPI, retrieval only; AWS EC2 now, or private HF Space
              └─ model mode (fallback) ─────────────────────▶ HF Space 25f3001314/ayurparam-api ─▶ AyurParam (ZeroGPU)
```

PDF chat uses a separate grounded path: Gemini transcribes the uploaded PDF using
the selected Sanskrit-aware OCR instructions, Vidyut analyzes Sanskrit words, the
user's question plus Sanskrit terms are retrieved from the configured RAG database,
and AyurParam simplifies an answer using only the returned evidence. If RAG is not
configured or unavailable, PDF questions fail clearly rather than falling back to
an ungrounded model answer. The RAG service itself remains retrieval-only.

| Part | Runs on | Name | Needs a secret |
|---|---|---|---|
| Website + proxy functions | **Vercel** | `yurparam-site.vercel.app` | Vercel environment variables |
| Model chat backend | **Hugging Face Space** (Gradio, ZeroGPU) | `25f3001314/ayurparam-api` | none for visitors |
| RAG research API (`rag_space/app.py` + `rag/`) | **AWS EC2** (systemd service `anvesha`, port 7860) or private Space `ashutoshshrimishra/ayurparam-rag-api` | EC2 address / Space URL | HF read token to download the index |
| Search index | **private HF dataset** | `ashutoshshrimishra/ayurparam-rag-index` | read (download) / write (upload) |
| Code mirror for EC2 (`rag/`, `app.py`, `requirements.txt`) | **private HF dataset** | `ashutoshshrimishra/anvesha-code` | read / write |
| Adapter training | **Colab / Kaggle** | `ashutoshshrimishra/ayurparam-research-adapters` | `HF_TOKEN` notebook secret |

Two Hugging Face accounts are involved: `25f3001314` (older; the chat Space) and `ashutoshshrimishra` (newer; everything RAG). A token only works for repos its own account owns or has been given.

Research-mode rules: the audience is fixed to `public`; only licence-cleared, redistributable items are returned; thresholds are *uncalibrated* and are not accuracy measures; records withheld for licence review are only counted, never shown as abstract text. API reference: [`docs/RESEARCH_API.md`](docs/RESEARCH_API.md).

## 9. Hugging Face tokens

A token is a password for the Hub. **Never** put one in Git, a README, chat, a screenshot or a command line.

**Create**

1. Log in at https://huggingface.co **as the account that owns the repo** (`ashutoshshrimishra` for the RAG dataset and code mirror; `25f3001314` for the chat Space).
2. **Settings → Access Tokens → Create new token → Fine-grained**, and select only the repos it needs.
3. **Read token** (runtime: EC2, Space, Vercel) — read access to the specific repos. **Write token** (uploads only) — write access to one repo; delete it afterwards.
4. Name it after where it is used (for example `anvesha-ec2-read`), copy it once, and use a different token per place so one leak can be revoked alone.

**Where it goes**

| Place | How |
|---|---|
| Your terminal | `hf auth login`, then `hf auth whoami` |
| EC2 | the `set +o history` method below; for a service that downloads at start-up, `Environment=HF_TOKEN=...` in the systemd unit |
| Hugging Face Space | Space → Settings → Variables and secrets → secret `HF_TOKEN` |
| Vercel | Settings → Environment Variables: `AYURPARAM_RAG_TOKEN` (and `HF_TOKEN` for the chat Space); sent only to `*.hf.space` hosts |
| Colab / Kaggle | the notebook's Secrets panel, name `HF_TOKEN` |

**Type a token on a server without leaving it in history.** A token typed on its own line runs as a command and is saved in `~/.bash_history`.

```bash
set +o history
export HF_TOKEN='paste-the-token-here'
set -o history
```

Afterwards: `unset HF_TOKEN; history -c`. Check it is set without printing it: `[ -n "$HF_TOKEN" ] && echo set || echo not set`.

**If a token leaks:** revoke it at Settings → Access Tokens, create a new one, update every place above, clear shell history on the machines where it was typed, and restart the services that used it.

---

## 10. Deploy step by step

Fresh setup order: **10.3 index → 10.4 or 10.5 RAG API → 10.1 website**. For updates, jump to the part you changed.

### 10.1 Website on Vercel

Deploys `index.html`, `explore.html`, `assets/` and `api/*.mjs`. `.vercelignore` keeps `rag/`, `tools/`, `training/`, `docs/` and data out.

```bash
npx vercel login
npx vercel link            # once
npx vercel --prod
```

Environment variables (dashboard → Settings → Environment Variables, or `npx vercel env add NAME production`):

| Variable | Purpose |
|---|---|
| `AYURPARAM_RAG_API_URL` | **https** URL of the RAG API. Required for PDF-grounded answers; set → research mode for regular chat |
| `AYURPARAM_RAG_TOKEN` | read token; sent only when the URL ends in `.hf.space` |
| `AYURPARAM_RAG_TIMEOUT_MS` | optional, default 20000 (use 60000 on a slow host) |
| `AYURPARAM_LITERATURE_WAIT_MS`, `AYURPARAM_LITERATURE_TIMEOUT_MS` | optional; how long one `/api/literature` call waits for the databases (default 8000, at most 25000) and its hard timeout (default wait + 15000). The page repeats the call while the search is still running |
| `AYURPARAM_CHAT_API_URL`, `AYURPARAM_CHAT_TIMEOUT_MS` | optional; default is the `25f3001314/ayurparam-api` Gradio endpoint, 55000 ms |
| `HF_TOKEN` | optional; for the chat Space, sent only to `*.hf.space` |
| `GEMINI_API_KEY` | Gemini OCR for PDF uploads (`/api/upload`) |
| `GEMINI_MODEL` | optional; model used for that OCR |

The Sanskrit checker (`api/sanskrit_check.mjs`, `tools/sanskrit_check.py`) uses Vidyut and its data on the EC2 host; setup and source notices belong in `rag/lexicon-data/README.md`, and the lexicon data is excluded from Vercel.

Variables apply at deploy time: redeploy after changing one. The proxy **rejects `http://`** except for `localhost`; see 10.5 step 7 for EC2.

### 10.2 Model Space (Gradio, ZeroGPU)

Separate code, not in this repo. Pull, edit, push:

```bash
hf auth login                       # as 25f3001314
hf download 25f3001314/ayurparam-api --repo-type space --local-dir ayur-space
hf upload 25f3001314/ayurparam-api ayur-space . --repo-type space
```

### 10.3 Build and upload the index (private dataset)

Build offline on Kaggle or a machine with enough memory ([`rag/README.md`](rag/README.md), [`rag/kaggle_quickstart.md`](rag/kaggle_quickstart.md)), then upload. The upload script verifies the manifest and checksums and **refuses to run if the dataset is public**.

```bash
hf auth login && hf auth whoami        # ashutoshshrimishra
python3 tools/upload_rag_index.py --index-dir m1_index
```

### 10.4 RAG API on a private Hugging Face Space (CPU)

```bash
python3 tools/deploy_rag_space.py
```

Creates or updates the private Docker Space `ashutoshshrimishra/ayurparam-rag-api`, uploads `rag_space/` and the `rag/` modules it needs (no index, no data), and asks for the read token with a hidden prompt. The Space is `https` already. Put its URL in `AYURPARAM_RAG_API_URL` and a read token in `AYURPARAM_RAG_TOKEN` (10.1).

### 10.5 RAG API on AWS EC2

Runs today as the systemd service `anvesha` (`uvicorn app:app`, port 7860) under `/opt/anvesha` (`venv/`, `app/`). Layout: `/opt/anvesha/app/app.py` and `/opt/anvesha/app/rag/`.

**1. Launch** (AWS Console → EC2 → Launch instance): Ubuntu Server 24.04 LTS; about 4 GB RAM (the service uses roughly 1–1.4 GB) and 20 GB+ disk; a key pair. Security group: SSH (22) from **your IP only**. Give the instance an **Elastic IP** so its address survives a stop/start.

**2. Prepare**

```bash
sudo apt update && sudo apt install -y python3-venv python3-pip
sudo mkdir -p /opt/anvesha && sudo chown ubuntu:ubuntu /opt/anvesha
python3 -m venv /opt/anvesha/venv && /opt/anvesha/venv/bin/pip install -U huggingface_hub
```

**3. Download the code** from the private mirror (read token — Section 9):

```bash
set +o history; export HF_TOKEN='paste-the-read-token-here'; set -o history
/opt/anvesha/venv/bin/hf download ashutoshshrimishra/anvesha-code --repo-type dataset --local-dir /opt/anvesha/app
ls /opt/anvesha/app/rag | head          # the CLI can print "Downloaded" even after a 401, so check the files
/opt/anvesha/venv/bin/pip install -r /opt/anvesha/app/requirements.txt
unset HF_TOKEN
```

**4. Index.** At start-up `app.py` uses `ANVESHA_INDEX_DIR` if it holds `manifest.json`; otherwise it downloads `ANVESHA_INDEX_REPO` with `HF_TOKEN`. The default folder `/tmp/anvesha_index` is **wiped on reboot** — set it to a persistent folder such as `/opt/anvesha/index`.

**5. Service** — `sudo nano /etc/systemd/system/anvesha.service` (an example; compare with `systemctl cat anvesha`):

```ini
[Unit]
Description=ANVESHA research API
After=network.target

[Service]
User=ubuntu
WorkingDirectory=/opt/anvesha/app
Environment=ANVESHA_RAG_DIR=/opt/anvesha/app/rag
Environment=ANVESHA_INDEX_DIR=/opt/anvesha/index
ExecStart=/opt/anvesha/venv/bin/uvicorn app:app --host 127.0.0.1 --port 7860
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

`--host 127.0.0.1` keeps the port private once HTTPS (step 7) is in front. For a quick test without HTTPS use `0.0.0.0` and open port 7860 to your own IP only.

**6. Start and verify**

```bash
sudo systemctl daemon-reload && sudo systemctl enable --now anvesha
sleep 25; systemctl is-active anvesha
sudo journalctl -u anvesha -n 30 --no-pager | grep -E "ready|Traceback|startup complete"
curl -s localhost:7860/health | python3 -m json.tool | head -40
curl -s -X POST localhost:7860/search -H "Content-Type: application/json" -d '{"question":"Panchakarma benefits"}' | head -c 600
```

Healthy means `active`, a log line `ready in … s`, and `"ready": true, "error": null` in `/health`. A `faiss.swigfaiss_avx2` line is a normal faiss fallback, not an error.

**7. HTTPS — Vercel only calls `https://` URLs, but the EC2 service speaks plain `http`.**
This repo contains no domain or TLS configuration for EC2, so the connection must be set up (or confirmed) with one of these:

| Option | What you need | Result |
|---|---|---|
| **A. Domain + Caddy (recommended)** | a domain name; a DNS **A record** for a name such as `api.yourdomain.com` pointing to the Elastic IP; security group open on 80 and 443 | permanent `https://api.yourdomain.com` with an automatic Let's Encrypt certificate |
| B. Cloudflare Tunnel | free Cloudflare account; `cloudflared` on EC2 | `cloudflared tunnel --url http://localhost:7860` prints a random `https://….trycloudflare.com` URL — **changes on every restart, demo only**; a permanent tunnel needs a domain on Cloudflare |
| C. AWS load balancer + ACM | a domain; an Application Load Balancer with a free ACM certificate | managed HTTPS, more setup and cost |
| D. Move the API to a private HF Space | nothing new | `https` and token protection already included (10.4) |

Option A in detail. A domain name is bought at any registrar (or Route 53); then add the A record there, wait until `nslookup api.yourdomain.com` shows the Elastic IP, and:

```bash
sudo apt install -y debian-keyring debian-archive-keyring apt-transport-https curl
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | sudo tee /etc/apt/sources.list.d/caddy-stable.list
sudo apt update && sudo apt install -y caddy
printf 'api.yourdomain.com {\n    reverse_proxy 127.0.0.1:7860\n}\n' | sudo tee /etc/caddy/Caddyfile
sudo systemctl reload caddy
curl -s https://api.yourdomain.com/health | head -c 200
```

Then set `AYURPARAM_RAG_API_URL=https://api.yourdomain.com` on Vercel and redeploy (10.1). `AYURPARAM_RAG_TOKEN` is only sent to `*.hf.space`, so **this endpoint has no login**: keep SSH restricted, and add access control at Caddy or the security group if the data must stay private.

**Update the code on EC2**

On your machine, upload the new `rag/` (10.6). Then on EC2:

```bash
cp -a /opt/anvesha/app/rag /opt/anvesha/rag.bak-$(date +%Y%m%d-%H%M)       # backup, outside the app folder
set +o history; export HF_TOKEN='paste-the-read-token-here'; set -o history
/opt/anvesha/venv/bin/hf download ashutoshshrimishra/anvesha-code --repo-type dataset --include "rag/*" --local-dir /opt/anvesha/app
unset HF_TOKEN
grep -c question_display_terms /opt/anvesha/app/rag/research_api.py         # example: proves a new function arrived
sudo systemctl restart anvesha
sleep 25; systemctl is-active anvesha; sudo journalctl -u anvesha -n 30 --no-pager | grep -E "ready|Traceback|startup complete"
```

Roll back after a `Traceback` (use the real backup name from `ls /opt/anvesha`):

```bash
sudo systemctl stop anvesha
rm -rf /opt/anvesha/app/rag && cp -a /opt/anvesha/rag.bak-YYYYMMDD-HHMM /opt/anvesha/app/rag
sudo systemctl start anvesha
```

Never run `cp -a <backup> /opt/anvesha/app/rag` while `rag/` still exists: it copies the backup *inside* it instead of replacing it.

### 10.6 Upload `rag/` to the private code mirror

Needs a **write** token for `ashutoshshrimishra` (delete it afterwards). Only tracked files under `rag/` are uploaded — no index, no `m1_*` folders, no data. The script stops if the dataset is public.

```bash
mkdir -p /tmp/anvesha-export && git archive HEAD rag | tar -x -C /tmp/anvesha-export
python3 - <<'EOF'
from huggingface_hub import HfApi
api = HfApi()
repo = "ashutoshshrimishra/anvesha-code"
assert api.dataset_info(repo).private is True, "dataset is public - stop"
commit = api.upload_folder(repo_id=repo, repo_type="dataset", folder_path="/tmp/anvesha-export/rag",
                           path_in_repo="rag", commit_message="Update rag/ from yurparam-site")
print(commit.oid)
EOF
```

### 10.7 Adapter training (Colab / Kaggle)

Run `training/research_v3_colab.py` with `MODE` set at the top (`data_check`, `eval_only`, `smoke`, `full`); steps and settings are in [`docs/TRAINING_V3.md`](docs/TRAINING_V3.md). Store `HF_TOKEN` (write access to the private adapters repo) in the notebook's Secrets panel.

---

### 10.8 Literature search and gap analysis (Explorer)

The Explorer searches PubMed, Europe PMC, OpenAlex and Crossref live (`POST /literature` on the RAG API, `api/literature.mjs` on Vercel, `assets/literature-panels.js` in the page). It does not need the index, so it keeps working while the index is loading. Decisions: D-87 to D-90.

- **What the page shows:** a Search Coverage card (terms used, databases, counts, coverage checks), retrieved studies in three categories (direct Ayurvedic research, specific formulations, related contemporary research) with show-all, the exact queries (search log), and the redesigned *Research Gap & Future Directions* section (evidence landscape, gap candidates in six categories, potential directions, evidence confidence, opportunity cards).
- **Gap analysis is withheld** until the coverage checks pass (`rag/literature_config.json`, section `coverage`). Every threshold is uncalibrated and is labelled so on the page.
- **Metadata only:** titles, journals, years, links, study type. No abstract text leaves the server (D-16, D-81).
- **Environment (RAG API host):** `ANVESHA_CONTACT_EMAIL` (optional, sent in the User-Agent and as `mailto` so the databases can contact you; never hard-coded), `NCBI_API_KEY` (optional, raises the PubMed rate limit), `ANVESHA_KEYWORD_MAPPING` (optional path to the owner keyword file kept outside the repository; **leave unset on a public deployment**, D-78).
- **Hosts the RAG machine must reach:** `eutils.ncbi.nlm.nih.gov`, `www.ebi.ac.uk`, `api.openalex.org`, `api.crossref.org`. Europe PMC can need 20 to 60 s per call from some networks; the page shows it as "Partly read" and keeps going. Crossref may answer HTTP 429 under load; the search log shows it.
- **Load limit:** at most 4 different searches run at once (`run.max_running_jobs`); more get HTTP 429 and the page retries. Results are cached for an hour.
- **Deploying only this feature:** copy `literature_*.py`, `literature_*.json`, `research_gaps.py` and `rag_space/app.py` next to the existing `rag/` files. They use only `text_normalize`, `evidence` and `keyword_mapping`, so the existing index keeps working; copying the whole branch-head `rag/` needs the rebuilt index (the n-gram folding id changed, `/search` would answer 503 `index_not_ready`).

### 10.9 Grounded answers (AyurParam writes from the retrieved sources)

Normal questions can get an answer written by AyurParam, **only from the sources the search found**, instead of just a list. It is **switched on in `rag/generator_config.json`** (provider `gradio_space`, D-104), but nothing changes until the Space URL is set on the RAG host and the Vercel switch below is on. Design and rules: `docs/RESEARCH_API.md` ("Grounded answer"), decisions D-91 to D-95 and D-104.

- **Flow:** question → RAG `/search` → the displayed modern sources → AyurParam (research Space) writes → `rag/claim_check.py` keeps only sentences that cite a displayed source and pass the checks → the page shows the label, the answer and the sources.
- **`mode` in the response:** `grounded_answer` (label + checked answer) or `retrieval_only` (today's output). Nothing retrieved, an emergency question, a model error or timeout (for example the ZeroGPU quota is used up), or no sentence surviving the check all give `retrieval_only`; the model is not called when there are no sources.
- **To switch it on:** (1) start the research Space (`app_research.py`); (2) on the RAG host set `ANVESHA_GENERATOR_SPACE_URL=https://<space-host>.hf.space` and `HF_TOKEN`, (`rag/generator_config.json` already has `"enabled": true, "provider": "gradio_space"`), then restart the API (`/health` shows `generator`); (3) on Vercel set `AYURPARAM_GROUNDED_ANSWER=1` (optional `AYURPARAM_GROUNDED_TIMEOUT_MS`, default 25000 on top of the retrieval timeout) and redeploy. To switch it off again, remove any one of the three (or set `"enabled": false`).
- **What "checked" means:** a deterministic word-level check (citation, numbers, identifiers, design words, negation and direction against the best-matching source sentence). Its thresholds are uncalibrated and it is not an accuracy measure. It does not catch every wrong sentence; for example a sentence that is mostly supported but adds one wrong clause can pass.

### 10.10 Two lanes, the AyurParam summary and sample questions

One question can now show **Modern research** and **Ayurveda (classical)** side by side in the explorer (Integrated tab), with the AyurParam summary between them. Every study and every classical passage is linked; the Sanskrit text, work and verse reference, licence and SARIT attribution are shown for each classical passage; records in the licence-review lane appear only as "N records not displayed" with title, journal, year and link (never their text). Design: `docs/RESEARCH_API.md` ("Two lanes"), decisions D-96 to D-101.

- **Switches (Vercel project settings or `.env.local`):** `AYURPARAM_CLASSICAL_SECOND_PASS` is **on unless set to `0`** (a lane that came back empty, or verses that name none of the question's terms, get one more search; a full lane is never searched again) and `AYURPARAM_MODEL_WRITES_ANSWER=1` (off by default; AyurParam writes a short answer from the retrieved passages, asked by the page through `POST /api/summary` after the search, so the model has a whole request's time; checked sentences are the answer, unmatched model text is shown with a label). `AYURPARAM_TOPIC_CHECK` is on unless `0`. Optional: `AYURPARAM_MODEL_TIMEOUT_MS` (35000 in `/api/chat`, 48000 in `/api/summary`), `AYURPARAM_TOTAL_BUDGET_MS` (55000).
- **The RAG API must be updated for two things:** `POST /verify` and the `url` of classical references (`rag/research_api.py`, `rag/agents.py`, `rag_space/app.py`). Until it is, the website still works: classical items show "edition link not provided", and a model summary is not shown (the line says it could not be checked). Update the EC2 / Space copy the usual way (10.5, 10.4); this repository does not deploy anything.
- **If the model does not answer** the page shows exactly: `AyurParam model did not respond; showing retrieved evidence only.` and the retrieved evidence.
- **Sample questions:** `tools/check_demo_questions.mjs` runs the candidates in `tools/demo_question_candidates.json` through the real `/api/chat` handler against the live retrieval API, keeps only the questions that returned results, writes `assets/demo_questions.json` (the chips in the chat and the explorer) and `docs/demo_questions.md` (counts per question). Until it has run, the chips are the old three and the document says "not measured yet".

```bash
node --env-file=.env.local tools/check_demo_questions.mjs
```

When running `npm test` in a shell that exported `.env.local`, the tests clear these switches themselves; if you see a failure in `tests/node/server.test.mjs`, run `env -u AYURPARAM_MODEL_WRITES_ANSWER -u AYURPARAM_CLASSICAL_SECOND_PASS -u AYURPARAM_GROUNDED_ANSWER npm test`.

### 10.11 Reranker and BGE-M3 (hybrid RAG)

Search was already hybrid: SQLite FTS5 words, character n-grams and dense vectors, fused by RRF. Two additions (D-105):

- **Reranker (on in `rag/index_config.json`):** `BAAI/bge-reranker-v2-m3` re-scores the top 20 RRF candidates of each collection. No index rebuild. It downloads on first start (about 2.3 GB, in the Hugging Face cache) and needs about 2.5 GB of free RAM; that and its speed on the EC2 machine are **not measured yet**. A search that takes longer than `budget_ms` (4000), or any reranker error, keeps the RRF order. `/health` shows `reranker`. To switch it off: `"provider": "none"`, restart. Try it locally: `python rag/unified_index.py search --index-dir <index> "ashwagandha sleep"` (add `--no-rerank` to compare).
- **BGE-M3 dense vectors (profile, not the default):** `rag/index_config.bge-m3.json` (`BAAI/bge-m3`, 1024-d, no prefixes). Build a new index with `python rag/unified_index.py --config rag/index_config.bge-m3.json build …` (a GPU is much faster; Kaggle works), upload it as a new revision, then on the RAG host set `ANVESHA_INDEX_CONFIG=index_config.bge-m3.json` and `ANVESHA_INDEX_REVISION`, and restart. The start-up check refuses an e5 index under the BGE-M3 profile and the other way round.

## 11. Infrastructure limits

**ZeroGPU and `data: null`.** ZeroGPU gives each signed-in account — or, for anonymous calls, each IP address — a small daily GPU quota. With a token in the proxy every request spends that account's quota; without one, every visitor arrives from Vercel's IP and shares one anonymous quota. Gradio hides the real error on its API, so only `data: null` is visible (the Space launches with `show_error=True`; each call reserves 30 s of GPU, `@spaces.GPU(duration=30)`).

**Why not Render or Streamlit Cloud for the model.** The model needs about 10 GB of memory and a GPU; their free tiers offer about 1 GB of RAM and no GPU. The retrieval-only RAG API needs no GPU, which is why it runs on a small CPU machine.

**Ways to make model chat reliable:** (1) call the Space directly from the browser so each visitor uses their own quota; (2) Hugging Face PRO for a larger ZeroGPU allowance (best for a demo day); (3) Colab + Cloudflare tunnel, free but only while the session lives; (4) a paid GPU Space. Research mode does not use the GPU Space.

## 12. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `hf download` shows **401 / Repository Not Found** yet ends with "✓ Downloaded" | No token, or it cannot read that repo; the last line only means the local folder exists | Set a read token (Section 9) and check the files with `ls` / `grep` |
| `bash: hf_…: command not found` | A token was typed as a command | Revoke it, make a new one, use the `set +o history` method |
| `syntax error near unexpected token 'newline'` | A `<placeholder>` was pasted literally | Replace the whole `<…>` with the real value |
| `No such file … /home/ubuntu`, `Permission denied` | EC2 command run on the wrong machine (for example a Codespace) | Check the prompt shows the EC2 host |
| `/search` returns 503 `index_not_ready` | Still starting (15–70 s) or the index failed to load | Wait; read `/health` → `error` and `journalctl -u anvesha` |
| Site shows `data: null` | ZeroGPU quota used up (Section 11) | Wait, use research mode, or another option |
| Vercel rejects the RAG URL | It is `http://` or invalid | Use an `https://` URL (10.5 step 7) |
| Coverage card says "Limited: needs expansion" for long | Europe PMC or Crossref is slow or rate-limited | Wait for the refresh; the databases table names the failing one. Gaps stay withheld until coverage is adequate |
| `faiss.swigfaiss_avx2` in logs | faiss tries a CPU-specific module first | Harmless if `Successfully loaded faiss` follows |

## 13. Local development and tests

```bash
npm run dev                                   # http://localhost:5173 (set PORT to change)
npm test                                      # Node tests
python -m pytest rag/tests training/tests anvesha_modules
npm run lint:py                               # ruff
```

To run the RAG API locally: install `rag_space/requirements.txt`, set `ANVESHA_RAG_DIR` to `rag/` and `ANVESHA_INDEX_DIR` to your index folder, run `uvicorn app:app --app-dir rag_space --host 127.0.0.1 --port 7860` (loading takes about 45–70 s), and start the site with `AYURPARAM_RAG_API_URL=http://127.0.0.1:7860 npm run dev`.


## 14. Running the retrieval backend on EC2

The research API runs on an AWS EC2 instance in `ap-south-1`, not on Hugging Face
Spaces (new Docker Spaces there need a paid plan). Caddy terminates HTTPS and
proxies to the app on port 7860.

| Thing | Where |
|---|---|
| Public URL | `https://52-66-74-158.sslip.io` |
| systemd service | `anvesha` |
| Python environment | `/opt/anvesha/venv` |
| Application code | `/opt/anvesha/app/rag` |
| Index | `/opt/anvesha/index` |
| Hugging Face cache | `/opt/anvesha/hf` |
| Caddy site file | `/etc/caddy/Caddyfile` |

Connect through the AWS console: EC2 → Instances → `anvesha-rag` → Connect →
EC2 Instance Connect. The prompt starts with `ubuntu@ip-…`.

Check what is running:

```bash
systemctl is-active anvesha
curl -s localhost:7860/health
```

### Swapping in a new index

The index lives in a private dataset, so a Hugging Face **read** token is needed.
Put it on the box without it appearing on screen, then download into a new folder
so the running site is not disturbed:

```bash
stty -echo; cat > /tmp/hft; stty echo          # paste the token, Enter, then Ctrl+D
V=/opt/anvesha/venv/bin/python
sudo rm -rf /opt/anvesha/index.new && sudo mkdir -p /opt/anvesha/index.new
sudo HF_HOME=/opt/anvesha/hf $V - <<'PY'
import re
from huggingface_hub import snapshot_download
tok = re.search(r"hf_[A-Za-z0-9]+", open("/tmp/hft").read()).group(0)
snapshot_download("ashutoshshrimishra/ayurparam-rag-index", repo_type="dataset",
                  local_dir="/opt/anvesha/index.new", token=tok)
PY
```

Swap it in once `manifest.json` is present, keeping the old one to fall back to:

```bash
sudo systemctl stop anvesha
sudo rm -rf /opt/anvesha/index.old
sudo mv /opt/anvesha/index /opt/anvesha/index.old
sudo mv /opt/anvesha/index.new /opt/anvesha/index
sudo systemctl start anvesha && sleep 90
curl -s localhost:7860/health
```

To go back: stop the service, remove `/opt/anvesha/index`, move `index.old` back,
start the service. Delete `/tmp/hft` when finished.

Use the venv's Python for anything on that box. The system Python does not have
`huggingface_hub` or the application's other dependencies.

## 15. Reading Sanskrit out of a PDF

Three tools in `tools/` turn a PDF into text and mark the words a human should
check. They run offline on CPU: no API key, no quota, and the file never leaves
the machine.

```bash
sudo apt-get install -y tesseract-ocr poppler-utils
mkdir -p ~/tessdata
curl -sL -o ~/tessdata/Devanagari.traineddata \
  https://github.com/tesseract-ocr/tessdata_best/raw/main/script/Devanagari.traineddata
curl -sL -o ~/tessdata/san.traineddata \
  https://github.com/tesseract-ocr/tessdata_best/raw/main/san.traineddata
pip install vidyut
python3 -c "import vidyut; vidyut.download_data('$HOME/vidyut-data')"
```

Then:

```bash
python3 tools/ocr_pdf.py book.pdf -o book.txt --two-pass --tessdata ~/tessdata
python3 tools/sanskrit_vidyut.py book.txt --second book.second.txt
```

`ocr_pdf.py` uses the PDF's own text layer when it has one. Otherwise it renders
the pages at 400 dpi and reads them with Tesseract's `Devanagari` model, then a
second time with `san`. `sanskrit_vidyut.py` splits sandhi with Vidyut (MIT),
looks each word up, and compares the two readings. It handles Devanagari and
IAST, and leaves plain English alone.

Marks in its output:

- `[!]` worth checking: the two readings differ, or a confusion pair from
  `tools/cpair_devanagari.tsv` gives a reading the lexicon accepts.
- `[?]` not in the lexicon. Long Sanskrit compounds often are not, so this is
  not by itself an error.

Nothing is ever corrected automatically.

Measured on printed verse rendered here, not on real scans: the `Devanagari`
model at 400 dpi read 92.7% of words correctly against 78.0% for `san` at
300 dpi. On that page the two readings differed at nine words, and all nine were
genuine errors. On correct Sanskrit no word was marked `[!]`.


## 16. Team

**Kayakalp** — Ashutosh Shri Mishra (Leader), Shravani Gawade

## 17. Disclaimer

AyurParam is an educational/research prototype for learning Ayurveda terminology and basic concepts. It is **not** a certified medical device or clinical decision-support tool, has **no** explicit safety mechanisms against harmful medical advice, and must **not** be used for diagnosis, treatment, remedy, or medication guidance. For any real health concern, consult a qualified, registered Ayurveda practitioner or doctor.
Updated for ForgeHacks 2026.
