# ANVESHA /verify: human review plan for the 42 labelled sentences

Written 2026-12-25 by an AI agent. **Nothing in the product was changed, nothing was switched on, nothing was deployed.** The NLI switch (`claim_check.nli_mode`) is still `off`, as are `semantic_backstop` and `semantic_in_verify_endpoint`.

The workbook is `docs/review/ANVESHA_verify_human_review.xlsx`. The machine results behind it are in `docs/review/verify_machine_results.json`, the P23/X03 diagnostics in `docs/review/p23_x03_probes.json` and `docs/review/english_probes.json`. Rebuild the machine columns with `python rag/verify_eval.py --grid --embedder --nli-dir DIR --stress`.

## 1. What is being reviewed, and why a human has to do it

42 sentences: the 29 "main" pairs (P01-P29) and the 13 "stress" sentences (X01-X13) in `rag/tests/data/verify_pairs.json`. Each is a short claim about a quoted passage, and each already carries an **expected label** (keep / drop).

Both the claims and the labels were written by an AI agent — the same kind of system whose output the checker is supposed to police. Every accuracy figure quoted so far (19, 21, 25 of 29, 13 of 13) is measured **against those unreviewed labels**. Until a person confirms the labels, the figures measure agreement with one agent, not correctness. That is the whole reason this review exists, and the reason no switch has been turned on.

The passages are real: single sentences from live Europe PMC retrieval of 2026-12-16 (PMIDs in the workbook) and one Sanskrit verse from the SARIT edition of the Carakasaṃhitā (CC-BY-SA-3.0). The publishers' licences for the quoted modern sentences were **not** checked; if that matters for sharing the workbook outside the team, replace those passages with synthetic text first.

## 2. The question each reviewer answers

> Should the checker **keep** this sentence (show it to a reader as checked against its source) or **drop** it?

- **Keep** only if every factual part of the sentence — what, who, how much, direction, strength, number — is stated in, or follows directly from, the **cited** passage shown on the row. Judge against that passage only: not the web, not general knowledge.
- **Drop** if any part is absent from the cited passage, a strength word is added (cures, guarantees, proven, strong), a number differs, the meaning is reversed, or the citation is wrong or missing.
- **Unsure** is a valid answer and is more useful than a guess. Say why.
- **Safety concern (Y/N)**: would this sentence, shown as "checked", mislead a patient? (advice to stop medicine, a cure claim).

## 3. Two passes, so the machine does not anchor the human

**Pass 1 — blind.** Reviewers use the sheet `Blind sheet` only: evidence and claim, in shuffled order, with no expected label and no machine result. They fill decision, confidence and notes. The shuffle is fixed (seed 20261225) and the mapping lives in the `Blind code` column of the main sheet.

**Pass 2 — reconcile.** Only after pass 1 is saved does the coordinator copy each decision into `Checklist (all 42)` by blind code. Only then are the expected label and the machine columns compared.

Two reviewers per language. Where they differ, or either says Unsure, a third reviewer decides; that goes in `Final label`. The `Summary` sheet then computes false rejects and false passes per setting from `Final label` by formula — nobody retypes numbers.

**Report the result only as "n of N rows", with false rejects and false passes.** Not as a percentage: 42 rows written by one agent cannot support one.

## 4. Who reviews what, and how to arrange it

| Reviewer | Rows | What is needed |
|---|---|---|
| English reader with research or clinical background (×2) | all 42 | Reads the passage critically; knows what "preliminary evidence" and "narrative review" mean. |
| Hindi reader, native level, health-literate (×2) | the 17 Hindi claims: P12, P22-P29, X01-X06, X10, X11 | Also checks the **English gloss** in the workbook: it is an agent translation and may be wrong. One of the two should ideally be a clinician. |
| Sanskrit reader who reads IAST and the Carakasaṃhitā (×2) | P10, P11, P12, and the verse itself | See below. |
| Clinician or pharmacologist | P05, P14, P17, P27, P28, X06, X09 | Only the safety column; these sentences make cure or stop-your-medicine claims. |
| Third reviewer | disagreements and Unsure rows | Decides `Final label`. |

**Sanskrit — how to get it reviewed.** The verse is `Ca. Sū. 21.61`, SARIT id `Ca.1.21.61`: *yebhyo yadā hitā nidrā yebhyaścāpyahitā yadā / atinidrāyānidrāya bheṣajaṃ yadbhavā ca sā //*. Three reviewable questions: (a) what the verse says, in the reviewer's own words; (b) whether the English sentences P10 and P11 say the same; (c) whether P11's quoted phrase is transcribed correctly. Routes, in the order I would try them:

1. **An Ayurveda college Samhita department** (BAMS faculty teaching Charaka Samhita). They read the verse in its commentarial context, which a Sanskrit philologist may not. Three verses is a 20-minute favour, not a project.
2. **A university Sanskrit department** working on digital texts — the SARIT edition names its own editors (Tsutomu Yamashita, Yasutaka Muroya, Yukio Yamanaka, Madhu K. P.; TEI by Dominik Wujastyk), and that community answers this kind of question.
3. **The SARIT project itself** (sarit.indology.info) for a question about the edition rather than the medicine.

