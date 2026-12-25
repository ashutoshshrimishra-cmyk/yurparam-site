# Performance test plan: NLI `replace` and `and` on the real Space hardware

Written 2026-12-25 by an AI agent. **This is a plan. No test in it has been run, nothing was deployed, and `claim_check.nli_mode` is still `off`.** Run it only after the label review in `docs/VERIFY_HUMAN_REVIEW.md`, because a mode that fails the review is not worth benchmarking.

## Why the numbers I already have do not answer the question

Everything measured so far ran in a cloud container with **2 CPU threads** and the fp32 ONNX model: about 100 ms for one claim against a one-sentence passage, about 1.3 s when the passage needs two windows, 2 GB peak memory in the test process. The RAG API Space has different CPU, different memory and a cold start. The website also gives the whole sentence check **8 s** (`VERIFY_TIMEOUT_MS` in `api/chat.mjs`), inside a 55 s request budget (D-101), and the check runs **once per answer, over every sentence** — not once per sentence. So the question the Space test has to answer is:

> For a realistic summary (4-6 sentences) against realistic passages (2-6 modern abstracts' worth of retrieved sentences plus classical verses), does `/verify` finish inside 8 s on the Space, every time, including the first call after a restart?

## What to measure

| # | Question | Pass condition |
|---|---|---|
| 1 | Container build still works with `onnxruntime` added | The Space reaches RUNNING; `/health` returns `nli: on (<mode>, …)` |
| 2 | Start-up cost of downloading and opening the model | Time from container start to `/health` ready, against the same number with `nli_mode: off`. Record both; no fixed limit, but a large jump matters because the Space sleeps and restarts. |
| 3 | Resident memory after load | Space does not restart with an out-of-memory error under load in test 6 |
| 4 | Latency per request, `replace` | p50 and p95 of `/verify` wall time, by sentence count (1, 3, 6) and passage size (small, medium, large). p95 under 8 s. |
| 5 | Latency per request, `and` | Same. `and` calls the model only for sentences that already passed word overlap, so it should be cheaper on a bad summary and the same on a good one — confirm that, do not assume it. |
| 6 | Behaviour at the limit | With a deliberately oversized payload, `/verify` must return `nli_not_run` rows and **not** 500, not hang, and not leave the Space wedged. |
| 7 | Fail-closed path | With the model deliberately absent, `/health` says `unavailable: …` and `/verify` drops every sentence as `nli_not_run`. |
| 8 | Accuracy is unchanged by the hardware | The 42 rows give the same decisions on the Space as locally (same model, same revision, so any difference is a bug). |
| 9 | End-to-end effect on the website | With the real `/api/chat` path, how often the summary is dropped for `nli_not_run` rather than shown. This is the number that decides whether the mode is usable. |

## How to run it, without touching production

1. **Separate Space.** Duplicate the RAG API Space as a private test copy (same hardware tier as production, or the test tells you nothing). Point it at the same index dataset, read-only. Do not change the production Space until the plan is finished and the owner has decided.
2. **Three configurations**, one Space restart each: `nli_mode: off` (baseline), `replace`, `and`. Record `/health` for each.
3. **Payloads.** Build them from real retrieval, not invented text: run `/search` for 10 of the live questions (the six from `docs/LIVE_CHECK_2026-12-16.md` plus four Sanskrit-heavy ones), and keep the numbered passages exactly as `api/lanes.mjs` builds them. For each question make three answers: 1 sentence, 3 sentences, 6 sentences. Those 30 payloads are the test set for timing — they say nothing about accuracy.
4. **Timing.** 5 warm runs after 3 discarded warm-ups, sequentially, one request at a time. Record wall time from the client **and** the Space's own log lines (they already carry one line per sentence). Also one **cold** run per configuration: restart the Space, then send the first request. Report the cold number separately; it is the one that will hurt.
5. **Concurrency.** Two requests at once, then four. The Space is single-process; `onnxruntime` with `threads: 2` on a small CPU will queue. Report p95 per level and whether anything timed out. If two concurrent requests already breach 8 s, the mode is not usable on that hardware whatever the accuracy.
6. **Memory.** Record resident memory before load, after load and after the concurrency step.
7. **Fail-closed test.** Set `claim_check.nli.revision` to a revision that does not exist, restart, confirm `/health` reports `unavailable: …` and that `/verify` returns `nli_not_run` for every sentence with HTTP 200.
8. **Accuracy check on the Space.** POST all 42 rows to the test Space's `/verify` and compare each decision with the local run. Any difference is a bug to find, not a result to report.

## What to write down

One table per configuration: cold latency, p50/p95 at each size, p95 at each concurrency level, memory, start-up time, and the count of `nli_not_run` rows. Then the three numbers that decide it: **p95 at the realistic size, the cold-start latency, and how often the summary would be dropped** (test 9).

## Decision rules, fixed now so the result cannot be argued with afterwards

- p95 over 8 s at the realistic size → the mode does not ship on that hardware. Options then: the quantised ONNX file (339 MB, **not yet tried and it can change the decisions, so it would need the 42 rows re-run**), fewer windows, a bigger Space, or only checking sentences that word overlap already doubts (that is `and`).
- Cold-start latency over 8 s → the first question after a sleep loses its summary every time. Either keep the Space warm or do not ship the mode.
- Any 500, hang or Space restart in tests 6 or 7 → fix before anything else.
- Decisions differ between Space and container → stop; the deployment is not reproducible.
- Test 9 shows summaries dropped much more often than today → say so plainly. A checker that is right more often but silent more often may still be the right trade, but that is the owner's call, not a technical one.

## What this plan does not cover

Accuracy on **real** AyurParam summaries. Every accuracy figure in this repository comes from 42 agent-written sentences. Real summaries cannot be collected while the model path is broken — see `docs/LIVE_FAILURE_2026-12-25.md`. Fixing that comes before both this plan and any switch.
