# Owner inputs needed

Open items that only the owner can decide or supply (MASTER_PLAN §0 STOP list). Engineering continues around each one. Newest first within each section.

## Blocking acceptance criteria

1. **The Pages 1–6 spec text.** `docs/AGENT_SPEC.md` still says "Not received". MASTER_PLAN refers to spec items that exist only there: acceptance tests T1–T11, the 13 report sections, §4.1 (artifact contract), §4.7 (evaluation harness) and §5.3 (hardcode removal list). Until the text arrives, these are implemented from MASTER_PLAN's own wording only, and each one is marked "inferred" in PROGRESS.md. Paste the spec and it will be saved verbatim.

## Licence and permission decisions (STOP a)

0. **Lexicon sources (M4).** Details in `docs/LEXICON_SPEC.md`.
   - **WHO ISTA Ayurveda** is CC BY-NC-SA 3.0 IGO and **ICD-11 TM2** is CC BY-ND 3.0 IGO. Under your rules both are blocked, even though the brief listed "WHO open terms" as loadable. Load them only if you obtain WHO permission for commercial or derivative use.
   - **NAMASTE** has no licence or terms on its portal. Decide, or obtain written permission from the Ministry of Ayush.
   - **AI4Bharat Indic-Glossaries** and **Ayurwiki** need a decision.
   - The one loaded source (Amidha Herb Database, CC BY 4.0) does not state its own upstream sources. Confirm that it is acceptable.

2. **Aṣṭāṅgahṛdaya (SARIT) and 11 Suśruta (Saktumiva 2) files.** Lane: `review`. They are in the local index and excluded from public export. Header summary: `docs/CLASSICAL_LICENCE_REVIEW.md`.
3. **Caraka (SARIT) `redistribution_allowed: true`.** Carried over from your 11 Dec 2026 acceptance, which already allowed the public export of the Caraka subset (without footnotes or variants). Please confirm, since MASTER_PLAN now makes redistribution a separate flag.
4. **Edition footnotes and variant readings** (Caraka, Aṣṭāṅgahṛdaya): withheld from every export until you review their licence.
5. **Pending sources need `docs/permissions/<source_id>.md`** (who granted, scope, date, link or letter) before any real text is fetched: Gulabkunverba 1949, Vidyotini 1962, Kaviratna scans, AIKosh PDFs, SARIT Āyurvedadīpikā. See `rag/source_candidates.json`.
6. **Kaviratna translators' death years** (Avinash Chandra Kaviratna, Pareshnath Sarma, Manmatha Nath Bandyopadhyay). Not found; needed for the Indian copyright term.

## Publishing, secrets and paid services (STOP b, d)

7. **Hugging Face dataset upload** of any index or public export. Not done; needs your go-ahead and a WRITE token in Kaggle Secrets.
8. **Kaggle artifacts.** M1 can import a Kaggle-built modern index (`build_index.py` output directory). Provide the directory when ready.

## Review and safety (M4)

9. **Reviewer CSV.** Template: `docs/reviewer_lexicon_template.csv`. Columns: term, target_term, relation, decision (y/n/partial), reviewer, date. Export proposed entries with `python rag/lexicon.py export-review`. Import is the only way to approve.
10. **Source authority tier order.** Currently WHO/ICD (1) > NAMASTE (2) > others (3) in `rag/query_config.json` `lexicon.source_tiers`. Confirm, or change it there.
11. **Emergency wording (STOP e).** Phrases are seeded only from MASTER_PLAN §8 (English). The user-facing message (`safety.emergency`, India 112) and Hindi or Hinglish phrases need your approved wording. Until then an emergency query returns no research results and no message text.
12. **Hindi UI strings.** `rag/i18n/hi.json` is an agent draft; please review.
13. **Rules R1–R9** are referenced in the M4 brief but defined in the missing spec.

## Research adapter v3 (M5)

