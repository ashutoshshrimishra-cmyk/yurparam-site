# /verify claim checker: what was measured (2026-12-20)

Short version: the checker is still **lexical**, and the new switches (title-free basis, e5 backstop, e5 for Hindi at `/verify`) are all **off**. On the 29 hand-labelled pairs none of them was an improvement a person should switch on without looking at the labels first. What changed for real: `/verify` now says **why** each sentence was kept or dropped and with what number, and there is a runner and a test that pin today's behaviour.

A multilingual **NLI model** (does the passage entail the sentence?) did much better on the same pairs (25 of 29 against 19, and 13 of 13 against 9 on a second set), but it was only measured, not built in: see "NLI model" below.

## What was measured, and how far it can be trusted

- **Claim sentences are synthetic.** The deployed site had `model_status: not_working` (retrieval-only), so no real AyurParam summary could be collected. The 29 sentences were written by an AI agent as probes: paraphrases, shared words with an unsupported tail, wrong numbers, negations, Hindi, Sanskrit.
- **Passages are real** (single sentences from the live retrieval of 2026-12-16, with their PMIDs; one SARIT verse, CC-BY-SA-3.0). The publishers' licences for the quoted sentences were not checked; swap them for synthetic text if that matters.
- **Labels were written by the same agent and have not been reviewed by a person.** P10-P12 need someone who reads Sanskrit, the Hindi sentences need a Hindi reader, P03 and P21 are judgement calls. P24-P29 were added after earlier runs (before their own first run); the file says so.
- **N = 29 (13 should be kept, 16 should be dropped).** This can show that a change fixes or breaks a known pair. It cannot choose a threshold, and no accuracy figure follows from it. Thresholds stay **uncalibrated**.
- **The embedder** was the official ONNX export of `intfloat/multilingual-e5-small` (the model in `index_config.json`) run with `onnxruntime`, wrapped so the repo's own `SentenceTransformerEmbedder` code path ran unchanged. It was not compared number by number with the `sentence-transformers` output, so treat the similarities as "very close", not "identical".

Reproduce: `python rag/verify_eval.py --grid` (lexical only), `python rag/verify_eval.py --grid --embedder` (needs `sentence-transformers` and the model), `python tools/verify_nli_eval.py --model-dir DIR` (needs `onnxruntime`, `tokenizers` and a copy of the NLI model).

## Result (n of N pairs correct; false reject = a pair labelled "keep" that was dropped; false pass = a pair labelled "drop" that was kept)

| Settings | Correct | False rejects | False passes |
|---|---|---|---|
| **Today** (`cited_text`, no embedder at `/verify`) | 19 of 29 | 9: P02 P10 P11 P12 P16 P21 P22 P24 P25 | 1: P15 |
| + e5 for Hindi against English (`semantic_in_verify_endpoint`) | 21 of 29 | 7: P02 P10 P11 P12 P16 P21 P25 | 1: P15 |
| + e5 backstop for English too (`semantic_backstop`) | 20 of 29 | 6: P10 P11 P12 P16 P21 P25 | 3: P04 P05 P15 |
| `support_basis: body` (title words not counted) | 21 of 29 (with e5 for Hindi) | 8: adds P03 | 0 |
| `support_basis: best_sentence` | 21 of 29 (with e5 for Hindi) | 8: adds P03 | 0 |

(`body` and `best_sentence` are shown with e5 for Hindi, as that is the comparison with row 2. Without the embedder both are 19 of 29, 10 false rejects (adds P03), 0 false passes, the same count as today.)

## What this says

