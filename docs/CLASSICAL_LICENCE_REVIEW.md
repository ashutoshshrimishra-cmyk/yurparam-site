# Classical licence review: open decisions (audit A-13)

Prepared 11 Dec 2026 for the owner. Licence lane in `rag/classical_sources.json` (MASTER_PLAN §3): Caraka `cleared`; Aṣṭāṅgahṛdaya and all 11 Suśruta files `review`. Review sources are parsed into the local development index only and are excluded from every public or Hugging Face export by code (`--public-export-dir`).

Everything below is read from the files' own TEI headers. This is a summary for a decision, not legal advice.

## Aṣṭāṅgahṛdayasaṃhitā — SARIT `astangahrdayasamhita.xml`

File: <https://raw.githubusercontent.com/sarit/SARIT-corpus/master/astangahrdayasamhita.xml>, last commit `debcc08b41` (2020-07-09, "update rna, regularize name"), SHA-256 `21e5bff852108170f8cb6111edf2ebd2dfa3ddba2f85d97fcf88a5ae0cbda939`.

**Licence text** (`publicationStmt/availability`): "Copyright Notice. Copyright 2014-2018 SARIT. Distributed by SARIT under a Creative Commons Attribution-ShareAlike 3.0 Unported License." It summarises Share and Remix, with Attribution and Share Alike conditions, and adds: "SARIT assumes no responsibility for unauthorised use that infringes the rights of any copyright owners, known or unknown." Licence link: `http://creativecommons.org/licenses/by-sa/3.0/`. Text and link agree.

**Availability:** `<availability status="restricted">`. The header does not say what is restricted.

**Encoders and maintainers** (`respStmt`, in header order):
- Richard Mahoney (Indica et Buddhica): editing and conversion to TEI markup.
- Patrick McAllister: maintenance of the file for SARIT.
- Dominik Wujastyk: updating the TEI file.
- Jinkyoung Choi: markup update according to the SARIT guidelines.
- The `revisionDesc` also credits Wujastyk (2014: refactored verse numbers into `xml:id`) and Choi (2016).

**Source edition** (`sourceDesc`):
- Base e-text: "A machine-readable transcription of the Aṣṭāṅgahṛdaya", R. P. Das and R. E. Emmerick. Published as a CSX file by INDOLOGY, London, 1997, "born digital".
- The header thanks Das and Emmerick "for giving their permission for the free distribution of the base e-text of their subsequently printed edition". Our reading: this permission covers free distribution of the base e-text. The header does not say that it covers commercial use.
- Printed as: *Vāgbhaṭa's Aṣṭāṅgahṛdayasaṃhitā: the romanised text accompanied by line and word indexes*, compiled and edited by Rahul Peter Das and Ronald Eric Emmerick, Groningen: Egbert Forsten, 1998.
- Collated with: Kuṇṭe & Navare, Nirṇaya-sāgara Press, Bombay, 1902 (with Aruṇadatta's Sarvāṅgasundarā); and Claus Vogel's 1965 edition of the first five chapters (DMG/Steiner, Wiesbaden).

**Points for the decision:**
1. The same "CC BY-SA 3.0 + status=restricted" combination you accepted for Caraka.
2. Unlike Caraka, the base text is a modern scholarly edition (Das & Emmerick 1998). SARIT's licence rests on the editors' permission for "free distribution"; the header does not state that commercial reuse was included.

## Suśrutasaṃhitā — Saktumiva 2, 11 files

All 11 files carry `availability status="restricted"`, "Copyright (C) Dominik Wujastyk", and "Distributed by SARIT under a Creative Commons Attribution-ShareAlike 3.0 Unported License", with the by-sa/3.0 link. Every file is a provisional edition. A full per-file header summary was not requested and has not been written.
