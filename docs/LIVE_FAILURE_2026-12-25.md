# Why the live site shows no AyurParam answer (checked 2026-12-25)

Read-only diagnosis of the deployed site. **No code was changed, nothing was deployed, the Space and EC2 were not touched.** Every line below is from a request I made or a file I read; where I could not test something, it says so.

## Short answer

The site is **not** dead: retrieval works and returns studies and verses. What is missing is the AyurParam summary, and the cause is a plain contract mismatch:

> `api/chat.mjs` asks the model Space for an endpoint named **`/research`**. The deployed Space has only **`/chat`**. The call therefore fails every time, and the page falls back to "AyurParam model did not respond; showing retrieved evidence only."

This is one line of code against one Space app. It is not a model quality problem and not an outage.

## What I measured

| Request | Result |
|---|---|
| `POST /api/chat` on the live site | **HTTP 200 in 4.0 s** — 2 modern studies, 6 classical passages, 1 finding sentence, gap line present |
| the same response's `model_status` | **`not_working`** |
| its `answer` | starts with the fixed line "AyurParam model did not respond; showing retrieved evidence only." |
| `POST /api/literature` on the live site | **HTTP 502** — "The literature service is unavailable right now." |
| Model Space `25f3001314/ayurparam-api` via the Hugging Face API | **RUNNING**, hardware `zero-a10g`, SDK gradio, public, 1 replica, domain READY |
| `GET /gradio_api/info` on that Space | **one named endpoint: `/chat`**, parameter `message` (string) |
| `POST /gradio_api/call/chat` anonymously, one question | event stream returned **`event: error`, `data: null`** |
| live `classical_refs[].url` | present as a field but **`null`** for all 6 |

## Fault 1 — the summary path calls an endpoint that does not exist

`api/chat.mjs` has two Gradio call sites, and they disagree:

- Line 639, the plain chat path, is **correct**: it calls `/chat` with `{ message }` and only falls back to `/research` if Gradio replies "No endpoint matching".
- Line 396, `callResearchModel` — the one that writes the summary and proposes lane search terms — calls **only** `client.predict("/research", { question, sources })`. **There is no fallback.**

The deployed Space (`app.py`, 118 lines, read from the public repo) builds `gr.ChatInterface(chat, title="AyurParam")`, which exposes exactly one endpoint, `/chat`. So every `callResearchModel` call fails, which is why the summary never appears and why the two-lane second search never gets model-proposed keywords.

The Space was clearly built for this integration: its `app.py` carries `BRAIN_PREFIX = "तुम आचार्य हो"` with the comment *"The Aacharya brain sends its own full prompt (system words + sources + question). It starts with this"*, and a greedy, no-repetition-penalty branch for exactly that case. `rag/prompting.py:126` in this repository builds that very prompt. So the intended design is **one complete prompt sent as `message` to `/chat`** — and the website's summary path is the part that was never brought in line with it. Even the configured default URL says so: `DEFAULT_CHAT_API_URL` ends in `/gradio_api/call/chat`.

Two ways to fix it, and they are mutually exclusive:

- **(A) Change the website.** Make `callResearchModel` build the brain prompt (question + numbered passages, starting with the prefix) and send it as `message` to `/chat`, with the same fallback the plain path already has. Nothing on the Space changes, so no GPU redeploy. **This edits `api/chat.mjs`, which another session owns — I have not touched it and will not without your word.**
- **(B) Change the Space.** Add a `/research` endpoint taking `question` and `sources`, which prefixes the brain prompt and calls the same generate path. The website stays as it is. This is a Space redeploy, which you told me not to do.

I recommend (A): the Space already has the branch for it, option B adds a second public endpoint to maintain, and (A) needs no GPU restart. But (A) touches a file another session owns, so it needs your decision first.

## Fault 2 — the Space's own `/chat` errored on my anonymous call

One anonymous call to `/chat` returned `event: error`. I cannot tell from outside which of these it is, and I will not guess:

- **ZeroGPU quota.** The Space runs on `zero-a10g`; anonymous calls to ZeroGPU Spaces are commonly refused. The website sends `HF_TOKEN` for `*.hf.space`, so a tokened call may well succeed where mine failed.
- **A runtime error inside `chat()`.** The app catches exceptions, prints the traceback to the Space's **Logs** tab and raises `gr.Error("Model error. Please try again.")` — which is what an `event: error` looks like from outside.

**The Space's Logs tab answers this in one look, and only you can open it.** Please check it: if the log shows a traceback at the time of a call, fault 2 is real and separate from fault 1; if there is nothing, my anonymous call was simply refused quota and fault 1 is the whole story. Fixing fault 1 without knowing this would be guessing.

## Fault 3 — `/api/literature` returns 502

The literature search is a separate endpoint on the RAG API (`POST /literature`, added 2026-12-15 in `f8f83e0`), proxied by `api/literature.mjs`. The live proxy returns 502, which it does when the upstream call fails. I cannot reach the RAG API host from this container, so I cannot tell whether the deployed build lacks the route or the route is erroring. **What to check on the deployed RAG API:** does `GET /health` answer, and does `POST /literature` answer at all? That one answer splits "old build, needs the update you already have in this branch" from "deployed but failing".

## Fault 4 — classical edition links are null

Every classical reference carries `url: null`. The field exists, so the deployed RAG API does include the D-99 feature. The link is built from each chunk's `source_id` (`rag/research_api.py:396`), and the registry does contain `sarit_carakasamhita`. The deployed index was built **2026-12-14** (from the live `search_log`), before that feature landed on 2026-12-16. So the most likely cause is that the **index predates the change and its chunks carry no `source_id`** — a rebuild, not a code fix. Worth confirming against the index manifest before anyone rebuilds, because a rebuild is expensive.

## Order I would fix these in

1. **Open the Space's Logs tab** and tell me what it says (fault 2). Everything else about the model depends on it.
2. **Fix fault 1** — one of the two options above, your choice, and option A needs the other session to stand aside.
3. **Check the deployed RAG API's `/health` and `/literature`** (fault 3). If it is an old build, the update is already sitting in this branch.
4. **Index rebuild** for fault 4, last: it is the most expensive and the least visible.

## About "99% accuracy"

I will not put a 99% figure on this, and I would not believe one offered to me. Here is the honest position.

Two of the four faults above are configuration mismatches: once they are fixed, the site will answer rather than fall back, and that will feel like an enormous improvement. That part is achievable and I can see the path to it.

But "accuracy" for this product is the claim checker's job, and today **every** accuracy figure in this repository comes from 42 sentences written and labelled by an AI agent. Measured against those labels the best setting gets 25 of 29 and 13 of 13 — and one of its mistakes is a confident false pass on a Hindi sentence about cortisol that the passage never mentions. That is the opposite of 99%: it is a result on a sample too small to carry a percentage at all.

Your own rule in this repository is "no accuracy claims without measurement". Writing 99% anywhere in the product would break it, and it would be the one kind of error that matters most here — telling a reader that an unchecked medical sentence has been checked. What I can do instead, in order: fix the faults so the model answers; get the labels reviewed by people (`docs/VERIFY_HUMAN_REVIEW.md`); collect real AyurParam summaries once the model path works; grow the labelled set well past 42; and then report whatever the measurement says, as "n of N", good or bad. If that number ever reaches 99 of 100 on a properly reviewed set, it will mean something. Asserted now, it would mean nothing.
