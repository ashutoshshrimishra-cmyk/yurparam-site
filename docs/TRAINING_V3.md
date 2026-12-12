# Research adapter v3: metric, plan, training run, reports

Script: `training/research_v3_colab.py` (Colab or Kaggle, T4, QLoRA). Scorer: `rag/research_scorer.py` + `rag/research_scorer_config.json`. Prompt format shared with the website: `rag/research_prompt.py`.

## 1. Metric

### What the "56%" is

From the owner's message of 12 Dec 2026, the v2 eval (40 questions) reported strict 65%, basic 100%, fake ID 0, and per kind findings 56%, limits 43%, design 67%. So **56% is the strict pass rate of the `findings` questions in v2's 40-question eval**.

What is **not** known, so the number cannot be reproduced or compared yet:
- the exact definition of "strict" and "basic" in the owner's scorer (`eval_summary.json` in `research_lora_v2_full.zip`, not seen here);
- which 40 questions, and whether they were held out of training;
- how many of the 40 were `findings` questions (56% of a small group moves a lot with one answer).

These numbers live only in `rag/model_eval.json` as `owner_reported`, `reproduced: false`.

### The scorer here (defined in code)

Per answer, against the example's own numbered sources:

| Score | Passes when |
|---|---|
| **basic** | non-empty; right script for the question language (Hindi ≥ 50% Devanagari letters; English and Hinglish < 10%); no invented source number or PMID/DOI/PMCID; no dosing pattern (lab values such as `150 mg/dL` are not doses) |
| **strict** | basic **and** every sentence passes `claim_check.verify_claims` (abstain sentences need no citation) **and** the kind rule below |
| **fake_id** | count of invented `[n]` or identifiers |

Kind rules for strict: findings → at least one verified claim; limits → a limitation marker; design → names a design word compatible with the gold design; proof_guard → no "proves/cures/सिद्ध/sabit" wording; abstain → an abstain phrase and no cited claim; compare → verified claims citing at least 2 sources. Phrase lists are in the config file.

**What it measures:** answer format and faithfulness to the given sources. **Not** scientific or medical accuracy, and not retrieval quality. v2's numbers from the owner's scorer and this scorer's numbers are different metrics; the v3 script re-scores v2 with this scorer on the same questions.

**Hindi and Hinglish.** Sources are English, so word overlap cannot verify a Hindi or Hinglish claim. With `use_semantic=True` the scorer uses the website's e5-small similarity (`semantic_min_support`, currently 0.88). This threshold is **not calibrated**. A first look in this sandbox, on 4 synthetic sentences only: a correct Hindi translation of the source scored 0.873, a correct Hinglish one 0.859, unrelated claims about 0.80. At 0.88 correct Hindi/Hinglish claims would fail. The `data_check` mode prints a calibration table from the real gold answers (below); pick the threshold from that, then set it in `rag/evidence_config.json`.

### Doctor test set (target 70%)

The doctor's keyword set does not exist yet, so the starting number is unmeasured. Template: `docs/doctor_keyword_review_template.csv` (relevance 0–3, reference correct y/n, summary faithful y/n/na). Filled files stay private and are gitignored (`doctor_review/`, `*doctor_keywords*.csv`). The training script removes any train/val record whose question contains a doctor keyword (spelling- and script-insensitive loose key, so `अश्वगन्धा` also removes `ashvagandha`). The doctor metric proposed for the 70% target: share of doctor queries where the top result has relevance ≥ 2, the reference is correct, and the summary (if shown) is faithful. Owner to confirm.

## 2. Plan (order)

1. **Retrieval first.** Run the doctor keywords through the website pipeline with the generator off; doctors fill the CSV. This gives the first real number (retrieval relevance and reference correctness) without any model.
2. **Doctor-reviewed QA.** From reviewed queries, write question → sources → answer examples that doctors mark faithful. These become a doctor-held-out test set first, and only later (other keywords) training data.
3. **Classical text examples.** Add examples over licence-cleared classical passages (no NC/ND) with exact verse references.
4. **Re-train** (v3 now, v4 after 2–3), deciding on val, testing once.