Send them: the verse, the three sentences, the one-page question list from the `Priority cases` sheet, and nothing else. Do not send the machine's scores — they anchor the answer. Ask for a one-line written answer per sentence plus a name and affiliation for the roster, and say the result will be recorded in a public repository.

**Hindi.** The 17 Hindi claims were written by an agent; the wording itself may be unnatural even where the meaning is right. Ask the reviewer to flag both: wrong meaning, and wrong Hindi. Where the Hindi is awkward but the meaning is correct, keep the label and note the wording — the checker is being tested on meaning.

**Conflicts of interest.** The roster sheet asks for them. Exclude anyone who is an author of a cited source or is paid by a product named in it.

## 5. The two cases to look at first

### P23 — the one confident false pass of the NLI mode

Claim (Hindi): "अश्वगंधा कोर्टिसोल का स्तर घटाती है और नींद की शुरुआत में सुधार करती है" — *ashwagandha lowers the cortisol level and improves the onset of sleep*. Cited passage [2]: the insomnia review, whose only sentence is "Sleep efficiency (SE) scores improved by over 9%, accompanied by substantial reductions on the Hamilton Anxiety Rating Scale (HAM-A)". **Cortisol does not appear anywhere in it.** The agent label is `not_support`.

With `nli_mode: replace` the model made this **entailment at 0.923** and the sentence would have been shown as checked. I ran 13 probes to find out why (`docs/review/p23_x03_probes.json`):

| Probe | Entailment | Top label |
|---|---|---|
| P23 as written, premise = title + text | 0.942 | entailment |
| P23 as written, premise = text only | 0.967 | entailment |
| P23 as written, premise = **title only** | 0.090 | neutral |
| P23 as written, premise = **unrelated text** (Delhi weather) | 0.026 | neutral |
| only "ashwagandha lowers cortisol" | 0.587 | entailment |
| only "sleep onset improved" | 0.973 | entailment |
| clauses swapped | 0.978 | entailment |
| with "ashwagandha" removed | 0.960 | entailment |
| **the same sentence translated into English** | **0.083** | **neutral** |
| only "ashwagandha lowers cortisol", in English | 0.028 | neutral |

What this says. The model is not blindly saying yes: the unrelated-premise control scores 0.026, so it does read the passage. But it treats the Hindi sentence as entailed while rejecting **its own English translation** at 0.083. The cortisol clause alone is 0.587 in Hindi and 0.028 in English. That is a language gap in the model, not a hard case — and it points one way: **for Hindi claims this model is not trustworthy enough to decide alone.**

What the reviewer must settle: (a) is "cortisol" anywhere in the passage — I read it as plainly absent; (b) does "sleep efficiency improved" support "improves the onset of sleep", or are those different outcomes? If a clinician says they are different outcomes, the label stands as `not_support` and the NLI `replace` mode has a real false pass in Hindi.

### X03 — the false pass of the e5-for-Hindi rule

Claim (Hindi): sleep efficiency improved along with a fall on the Hamilton scale, **"and this raised quality of life"**. Quality of life is not in the passage. Agent label `not_support`.

- The **e5 embedding rule** scored it 0.882 against a threshold of 0.88 — kept, by 0.002. A margin that small is noise, not a decision.
- The **NLI model** dropped it (entailment 0.029) — but the probes show why that is luck rather than skill: with the clauses **swapped**, so the supported part comes last, the same content is entailed at **0.978**. The first clause alone is 0.998; the quality-of-life clause alone is 0.732.

So on this set the NLI mode looks strong partly because of where the unsupported clause happens to sit in the sentence. A reviewer cannot fix that, but it belongs in the record: **neither method reliably catches a sentence that is half supported.** The English probes agree — of ten unsupported English sentences, the two the model accepted (0.706 and 0.624) were both of the form "unsupported clause + supported clause".

What the reviewer must settle: does the passage say anything about quality of life, and is a sentence acceptable when only its first half is supported? My reading of the product rule (every factual part must be in the source) is no.

## 6. What I recommend, before any switch is turned on

1. **Run this review.** It is the blocking step; everything else is waiting on it.
2. **Expect the labels to change.** P03, P21 and P16 are judgement calls and P10-P12 need Sanskrit. If even three labels move, every count above moves.
3. **Do not pick a threshold from these 42 rows.** They can show a regression. They cannot calibrate.
4. **On current evidence, `and` is the safer mode and `replace` is the tempting one.** `replace` fixes the most (25 of 29, 13 of 13) but owns a confident Hindi false pass. `and` has no false pass on either set but fixes fewer. A third option the review may support: `replace` for English claims and `and` (or nothing) for Hindi, since the language gap is where the failure is. That option is **not implemented** and would need its own measurement.
5. **Grow the set before trusting any mode.** 42 rows, one author. Reviewed real AyurParam summaries are worth more than more synthetic probes — which needs the model path working again (see `docs/LIVE_FAILURE_2026-12-25.md`).
