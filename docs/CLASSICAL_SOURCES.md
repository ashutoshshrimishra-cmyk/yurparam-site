# Classical sources: licence decisions and open questions

Rechecked 12 Dec 2026 for the classical pilot (Carakasaṃhitā, Sūtrasthāna 1). Earlier per-source research: [`CHARAKA_SOURCES.md`](CHARAKA_SOURCES.md) (Caraka), [`CLASSICAL_LICENCE_REVIEW.md`](CLASSICAL_LICENCE_REVIEW.md) (Aṣṭāṅgahṛdaya, Suśruta). This is a provenance record, not legal advice.

## Sources table

| Source | Use in the pilot | Licence (read from the source itself) | Lane | Decision |
|---|---|---|---|---|
| **SARIT `carakasamhita.xml`**, commit `1b819c4763a20e0270aba3d0e7f3cae55b37cee6` (2021-12-10, latest for this file), SHA-256 `9f8c1730…b583c71`, 3,503,235 bytes. Retrieved 2026-12-12T09:04:26Z; re-downloaded at the pinned commit 2026-12-12T18:36Z, identical hash. | Root text, IAST. One row per verse/prose unit (`rag/caraka_verse_table.py`). | `teiHeader/publicationStmt/availability status="restricted"`: "Copyright 2014-2018 SARIT. Distributed by SARIT under a Creative Commons Attribution-ShareAlike 3.0 Unported License." Link `http://creativecommons.org/licenses/by-sa/3.0/`. The header adds that SARIT "assumes no responsibility for unauthorised use that infringes the rights of any copyright owners". The repository has no LICENSE file; GitHub reports no licence; README.org does not mention a licence. | **review** (was `cleared` on 11 Dec; reopened 12 Dec on your instruction) | **Owner to decide** (questions below). Until then: local index only, no public output, no deployment. |
| SARIT `cakrapanidatta-ayurvedadipika.xml` | Not used | Header text says CC BY-SA "4.0 Unported", link says by-sa/3.0; anonymous e-text source | pending | Hold (unchanged) |
| **DCS**, `ambuda-org/dcs` | Not used | README: "License: CC-BY 4.0", source Oliver Hellwig DCS 2010–2021. No LICENSE file. | — | **Not usable for Caraka:** the repo has 14 kāvya/epic files and **no Carakasaṃhitā** (checked 12 Dec). The OliverHellwig DCS Caraka files were dropped on 11 Dec (overlap with GRETIL's NC input). No lemma layer. |
| **GRETIL** | Not used | Commercial use forbidden; Caraka file CC BY-NC-SA 4.0 | blocked | Excluded |
| **Mādhavanidāna**, Suśruta Project eTexts (`sushrutaproject/eTexts`, read 26 Dec 2026) | Chapter references and links only (`api/nidana.mjs`). No verse text copied. | TEI header and LICENSE: CC0 1.0. Its source, NIIMH e-Samhita, says "Copyright © CCRAS, New Delhi - All Rights Reserved". | review | **Owner decision needed**, or written permission from CCRAS, before any verse text is loaded |
| Team PDF (broken Devanagari) | **Not used** | — | — | Not ingested, not repaired. A test checks that no PDF and no dangling Devanagari vowel signs are in the repo. |
| IA `Caraka-sahit` (Sen Gupta 1897/98, PDM 1.0) | Not used | Public Domain Mark (uploader) | — | Cross-check only (unchanged) |

## What the SARIT header says (facts for the decision)

- **Edition.** `notesStmt`: e-text based on the **1941** edition of Yādavaśarman Trivikramātmaja Ācārya (Trikamji), input by Tsutomu Yamashita, Yasutaka Muroya, Yukio Yamanaka and Madhu K. P., first published on the Kyoto etext archive. `sourceDesc/bibl` gives date **1981** (4th ed., Munshiram Manoharlal) and names "3rd ed. Nirnaya Sagar Press, Bombay, 1941". Root text only; Cakrapāṇi's commentary is named in the title but not in this file.
- **Encoders.** Machine-readable version: Yamashita, Muroya, Yamanaka, Madhu K. P. TEI encoding: Dominik Wujastyk (authority). 2016 markup changes by VIAF 308710472.
- **Encoding conventions that matter for display** (`encodingDesc`): the printed edition is Devanagari; the e-text is IAST. Initial vowel elision (avagraha) is "reversed and marked" (`nārado 'asitaḥ`), and "external sandhis are undone and marked" (`yathā 'amarā`). So the IAST is **not a letter-for-letter copy of the printed page**. Footnote anchors (`&`) are "irregular" and "some notes have been omitted". Editor's notes are in `<note>`.
- **Known e-text typos** are acknowledged in the header ("l" for "p" in places). Example to check: Sū 1.4 reads `pajāpatiḥ` in the e-text (likely `prajāpatiḥ` in print; **not verified**, reviewer to confirm).

## ShareAlike (SA) in plain words

CC BY-SA 3.0 lets anyone copy, show and adapt the text, including commercially, on two conditions:
1. **Attribution:** name SARIT and the contributors, link the licence, and say if you changed the text.
2. **ShareAlike:** if you *adapt* the text (alter, transform or build on it) and share the result, you must share that adaptation under CC BY-SA 3.0 or a compatible licence.

For our site this likely means:
- Showing SARIT verses with credit and the licence link is allowed, also on a commercial site.
- Our derived verse data (cleaned text, Devanagari transliteration, verse table, any public export or Hugging Face dataset built from it) would have to be offered under CC BY-SA. Others could then reuse that data, also commercially.
- Whether the **rest of the site** (our code, our modern-paper summaries, a page that only places a verse next to other content) counts as an adaptation is a legal question. CC licences usually treat placing a work unchanged next to other material ("collection") differently from adapting it. **This needs your decision or a lawyer.**
- Fine-tuning a model on this text: whether a trained model is an "adaptation" is unsettled. Not planned now (verses come from the table, not a model).

## "Availability: restricted" in plain words

- In TEI, `status="restricted"` means "the text is not freely available" ([TEI P5 `availability`](https://tei-c.org/release/doc/tei-p5-doc/en/html/ref-availability.html)). That contradicts the CC BY-SA text right below it.
- It looks like a SARIT template value, not a real restriction: **80 of 85** XML files in SARIT-corpus carry `status="restricted"`, and every one of those 80 also carries a CC BY-SA licence link (25 × 3.0, 55 × 4.0). One file says `free`, four have no status (survey of `master`, 12 Dec 2026).
- That is an inference. Only SARIT (Dominik Wujastyk is the named authority) can confirm it.

## Questions for the owner

1. **ShareAlike:** do you accept that our derived Caraka verse data (table, transliteration, exports) is published under CC BY-SA 3.0 with attribution? Yes / No / ask a lawyer.
2. **Scope of SA for the site:** is showing verses next to our own content acceptable without putting the rest of the site under CC BY-SA? (Lawyer question.)
3. **"Restricted":** accept SARIT's CC BY-SA text as decisive, or first ask SARIT (Dominik Wujastyk) in writing to confirm that `status="restricted"` is a template value? If you want, I will draft the email.
4. **Upstream rights:** the e-text came from the Kyoto archive inputters (Yamashita et al.). Accept SARIT's licence as covering their work, or ask for confirmation too?
5. **Base edition:** the editor Yādavji Trikamji Ācārya's death year was not verified here; please confirm the 1941 edition's editorial text is out of copyright in India, or accept the risk.
6. **Which printed copy** should the reviewer compare against: Nirnaya Sagar 1941 (3rd ed.) or Munshiram Manoharlal 1981 (4th ed.)?
7. **Public repo:** the branch `feature/research-explorer-ui` is in a **public** GitHub repository, so it is not a private branch. I committed code and synthetic tests only; no SARIT chapter text. (Existing parser tests already contain a few trimmed real SARIT half-lines from 11 Dec.) Make the repo private, or keep the current rule?

When you decide: set `licence_lane` for `sarit_carakasamhita` in `rag/classical_sources.json` (status, redistribution_allowed, scope, decided_by, decided_on) and `public_output` in `rag/caraka_pilot_config.json`.