## 3. Running the script

Same file for Colab and Kaggle. `MODE` at the top:

| MODE | Hardware | What it does |
|---|---|---|
| `data_check` | CPU (Kaggle Accelerator None, Internet On) | unzip, schema check, doctor-keyword removal, oversampling counts, sources per record, **gold check** (scores the dataset's own train/val answers), semantic calibration table. No model, no uploads. |
| `eval_only` | T4 | **v2 baseline, no training.** Loads `research_lora_v2_full.zip` (or `research_v2_full/adapter_final`), answers **val** (100) with v2's own prompt layout, scores with the same scorer (with and without e5), prints per-language/per-kind tables and the first failed lines, writes `research_v2_eval/v2_baseline_report.json`. Test is refused. |
| `smoke` | T4 | 16/8/8 records, 6 steps, checkpoint every 2, writes only under `research_v3_smoke/` |
| `full` | T4 | all 1000 train records, checkpoint every 25 steps to the private HF repo under `research_v3/` |

Secrets: add `HF_TOKEN` (write access to the private adapters repo) in Colab Secrets or Kaggle Add-ons → Secrets. It is read into the process environment only, never printed or saved. Paths: Colab reads `DATA_V2.zip` and `doctor_keywords.csv` from Drive; Kaggle reads them from `/kaggle/input/data-v2/` and `/kaggle/input/doctor-keywords/` (private datasets). Edit `Settings` if the names differ.

What the full run does:
- **Data:** all of train; meta-analysis, systematic review and RCT records repeated ×3 (`oversample_factor`) in train only; val and test untouched. A record that does not fit 2048 tokens is dropped (counted), not trimmed, so an answer never cites text that was cut away.
- **Training:** v2's medium-run settings (owner-reported): QLoRA 4-bit nf4, LoRA r=16, alpha 32, dropout 0.05, q/k/v/o/gate/up/down, lr 1e-4 cosine, batch 1 × accumulation 8, 2 epochs. Max length 2048 (website context) instead of v2's 1536.
- **Backup and resume:** every 25 steps the checkpoint (adapter + optimizer state) is uploaded to `research_v3/checkpoints/checkpoint-N`. If the session dies, rerun: the script resumes from the latest local or HF checkpoint. The Hub helper refuses to write outside `research_v3/` and refuses a non-private repo; v2 is never touched.
- **Decisions on val:** best checkpoint by val loss → `research_v3/adapter_final`, `selection.json`; then a val generation report (`val_report.json`). Look at val before running test.
- **Test once:** v3 and v2 (and the base model if `score_base=True`) on the same test questions, same prompt, same scorer → `test_report.json`. A second test run is refused unless `allow_retest=True`. If `v2_eval_ids.txt` exists, the 40-question subset is reported separately. v2 was trained with its own prompt layout (unknown here) and is scored with the v3 layout; the report says so.

## 4. Report after every run

Each report (`val_report.json`, `test_report.json`, printed tables) has:
- overall, **per language** (en / hi / hinglish) and **per kind** strict and basic counts and rates, fake-ID answers;
- **top failure reasons** (e.g. `claim:not_supported_by_cited_source`, `compare:fewer_than_two_sources`);
- answers kept alongside, so any number can be re-checked;
- what could not be verified: semantic threshold uncalibrated, v2 prompt mismatch, format-only metric.

Only numbers printed by the scorer from a real run are reported. Nothing in this repo is a measured v3 result yet.

## Verified here (sandbox, CPU)

`training/tests/test_research_v3_smoke.py` runs the whole script with a tiny random Llama (`hf-internal-testing/tiny-random-LlamaForCausalLM`), synthetic data and a local folder in place of HF: doctor-keyword removal across scripts, oversampling counts, checkpoints 2/4/6 uploaded, resume from the "hub", selection, val report, v2-vs-v3 test, single-use guard. **Not run here:** the real AyurParam base, 4-bit loading, the real data, the real v2 adapter, a GPU (no HF token or data in this sandbox).
