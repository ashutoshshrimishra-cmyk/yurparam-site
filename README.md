# ANVESHA

A research explorer and chatbot that puts classical Ayurveda texts and modern research side by side, built on the AyurParam language model.
Live demo for ForgeHacks
Ayurveda content reviewed by Dr. Apurva Gupta (PhD, ITRA Jamnagar, Gujarat).

> This is an educational research prototype. It is not a medical tool and must not be used for diagnosis, treatment or medication guidance.

## Contents

1. [Live links](#1-live-links)
2. [What it does](#2-what-it-does)
3. [Model and evidence](#3-model-and-evidence)
4. [How a question is answered](#4-how-a-question-is-answered)
5. [Repository map](#5-repository-map)
6. [Sources and licences](#6-sources-and-licences)
7. [Where everything runs](#7-where-everything-runs)
8. [Configuration](#8-configuration)
9. [Deploy](#9-deploy)
10. [Local development and tests](#10-local-development-and-tests)
11. [Known limits](#11-known-limits)
12. [Troubleshooting](#12-troubleshooting)
13. [Disclaimer](#13-disclaimer)

---

## 1. Live links

| What | Link |
|---|---|
| Website (research explorer at `/`, chatbot at `/chat`) | https://yurparam-site-liard.vercel.app |
| Base model | https://huggingface.co/bharatgenai/AyurParam |
| AyurParam paper | https://arxiv.org/abs/2511.02374 |

## 2. What it does

- **Two lanes for every question:** *Ayurveda Perspective* (verses from Carakasaṃhitā, Suśrutasaṃhitā and Aṣṭāṅgahṛdayasaṃhitā, with work and verse reference) and *Contemporary Research* (published studies with year and link).
- **A plain-language answer on top**, written by AyurParam only from the passages and studies that were found.
- **Research Gap & Future Directions:** two or three short lines on what the evidence does not yet cover.
- **English, Hindi and Hinglish questions:** common words (ghee, haldi, ashwagandha, agni, dinacharya, joint pain) are mapped to their Sanskrit terms (ghṛta, haridrā, aśvagandhā, agni, dinacaryā, sandhivāta) before searching.
- **Chat panel** with optional prakriti and age, so answers can be tailored.
- **"Not found."** when nothing relevant is found, instead of a guessed answer.

## 3. Model and evidence

- **Base model:** `bharatgenai/AyurParam`, 2.9B parameters, fine-tuned by the BharatGen team from Param-1-2.9B-Instruct on digitized classical texts and English and Hindi question–answer pairs.
- **Publisher's benchmark (BhashaBench-Ayur, 14,963 questions):** about 40 out of 100 answers correct overall, so about 60 out of 100 are wrong. English 41 out of 100, Hindi 38 out of 100.
- **Our own test:** 251 live questions; 101 answers were fine and 150 were off-topic, invented or self-contradicting.
- **Why ANVESHA exists:** because the model alone is unreliable, every answer here is grounded in retrieved passages and studies, and each statement links back to its source.

## 4. How a question is answered

```
Question
  ├─ term mapping (English / Hinglish → Sanskrit)
  ├─ classical search  → verses from the samhitas        ─┐
  ├─ literature search → studies (PubMed, Europe PMC, …)  ├─ topic check drops off-topic items
  └─ AyurParam writes a short answer from what was found ─┘
        └─ claim check keeps only sentences that match a shown source
```

- Search and the AyurParam answer run as two separate requests, so a slow model never stops the search results from showing.
- If AyurParam does not answer in time, the page shows the found sources and a one-line summary of what they are about.
- A second classical search runs when the first one returns nothing or returns verses that do not mention the question's terms.

## 5. Repository map

```
yurparam-site/
├── index.html          chatbot page (/chat)
├── explore.html        research explorer (/)
├── assets/             front-end scripts, styles and images
├── api/                Vercel serverless functions (chat, summary, literature, upload, sanskrit_check)
├── server.js           local static server for development
├── vercel.json         routes and builds
├── rag/                retrieval pipeline: indexing, search, term mapping, evidence rules, claim check
├── rag_space/          FastAPI app for the retrieval API
├── tools/              index build, upload and demo-question scripts
├── training/           research-adapter training and evaluation scripts
├── anvesha_modules/    review helpers
├── tests/node/         Node tests
└── docs/               specs, decisions and API reference
```

Generated data (indexes, corpora, vectors) is never committed.

## 6. Sources and licences

| What | Count |
|---|---|
| Classical texts | 13 sources, 25,434 passages (SARIT Caraka, SARIT Aṣṭāṅgahṛdaya, Suśruta Saktumiva 2) |
| Modern literature (demo index) | 676 papers |
| Live literature search | PubMed, Europe PMC, OpenAlex, Crossref |

- Classical texts are used under their CC BY-SA 3.0 licences; full credits are shown under "Credits" for each work.
- Full text is indexed only for open-access papers with a CC0, CC BY or CC BY-SA licence. Other papers are indexed as metadata only.

## 7. Where everything runs

```
Browser ── Vercel: explore.html, index.html, api/*.mjs
             ├─ retrieval API (FastAPI, CPU)  ─▶ search index
             └─ AyurParam (Hugging Face Space, ZeroGPU)
```

| Part | Runs on |
|---|---|
| Website and API functions | Vercel |
| Retrieval API | a small CPU server behind HTTPS |
| AyurParam model | Hugging Face Space (ZeroGPU) |
| Search index | private Hugging Face dataset |

## 8. Configuration

Set in Vercel → Settings → Environment Variables. Variables apply at deploy time, so redeploy after changing one.

| Variable | Purpose |
|---|---|
| `AYURPARAM_RAG_API_URL` | HTTPS URL of the retrieval API |
| `AYURPARAM_CHAT_API_URL` | AyurParam Space endpoint. A temporary notebook link (`https://….gradio.live`) also works: the proxy tries `/chat`, then `/research`, then `/predict` (question, sources). The link changes when the notebook restarts; then set it again and redeploy. |
| `HF_TOKEN` | read token for the AyurParam Space |
| `AYURPARAM_MODEL_WRITES_ANSWER` | `1` lets AyurParam write the answer |
| `AYURPARAM_TOPIC_CHECK` | on unless `0`; drops off-topic studies |
| `AYURPARAM_CLASSICAL_SECOND_PASS` | on unless `0`; second classical search |
| `AYURPARAM_MODEL_TIMEOUT_MS` | optional model timeout |

Never put a token in Git, a README, a screenshot or a command line.

## 9. Deploy

Website (Vercel):

```bash
npx vercel login
npx vercel link
npx vercel --prod --force
```

Pushing to `main` also deploys automatically through the Vercel GitHub integration.

Retrieval API: install `rag_space/requirements.txt`, point `ANVESHA_RAG_DIR` to `rag/` and `ANVESHA_INDEX_DIR` to the index folder, run `uvicorn app:app --app-dir rag_space --port 7860`, and put an HTTPS proxy in front of it.

## 10. Local development and tests

```bash
npm run dev            # http://localhost:5173
npm test               # Node tests
python -m pytest rag/tests training/tests anvesha_modules
```

## 11. Known limits

- AyurParam runs on a shared ZeroGPU quota, so it can stop answering when the daily quota is used up; the sources still show.
- The topic check and claim check use word-level rules with uncalibrated thresholds; they are not accuracy measures.
- Hindi answers are weaker than English, which is a property of the base model.
- The literature search depends on outside databases that can be slow or rate-limited.

## 12. Troubleshooting

| Symptom | Fix |
|---|---|
| Answer shows only sources, no AyurParam text | Model busy or quota used up; ask again later |
| Everything "Not found." | Check `AYURPARAM_RAG_API_URL` is set and the retrieval API `/health` is ready |
| Vercel rejects the API URL | Use an `https://` URL |

## 13. Disclaimer

ANVESHA is an educational and research prototype for learning Ayurveda concepts and terminology. It is not a certified medical device or clinical decision-support tool and must not be used for diagnosis, treatment, remedy or medication guidance. For any real health concern, consult a qualified, registered Ayurveda practitioner or doctor.