14. ~~`build_info.json` key~~: confirmed `system_prompt` (owner, 12 Dec 2026).
15. **Data v2.4 record schema:** keys confirmed (id, kind, lang, design, question, sources, answer, claims, n_src, ref). The inner shape of `sources` is still unseen; `MODE = "data_check"` prints SCHEMA OK/FAIL per split.
16. **v2 prompt and eval:** hyperparameters received (D-38). Still needed: the old notebook's `rs_prompt` function (v2 prompt layout; it is not in this repo), `eval_summary.json` metric definitions, and the IDs of the 40 eval questions (`v2_eval_ids.txt`).
17. **Semantic threshold.** Run `MODE = "data_check"` on Kaggle CPU and pick `semantic_min_support` from the printed calibration table (`rag/evidence_config.json`).
18. **Doctor test set.** Keywords + filled `docs/doctor_keyword_review_template.csv`, kept private; and confirm the proposed 70% metric (top result relevance ≥ 2, reference correct, summary faithful).
19. **Hindi caution strings** in `rag/i18n/hi.json` (`evidence.*`, `summary.*`) need review.
20. **`HF_TOKEN`** with write access to the private adapters repo, in Colab/Kaggle Secrets only.

## Classical pilot (SARIT Caraka Sū 1)

21. **Licence questions 1–7** in `docs/CLASSICAL_SOURCES.md` (ShareAlike, "restricted", upstream inputters, base edition, printed copy for the reviewer, public repo). The Caraka lane is `review` until you answer.
22. **Reviewer:** a Sanskrit-knowing reviewer fills `/projects/sandbox/caraka_pilot/verse_review_su1_sample20.csv` (ok/error against the printed book) and sends it back for import.
23. **Rules R1–R9** are referenced in the brief but not present in AGENT_SPEC.md (spec pages still missing).

## Research API (M2)

24. **HF login for the index upload and the Space.** This sandbox has no Hugging Face token, so the upload and the Space deploy must run where you can log in (Codespace or Kaggle). See docs/RESEARCH_API.md.
25. **Classical licence decision** (docs/CLASSICAL_SOURCES.md): until Caraka/AH/Suśruta are cleared for public display, `classical_refs` is always empty on the website (the API reports how many passages were withheld).
26. **Answer panel:** the branch has your popup-close + `cards-live.js` version; `tools/answer_in_page.py` (panel + Back) conflicts with it. Choose one.

## Emergency message: PROPOSAL (not enabled)

Taken from AACHARYA `brain/safety.py` (your repo, MIT), English and Hindi only. Nothing is enabled: `rag/query_config.json` keeps `emergency.message_approved: false`, so an emergency query still returns no research results and no message text. To enable, approve or edit the wording below; I will then add it to `rag/i18n/{en,hi}.json` (`safety.emergency`, `safety.mental_health`) and set `message_approved: true`.

Numbers: **112** is India's single emergency number; **14416** is Tele-MANAS (national mental-health helpline). Please confirm both before approval.

| Key | English | Hindi |
|---|---|---|
| `safety.emergency` (red-flag symptoms) | These can be serious symptoms. Please do not rely on home remedies. See a doctor right away or call 112 for emergency help. | ये गंभीर लक्षण हो सकते हैं। कृपया घरेलू उपाय पर निर्भर न रहें। तुरंत डॉक्टर को दिखाएँ या आपातकाल के लिए 112 पर कॉल करें। |
| `safety.mental_health` (self-harm, suicidal thoughts) | I am sorry you are feeling this way. You are not alone. Please talk to someone you trust right now, or call Tele-MANAS at 14416. If you are in immediate danger, call 112. | मुझे दुख है कि आप ऐसा महसूस कर रहे हैं। आप अकेले नहीं हैं। कृपया अभी किसी भरोसेमंद व्यक्ति से बात करें, या टेली-मानस 14416 पर कॉल करें। तुरंत खतरा हो तो 112 पर कॉल करें। |

Open points for your decision: which phrases trigger the mental-health message (today only the MASTER_PLAN §8 English examples are configured); Hindi and Hinglish trigger phrases; whether the research site should show the message only, or the message plus no results (current behaviour).
