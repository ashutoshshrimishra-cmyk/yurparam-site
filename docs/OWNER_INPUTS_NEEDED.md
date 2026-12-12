# Owner inputs needed

Open items that only the owner can decide or supply (MASTER_PLAN §0 STOP list). Engineering continues around each one. Newest first within each section.

## Blocking acceptance criteria

1. **The Pages 1–6 spec text.** `docs/AGENT_SPEC.md` still says "Not received". MASTER_PLAN refers to spec items that exist only there: acceptance tests T1–T11, the 13 report sections, §4.1 (artifact contract), §4.7 (evaluation harness) and §5.3 (hardcode removal list). Until the text arrives, these are implemented from MASTER_PLAN's own wording only, and each one is marked "inferred" in PROGRESS.md. Paste the spec and it will be saved verbatim.

## Licence and permission decisions (STOP a)

2. **Aṣṭāṅgahṛdaya (SARIT) and 11 Suśruta (Saktumiva 2) files.** Lane: `review`. They are in the local index and excluded from public export. Header summary: `docs/CLASSICAL_LICENCE_REVIEW.md`.
3. **Caraka (SARIT) `redistribution_allowed: true`.** Carried over from your 11 Dec 2026 acceptance, which already allowed the public export of the Caraka subset (without footnotes or variants). Please confirm, since MASTER_PLAN now makes redistribution a separate flag.
4. **Edition footnotes and variant readings** (Caraka, Aṣṭāṅgahṛdaya): withheld from every export until you review their licence.
5. **Pending sources need `docs/permissions/<source_id>.md`** (who granted, scope, date, link or letter) before any real text is fetched: Gulabkunverba 1949, Vidyotini 1962, Kaviratna scans, AIKosh PDFs, SARIT Āyurvedadīpikā. See `rag/source_candidates.json`.
6. **Kaviratna translators' death years** (Avinash Chandra Kaviratna, Pareshnath Sarma, Manmatha Nath Bandyopadhyay). Not found; needed for the Indian copyright term.

## Publishing, secrets and paid services (STOP b, d)

7. **Hugging Face dataset upload** of any index or public export. Not done; needs your go-ahead and a WRITE token in Kaggle Secrets.
8. **Kaggle artifacts.** M1 can import a Kaggle-built modern index (`build_index.py` output directory). Provide the directory when ready.