1. **Embedding similarity cannot tell a paraphrase from a paraphrase plus an unsupported claim.** The three English paraphrases that the lexical check drops or barely passes (P02, P03, P21) have an e5 cosine of 0.905, 0.870 and 0.857. The English pairs that should be dropped run from 0.808 to 0.904, and the ones with an unsupported tail score about the same as the paraphrases: P05 0.904, P15 0.894, P04 0.885. No threshold separates them. At the existing 0.88 the backstop rescues P02 and lets P04 and P05 through. Net: one more false reject fixed, two more false passes made. **The backstop stays off.**
2. **The same embedder separated the eight Hindi-against-English pairs** (unsupported 0.791 to 0.863, supported 0.879 to 0.924; margin 0.016). With the existing 0.88, two of three supported Hindi sentences are kept (P25 is 0.879, one thousandth under) and none of five unsupported. That is the only measured gain: 19 to 21 of 29 with no new false pass. It rests on eight pairs and unreviewed labels, and a false pass here would show a user an unsupported Hindi sentence as "checked", so `semantic_in_verify_endpoint` is **off** until a person has reviewed the Hindi labels. The same hook is already used in the grounded-answer path of `/search`.
3. **Counting title words lets in one unsupported sentence and one vague paraphrase.** P15 ("…improves sleep quality in insomnia patients") passes at 0.67 because "insomnia" is in the title. Without titles P15 is dropped, but P03 ("The narrative review reports better sleep quality…") is dropped too, since "narrative review" is only in the title. One false pass traded for one false reject, so `support_basis` stays `cited_text`.
4. **English about Sanskrit cannot be verified by these tools.** Lexical share is 0 to 0.25 and e5 gives 0.775 to 0.834 (P10-P12). Whether the three sentences are correct readings of the verse is for a Sanskrit reader.
5. **Negation and numbers are not an embedding job.** The sentence "did not improve…" (P06) is 0.879 similar to the passage it contradicts. The guards before the support step catch it; the backstop cannot override them (a test checks this).
6. **P16** is dropped by the study-design guard (the sentence says "randomized trials", the cited record is a review), although the passage says the same. The guard exists to stop a review being described as a trial. It was not changed; relaxing it for words that appear in the source text is an owner decision.

## NLI model (measured, not built in)

The remaining failures are about meaning, not vocabulary, so the same pairs were run through a multilingual NLI model: `MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7` (MIT licence), ONNX, on CPU, with `tools/verify_nli_eval.py`. The method was fixed before the first run: premise = the cited passage as the checker sees it (title + text), hypothesis = the sentence without `[n]`, supported when "entailment" is the model's top label. No threshold was tuned. "Guards, then NLI" keeps every rule that runs before the support step (citation, number, negation, quotation, study design) and lets the model replace only the word-overlap step.

| Set | Today (word overlap) | NLI alone | Guards, then NLI |
|---|---|---|---|
| 29 main pairs | 19 correct; 9 false rejects, 1 false pass | 25 correct; 2 false rejects (P10 P11), 2 false passes (P09, P23) | 25 correct; 3 false rejects (P10 P11 P16), 1 false pass (P23) |
| 13 stress sentences (X01-X13) | 9 correct; 3 false rejects, 1 false pass (X08) | not run | 13 correct |

(P09 passes "NLI alone" only because that column ignores the rule that a sentence must cite a passage.)

What it fixed: every English paraphrase (P02, P21), every Hindi-against-English paraphrase (P22, P24, P25, X10, X11), and every sentence with an unsupported part or an unsupported topic (P04, P05, P15, P20, X08: entailment 0.004 to 0.368), including P15, which word overlap passes, and P04 and P05, which the e5 backstop passes. In English it made no false pass on any pair.

What it did not fix, and what to be careful about:

- **A confident Hindi false pass.** P23 ("ashwagandha lowers cortisol and improves sleep onset") was entailed at 0.923 by a passage that says neither. The Hindi sentences written to test whether that was a one-off (X01-X06) were all rejected, so it is one case in eleven Hindi unsupported sentences (P23, P26-P29, X01-X06), not a pattern, but it shows the model can be wrong with high confidence in Hindi. A tuned threshold would not remove it without also removing P21 (0.910), and N is too small to tune on.
- **Sanskrit.** English sentences about the verse were not entailed (P10 neutral 0.618, P11 contradiction 0.507). The Hindi sentence about the same verse was entailed at 0.944 (P12). The two do not fit together, so P12 is not evidence that the model reads IAST.
- **P16** is still dropped, by the study-design guard, not by the model.
- **Cost.** About 100 ms for one sentence against a one-sentence passage, about 0.8 s against a passage eight times longer (2 CPU threads, this container). Peak memory 2 GB in the test process (fp32 model, 1.1 GB file; the 339 MB quantised file was not tried and could behave differently). Not measured on the Space's hardware. The proxy gives the check at most 8 s (D-101).

Nothing was switched on or built in. Using it would mean a new model in the Space, a decision on how to combine it with the word-overlap check (replace it, or require both), and the same pairs again with labels a person has reviewed. The 29 + 13 sentences are written and labelled by the same agent, so they show the direction, not how often the model is right on real AyurParam summaries.

## What is logged now

`POST /verify` also returns `details` (one row per sentence: position, text, cited numbers, decision `kept` / `dropped` / `abstain`, reason, the number that decided it, its method, and the scores `cited_text`, `body`, `best_sentence`, `best_source`, `semantic`) and `settings`. The Space logs one line per sentence (position, decision, reason, support, method, cited) and one summary line, never the sentence or passage text. The numbers are uncalibrated scores, not probabilities. The website proxy ignores the new fields.
