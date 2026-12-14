# Query pipeline and agents (M4)

Code: `rag/query_rules.py` (rule engine), `rag/agents.py` (agents + arbiter). Config: `rag/query_config.json`. No LLM is used for any decision. The optional summary generator (M5) is off by default (`rag/generator_config.json` `enabled: false`); every response then carries `summary: {enabled: false, mode: "source_cards_only"}`.

## Summary generator (M5, optional)

`run_pipeline(..., generator=None, generator_config=None)`. A generator comes from `generator.safe_make_generator(config)`, which never raises: it returns `(generator, None)` or `(None, reason)`, for example when the generator is disabled or the system prompt file is missing. The model itself loads lazily on the first call; a load error there becomes `source_cards_only` with a reason. Either way the site stays retrieval-only.

- **Input:** only cards that passed the arbiter for this audience, at most `max_sources` (3), each cut to `max_source_chars`. The prompt is built by `rag/research_prompt.py`, the same format used in v3 training. Prompt plus answer stay within `context_limit_tokens` (2048); source text is trimmed, the question never is.
- **Adapter:** private HF repo `hf_repo_id` + `subfolder`. The token comes only from the env var named in `token_env` (`HF_TOKEN`). `base_config_patch` loads AyurParam as `LlamaForCausalLM`. `ANVESHA_SYSTEM_PROMPT_FILE` points at `build_info.json`.
- **Labels from metadata:** study type, caution, PMID/DOI come from the card's metadata (`rag/evidence.py`, `rag/evidence_config.json`), never from the model. Sentences in which the model writes these labels are dropped.
- **Claim check:** `claim_check.verify_claims` runs on every output. A sentence is dropped if it has no [n], cites an unknown source, names an ID or number not in the cited source, states a design the metadata does not have, or has under 0.6 content-word support. Hindi/Hinglish claims against English sources use e5 similarity (`semantic_min_support`, not calibrated yet; see `docs/TRAINING_V3.md`). If no claim survives, `summary.mode` is `source_cards_only` and only the cards are shown.
- **Prompt layout:** `generation.prompt_layout` = `v2_single_user` for research_lora_v2_full (system prompt + `Sources:` + `Question:` in one user message, as in the working research Space); `fenced` for a v3 adapter. Generation stops at the eos token.
- **Language-agnostic checks** (Hindi/Hinglish too, no translation): numbers in a claim (Devanagari digits included) must occur in the cited source (number words such as "Twenty-eight" count); "X not stated" sentences are checked against the source text (sample size, control group) or the metadata (study type) and dropped as `absence_contradicted_by_source` when the source does state it. The wording of other Hindi claims still needs the semantic check or is dropped as unverifiable.
- **Failures:** timeout, load error or empty fit → `source_cards_only` with a `reason`. Retrieval results are never blocked.
- **Eval numbers** live only in `rag/model_eval.json` (owner-reported, not reproduced).

## Rule engine (pure functions)

`analyse_query()` runs these steps in order:

1. validate size and characters;
2. NFC;
3. detect language: `en`, `hi`, `sa-Deva`, `sa-IAST`, `hinglish` or `mixed`; `ambiguous: true` when Devanagari has neither Hindi function words nor Sanskrit signs, e.g. "वात दोष";
4. emergency-phrase check;
5. normalised forms;
6. lexicon lookup on word n-grams, longest first;
7. expansions with source and status, plus an automatic Devanagari → IAST transliteration;
8. intent route: `self_reference`, `comparative`, `classical` or `modern`;
9. retrieval plan with collections, quotas, original and expanded queries, and the licence filter.

Invalid input raises `QueryRejected(code, message)`; the API returns `{error, message}` with no stack trace. `explain` carries the language signals, normalised forms, the intent with its reasons, every expansion (`query.expanded` text key with source, status, relation, match type and score) and `sources_differ`.

**Emergency:** phrases come from config, seeded only with the MASTER_PLAN §8 examples (English). A match routes to `emergency` and returns no research results. The user-facing message is **not** written yet (`message_approved: false`); it needs owner-approved wording.

## Agents

All agents are read-only. They write no files and change no lexicon or index; tests check this.

| Agent | Input | Output | Timeout (config) |
|---|---|---|---|
| A. Lexicon | rule-engine matches | best-match suggestions per term with provenance, `display` and a `sources_differ` flag; cannot approve | 300 ms |
| B. Retrieval | retrieval plan | evidence cards per collection, separately for the original and the expanded query (searches run concurrently in threads) | 2,500 ms |
| C. Critic | retrieval + lexicon output | per-card pass/fail with reason and flags; flags for bridges that are not approved, or are approximate | 300 ms |

Lexicon and retrieval run concurrently; the critic runs after retrieval. One overall deadline (3,000 ms) bounds the whole pipeline.

**Critic checks:**
- **Fail** if the card does not trace to a retrieved chunk ID.
- **Fail** if the audience is `public` and the licence lane is not `cleared` + `redistribution_allowed`.
- **Flag:** `verification_status:unverified` unless `expert_verified`; `retraction:not_checked` (no retraction data yet, M7); `reports_null_or_adverse_findings` (marker list from config); `reference:<kind>_not_a_verse_number` for classical unnumbered or uncertain passages.

## Arbiter rules (deterministic)

1. A card is shown only if its chunk ID is among the retrieved chunks and it passes the critic. The critic cannot pass a card it was not shown.
2. If the critic times out or fails, the arbiter applies the same deterministic trace and licence checks itself and adds `critic_unavailable` to each card. The response is never blocked.
3. Original and expanded results stay in separate labelled groups. `agreement.overlap` is the share of record IDs in common. Below `agreement_min_overlap` (0.5) the display is "show both groups, labelled"; otherwise "single list". Nothing is silently dropped or merged.
4. Dropped cards are listed in `dropped` with a reason. Modern cards dropped for licence reasons are also kept, whole, in `licence_withheld`, outside `results`. The generator never reads that list. The research API uses it for gap checks and for the metadata-only list (see `docs/RESEARCH_API.md`).
5. A timed-out or failed agent sets `partial: true`; `partial_reasons` and `agents` (state and ms) say which. A failed retrieval still returns the expansions.
6. Scores keep their `score_scope` (`classical-rrf` / `modern-rrf`) and are never compared across collections.
7. Retrieved and lexicon text is treated as data only. Nothing in it can change a status, route or verdict (tested with injected "ignore previous instructions" text).

## Logging

One structured JSON line per request (`event: pipeline_request`): request ID, outcome, route, language, counts, agent states and timings. Query text is logged only if `logging.log_query_text` is true (default false). Strings that look like tokens (`hf_…`, `sk-…`, `Bearer …`) are redacted.

## Measured latency (12 Dec 2026)

500-paper pilot index (`rag/unified_index.py`, e5-small dense on CPU), real lexicon (2,004 proposed entries), audience `public`, 30 queries × 2 rounds after 3 warm-up runs:

| Metric | Value |
|---|---|
| Lexicon load | 38.4 ms |
| Index + embedding model load | 6,850 ms (one-time, at startup) |
| End-to-end pipeline p50 | 69.5 ms |
| End-to-end pipeline p95 | 81.7 ms |
| Max | 109.3 ms |
| Partial responses | 0 of 60 |

Measured in this sandbox only (CPU, single process). Not a production benchmark.
