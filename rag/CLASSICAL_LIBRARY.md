# Classical Ayurveda library ingestion

`classical_ingest.py` creates a citation-preserving, license-gated JSONL corpus from selected TEI XML files. This is the first classical-library component for the AyurParam RAG track. It does not merge the records into the current Europe PMC index yet.

## Approved source scope

The registry in `classical_sources.json` contains only:

- 11 latest `_new.xml` provisional-edition files from `sushrutaproject1/Sushrutasamhita_Saktumiva2` on `main`;
- SARIT's `astangahrdayasamhita.xml` on `master`;
- SARIT's `carakasamhita.xml` on `master` (added 11 Dec 2026 after the owner's licence sign-off; see [`docs/CHARAKA_SOURCES.md`](../docs/CHARAKA_SOURCES.md)).

Saktumiva 1, 10k alignment files, manuscript transcription files, and other repository content are intentionally excluded. Aṣṭāṅgahṛdaya and Carakasaṃhitā come from SARIT, not Wisdomlib or other viewer sites. No other Caraka source is ingested: GRETIL and Āyurjñānam are NC-licensed, DCS was dropped by the owner, and the AIKosh PDFs are on hold.

Raw branch URLs select the latest file at ingestion time. Every accepted payload is therefore pinned in the generated metadata by its source URL, repository and ref, file path, fetch timestamp, and SHA-256 digest. Keep a released `raw/` directory and `classical_manifest.json` together when exact reproducibility matters.

## Licence lane (MASTER_PLAN §3)

Every registry entry carries `licence_lane`: `status` (`cleared`, `review`, `pending` or `blocked`), `redistribution_allowed`, `scope`, who decided and when, an optional `permission_file`, and a note. The registry is validated at load. `redistribution_allowed: true` is refused unless the status is `cleared`.

- `cleared` and `review` sources are fetched and parsed into the local index.
- `pending` and `blocked` sources are never fetched. The ingester skips them and lists them under `skipped_by_licence_lane` in the manifest.
- Sources not yet in the registry live in `source_candidates.json`, which may hold only `pending` or `blocked` entries. For each pending candidate, `permission_files_present()` reports whether the owner has added `docs/permissions/<source_id>.md`. None exist yet.
- The lane is copied into every passage as `source.licence_lane`. The TEI licence gate below still runs for every file; the lane never replaces it.

## Licensing gate

Neither upstream repository has a top-level license that can authorize the complete corpus. The ingester therefore checks every TEI document independently:

1. It requires a `teiHeader`.
2. It extracts the document's own `availability` text.
3. It accepts the file only when that text contains a phrase from the explicit `license_allowlist` in `classical_sources.json`.
4. It stores the full normalized availability text, matched phrase, canonical license ID, and attribution in passage and build metadata.
5. A missing or unrecognized license rejects that source. The source contributes no passages, appears under `rejected_sources`, and makes the command return a non-zero status.

The initial allowlist covers Public Domain, CC BY 4.0, and CC BY-SA 3.0/4.0. Adding a source under another license requires an explicit, reviewed allowlist entry. A registry claim alone never bypasses the TEI-header check.

Non-commercial or no-derivatives terms reject a file even when an allowlisted phrase is also present. The check covers the availability text and attribute values such as `ref/@target`. The TEI `availability/@status` value is stored as `availability_status`. All 13 current files say `restricted` while their text grants CC BY-SA 3.0; that combination needs human licence review before redistribution and does not by itself reject a file. The owner's decision is recorded in the registry's `licence_lane` (see above) and copied into every passage's `source.licence_lane`. The Caraka entry is `cleared`. A review never bypasses the TEI-header check.

A header whose visible text and licence link name different licences is rejected as contradictory, even if both are allowlisted. SARIT's `cakrapanidatta-ayurvedadipika.xml` says "ShareAlike 4.0 Unported" but links to `by-sa/3.0`, so the gate rejects it; none of the 13 registry files is affected.

The inspected Suśruta and SARIT files state Creative Commons Attribution-ShareAlike 3.0 terms. Preserve attribution and ShareAlike obligations when redistributing source text or derived corpora. The output attributes Aṣṭāṅgahṛdaya to SARIT, R. P. Das, R. E. Emmerick, and the additional TEI contributors named in its header.

## Edition status and evidence category

All Suśruta registry entries are fixed to `provisional`. The parser retains that status unless an `editionStmt` explicitly identifies a verified or final edition; filenames, recent changes, or the presence of clean TEI are not treated as verification. Do not present Saktumiva 2 passages as final or fully verified.

Aṣṭāṅgahṛdaya is labeled `SARIT edition; machine-readable transcription`. Every passage has `evidence_category: classical_tradition`. Downstream reporting must keep classical textual statements separate from modern clinical evidence and must not claim that one proves the other.

## Extraction rules

The parser uses `xml.etree.ElementTree` and compares local element names, so default or prefixed TEI namespaces are handled safely. DTD and entity declarations are rejected. Whitespace is collapsed, but Sanskrit characters are not changed or transliterated.

### Suśrutasaṃhitā

Each `<lg xml:id="SS...">` in a sthāna/adhyāya hierarchy becomes one passage. Text is assembled from its `<l>` elements. Headers, trailers, notes, apparatus and variant elements, anchors, and page breaks do not enter the text. The output retains:

- exact `xml_id` and `canonical_reference`;
- work, sthāna, and adhyāya names and numbers;
- Sanskrit text and language tag;
- provisional edition status and any explicit edition statement;
- complete source, integrity, attribution, and license metadata.

### References: internal, canonical, and display (passage schema 1.1)

Every passage has an `internal_reference`. It is unique within its source and drives the deterministic `passage_id` and ordering. `canonical_reference` is set **only** when the source gives a verse number for the passage (`reference_kind: "verse"`, `citable_as_verse: true`). The other two kinds have `canonical_reference: null` and must never be cited as a verse number:

- `unnumbered`: Caraka text that the edition leaves unnumbered. The internal reference (`Ca.1.4.7+1`) is our ID, not SARIT's.
- `uncertain`: a source-native ID whose meaning the file does not document, or which contradicts the file (Aṣṭāṅgahṛdaya). `reference_uncertain: true` and `uncertainty_reasons` say why.

`display_reference` holds ready-made labels (`label`, `source_label`, `text_en`, `text_hi`). They are built from [`classical_display.json`](classical_display.json), which maps each work's sthāna numbers to names and abbreviations and holds the templates. A UI must read these fields or that file; it must not hardcode sthāna names. Examples:

| Passage | `label` | `text_hi` |
|---|---|---|
| Caraka verse `Ca.1.1.3` | `Ca. Sū. 1.3` | `Ca. Sū. 1.3 (SARIT Ca.1.1.3)` |
| Caraka unnumbered `Ca.1.4.7+1` | `after Ca. Sū. 4.7, unnumbered text` | `Ca. Sū. 4.7 के बाद, बिना number का पाठ (SARIT Ca.1.4.7 के बाद)` |
| AH uncertain `Ah.1.1.029and-1-a` | `AH Sū. 1, line Ah.1.1.029and-1-a (reference uncertain)` | `AH Sū. 1, SARIT line Ah.1.1.029and-1-a, छपा अंक “29+(1)”; reference अनिश्चित` |

`rag/citations.py` checks citations against parsed passages. `ClassicalCitationIndex.verify(reference)` accepts a canonical verse reference, or a line ID of a verse (`Ca.1.1.3ab` → `Ca.1.1.3`). It refuses internal unnumbered references (`internal_reference_not_a_verse_number`) and uncertain IDs (`reference_uncertain`), and returns the display text to use instead. No UI or generation code calls it yet; that wiring belongs to the API and frontend pages.

### Aṣṭāṅgahṛdayasaṃhitā

The teiHeader documents one line-ID scheme: `Ah.<part>.<chapter>.<verse><line>` ("xml:id="Ah.1.9.019a" refers to … Part 1, Chapter 9, Verse 19, Line 1"). Each `<lg type="stanza">` becomes one passage. A stanza gets `reference_kind: "verse"` and a canonical reference such as `Ah.1.9.019` only when all of these hold:

- every line ID follows that scheme (line letters `a`–`f`, or a joined pair such as `ab`);
- all lines name the same verse;
- the ID's part and chapter match the enclosing divisions;
- the verse number printed at the end of the stanza (`… || 19 ||`, kept as `printed_number`) agrees with the ID;
- the editor has not marked the stanza (`<label>sic ?</label>`).

Any other stanza is kept as `reference_kind: "uncertain"`. Its native line IDs stay in `line_ids`, the internal reference is `uncertain:<first line ID>`, and the reasons are listed. Only a repeated `xml:id` or a repeated verse reference rejects the whole file.

Line-ID patterns in the live file (11 Dec 2026, SHA-256 `21e5bff8…a939`; N = digits). The header explains none of the irregular patterns. "Printed" is the edition's own number at the end of the stanza.

| Pattern | Lines | Example | Printed | What the file shows | Kind |
|---|---|---|---|---|---|
| `Ah.N.N.N` + one letter | 14,940 | `Ah.1.9.019a` | `19` | Documented scheme | verse |
| `Ah.N.N.Nab` | 17 | `Ah.1.8.055ab` | `55ab` / `55f` | Documented scheme; a joined line pair. Stanza 1.8.55 runs to lines e and f | verse |
| `Ah.N.N.NandN` + a/b/c/d/ab/none | 211 | `Ah.1.2.038and1a` | `38+1` | Extra verse printed as "N+k" after verse N; not explained | uncertain |
| `Ah.N.N.Nand-N-` + a/c/ab | 48 | `Ah.1.1.029and-1-a` | `29+(1)` | Extra verse printed with parentheses "N+(k)"; not explained | uncertain |
| `Ah.N.N.N.NandN` + a/c/ab/none | 118 | `Ah.1.2.005.1and1a` | `5-1+1` | Sub-numbered verse plus extra verse ("N-1+k"); not explained | uncertain |
| `Ah.N.N.N.Nand-N-` + a/c/ab | 36 | `Ah.1.18.025.1and-1-a` | `25-1+(1)` | As above with parentheses | uncertain |
| `Ah.N.N.Nū̆` + ab/a/c/none | 51 | `Ah.1.18.059ū̆ab` | `59ū̆ab` | Verse number with the sign "ū̆"; meaning not stated | uncertain |
| `Ah.N.N.Nū̆andN` + a/c/ab/none | 10 | `Ah.1.21.022ū̆and1a` | `22ū̆+1` | "ū̆" plus extra verse | uncertain |
| `Ah.N.N.Nūab` | 2 | `Ah.1.22.011ūab` | `11ū̆ab` | ID lacks the breve that the printed number has | uncertain |
| `Ah.N.N.Nand-Nū̆-ab` | 1 | `Ah.4.6.033and-1ū̆-ab` | `33+(1ū̆)ab` | Parenthesised extra verse with "ū̆" | uncertain |
| `Ah.N.N.N.N-N-andN` + a/c/ab | 3 | `Ah.6.16.005.1-1-and1ab` | `5-1(1)+1ab` | Nested sub-numbering; not explained | uncertain |
| `Ah.N.N.N` (no line letter) | 2 | `Ah.1.3.002` | `58ū̆` | Contradicts the file: sits after `Ah.1.3.058c` and is spelled like the real verse `Ah.1.3.002` | uncertain |

That is 482 undocumented line IDs in 284 stanzas, plus the 17 documented `ab` lines (499 in all, as first reported). One regular stanza, `Ah.4.6.025`, is also uncertain: its second line prints `26` and the editor marked both lines `sic ?`. Result: 7,726 passages, 7,441 verses and 285 uncertain; all 15,439 line IDs are carried.

Other content:

- The 2,993 `<note type="variants">` inside lines go to `variant_readings` with their line ID.
- The 126 margin notes are page references to the Kuṇṭe & Navare 1902 (`K edn`) and Vogel 1965 (`V edn`) editions; none is Sanskrit text. They are kept in `part.edition_page_references` (6) and `chapter.edition_page_references` (120).
- `sic ?` labels go to `editorial_remarks`. In two lines SARIT wrapped Sanskrit syllables in `<label>` (`rasāñja<label>na</label>`, `dāḍima-<label>tva</label>cam`). Dropping them would delete text, so they stay inline and are listed in `label_text_kept_inline`.
- The printed number `|| … ||` stays in `text`, as it is in the file.
- Check on the live file: exact letter conservation. All 805,110 letters in the `<l>` elements, after removing the ID labels, are in `text`, `variant_readings` or `editorial_remarks`.

Passage IDs are deterministic hashes of source ID plus internal reference. Only byte-for-byte-equivalent generated records with the same deterministic ID are removed. Equal Sanskrit text at different references or in different sources remains separate; textual variants are never merged.

### Carakasaṃhitā

SARIT's file is a root-text transcription of the Yādavaśarman Trivikramātmaja Ācārya (Trikamji) edition. Structure: `div` level1 = sthāna, level2 = adhyāya, level3 = pāda (Cikitsā 1 and 2 only). Text sits in `<lg>/<l>` verses and `<p>` prose. Every ID is also printed in a `<label>`, which is removed from the text.

- **References.** `canonical_reference` keeps SARIT's scheme, `Ca.<sthāna>.<adhyāya>[.<pāda>].<verse>`, for example `Ca.1.1.3` or `Ca.6.1.2.1`. Half-verse IDs (`ab`, `cd`, `ef`) of one verse become one passage; the original IDs stay in `line_ids`. Single-letter suffixes (`Ca.5.1.9a`, `…9b`) are separate paragraphs and keep their own references. Part IDs such as `Ca.1.18.7-2` are kept.
- **Unnumbered text is never merged into a numbered verse.** In the edition many verses and prose lines carry no number. A line without an ID inside the same `<lg>` as a numbered line belongs to that verse. Any other unnumbered `<lg>`, or run of `<p>`, becomes its own passage with `reference_kind: "unnumbered"`, `canonical_reference: null`, `follows_reference`, and `unnumbered_origin` (`verse_group` or `prose`). Its internal reference `<previous reference>+<n>` (for example `Ca.1.4.7+1`) is our own ID, not a SARIT verse number, and is displayed as "Ca. Sū. 4.7 के बाद, बिना number का पाठ".
- **Why 146 verse groups but 571 unnumbered passages.** The two numbers count different things. Of the 146 `<lg>` without IDs, 139 stand alone and 7 sit inside a numbered `<p>`, so they belong to that verse. The 571 unnumbered passages (live run, 11 Dec 2026) are:

  | Origin | Passages | What it is |
  |---|---|---|
  | `verse_group` | 140 | 139 standalone no-ID `<lg>`, plus one group in Ci. 6.59 whose numbered line `Ca.6.6.60` comes after two unnumbered lines and a footnote line in the same `<lg>` |
  | `prose` | 429 | runs of `<p>` without an ID after a numbered passage |
  | `prose` holding a rejected ID | 2 | the text of `Ca.2.7-1` and `Ca.6.12-103` |
  | footnote-only | 0 | No unnumbered passage consists only of footnote text. Two unnumbered prose passages had a footnote span moved out. The one footnote-only passage is the numbered `Ca.1.27.277` |
- **ID defects** are repaired only when the file itself shows the right value, and each repair is logged in `id_corrections`. Surrounding whitespace is removed (`Ca.4.1.156 `). `Ca.2.7.71` is rebuilt from its visible label `Ca.2.7.7,(1)` as `Ca.2.7.7.1`. `Ca.1.18.7.-1` becomes `Ca.1.18.7-1` like its siblings. An ID that does not name a verse inside its own division (`Ca.2.7-1` in Nidāna 6, `Ca.6.12-103`) is not invented into a reference: it is listed in `rejected_xml_ids` and its text is kept as an unnumbered passage. A repeated ID or reference rejects the whole file.
- **Verse groups without IDs.** The file has 146 `<lg>` without any ID. 139 stand alone and each becomes its own unnumbered passage. The other 7 sit inside a numbered `<p>` (`Ca.2.7.19` "bhavanti cātra--- <lg>…") and stay part of that numbered passage.
- **Variant readings** are removed from the text and kept in `variant_readings`. That covers the 200 untyped `<note>` elements, 11 inline brace annotations written as plain text (`…okasātmyaṃ{ṅ.okasātmyaṃ}`, recorded as `type: inline_brace` with the siglum letter; the header does not explain the sigla), and the single `<app>`, where the `<lem>` reading stays in the text and the `<rdg>` (with its witness) is recorded. Each record has the line ID and the following words of text, to locate it. Variants are never merged into the text.
- **Edition footnotes.** The TEI header says `&` marks a footnote anchor of the printed edition, with the footnote text nearby. Bare `&` anchors are removed. Text inside a contained `(&…)` span goes to `edition_footnotes`, not the main text. When a span crosses passage boundaries (Cikitsā 15.22–35 and 30.219–220), the text is kept and `edition_footnote_unresolved: true` marks it for checking against the printed edition. A numbered verse that lies wholly inside a span (`Ca.1.27.277`) keeps its text with `text_is_edition_footnote: true`.
- **Other markup is kept verbatim.** The header documents `+` as the marker for undone sandhi or reversed avagraha (`dhīmatā+ātmasukhārthinā`, 251 times). Undocumented signs are left as they are: `` ` `` (231), `*` (149), `^` (4), and one parallel reference `(=Sū.sū.45.142cd)`. They are not edited out because their meaning is not stated in the file.
- **Labels.** A visible `<label>` that disagrees with its `xml:id` in any way other than the sub-number form is logged in `id_corrections` as "visible label differs from xml:id; xml:id kept". The live file has none.
- **Names** come only from the file: sthāna names from `<head>`, adhyāya and pāda names from the `… nāma …` colophon in `<trailer>`. Where sandhi fuses the name with `nāma` (for example `…nāmāṣṭamo`), `name` is null and the full `colophon` is kept rather than a guessed split.
- Chapter documents mark such text in their citations: `[Ca.1.27.277; printed-edition footnote]` and `[Ca.1.4.7+1; unnumbered in the edition]`, and each `references` entry carries `numbered` and `text_is_edition_footnote`.
- Output keeps e-text order in `sequence`. A check on the live file confirms exact letter conservation: every letter in the `<l>`/`<p>` text, after removing labels, notes, readings, brace annotations and anchors, is in a passage's `text` or `edition_footnotes`. A live run on 11 Dec 2026 produced 10,236 passages (9,665 numbered, 571 unnumbered) from 10,826 of the file's 10,828 IDs, grouped into 120 chapter documents. All 8 sthānas are covered.

- **Edition and attribution** are read from the TEI header for every source, not typed in. `source.edition` is the first `sourceDesc/bibl`; for Caraka: editor Yādavaśarman Trivikramātmaja Ācārya, publisher "Śa. He. Gurjara at the Āyurvidyā Mudraṇālaya", place Puṇyapattane, date 1981, with the note "3rd. ed. Nirnaya Sagar Press, Bombay, 1941, 4th. ed. Munshiram Manoharlal, New Delhi, 1981." `source.responsibilities` lists each `respStmt`. `source.attribution_statement` joins them with the licence: "Creation of machine-readable version: Tsutomu Yamashita, Yasutaka Muroya, Yukio Yamanaka, Madhu K. P.; TEI encoding: Dominik Wujastyk; distributed by SARIT; Creative Commons Attribution-ShareAlike 3.0 Unported".

Caraka records carry `evidence_category: classical_tradition`, like the other classical sources. They are not merged into the modern index.

## Public export

`--public-export-dir DIR` writes a public subset next to the full internal output. Only that directory may be shared or uploaded, for example to a Hugging Face dataset. There is no classical upload command; `build_index.py --push-to-hub` uploads only the modern index.

- Only sources whose registry `licence_lane` is `status: cleared` with `redistribution_allowed: true` are included. Today that is Caraka alone. The 11 Suśruta files and Aṣṭāṅgahṛdaya are `review`: they stay in the local index and are never exported (audit A-13).
- `edition_footnotes`, `variant_readings` and `edition_page_references` are removed until the owner has reviewed their licence.
- Passages whose text is a printed-edition footnote (`Ca.1.27.277`) or may contain one (`edition_footnote_unresolved`, 16 passages) are left out.
- `public_manifest.json` records the policy, the counts excluded per reason and per source, and each included source's licence, review, attribution and edition.

Live run, 11 Dec 2026: 25,434 internal passages from 13 accepted sources (Caraka 10,236; Aṣṭāṅgahṛdaya 7,726; Suśruta 7,472). The public export has 10,219 Caraka passages in 120 documents.

## Run locally or on Kaggle

No dependency beyond the existing `requests` requirement is added.

```bash
cd /kaggle/working/yurparam-site/rag
python -m pip install -r requirements.txt

# All configured classical sources. Existing raw checkpoints are reused.
python classical_ingest.py \
  --output-dir /kaggle/working/classical_library \
  --write-documents

# Deliberately refetch moving branch URLs.
python classical_ingest.py \
  --output-dir /kaggle/working/classical_library \
  --refresh \
  --timeout 60 \
  --retries 4 \
  --backoff 1.5 \
  --log-level INFO \
  --write-documents
```

Use a copied, reviewed registry when experimenting:

```bash
python classical_ingest.py \
  --sources-manifest /kaggle/working/classical_sources.json \
  --output-dir /kaggle/working/classical_library
```

A normal rerun works offline when all XML files and metadata sidecars already exist under `OUTPUT/raw/`. `--refresh` requires network access and atomically replaces each successful raw checkpoint.

## Output files

All generated files are written atomically.

- `raw/<source_id>.xml`: checkpointed upstream TEI bytes.
- `raw/<source_id>.metadata.json`: URL, SHA-256, and original `fetched_at` for cache integrity.
- `classical_passages.jsonl`: one record per verse or passage.
- `classical_documents.jsonl`: optional chapter-grouped retrieval documents created by `--write-documents`.
- `classical_manifest.json`: schema version, build timestamps, registry digest, accepted/rejected source counts, passage counts, exact license text, source SHA-256 values, and output names.

### Passage schema

Important fields in each `classical_passages.jsonl` row are:

```json
{
  "schema_version": "1.1",
  "passage_id": "classical_<deterministic hash>",
  "corpus_type": "classical_ayurveda",
  "evidence_category": "classical_tradition",
  "work": "Suśrutasaṃhitā",
  "sthana": {"number": "1", "name": "Sūtrasthāna", "headings": []},
  "adhyaya": {"number": "1", "name": null, "headings": ["[Adhyāya 1]"]},
  "internal_reference": "SS.1.1.1",
  "canonical_reference": "SS.1.1.1",
  "reference_kind": "verse",
  "reference_uncertain": false,
  "citable_as_verse": true,
  "uncertainty_reasons": [],
  "display_reference": {"label": "Su. Sū. 1.1", "source_label": "Saktumiva 2 SS.1.1.1", "text_en": "…", "text_hi": "…", "template": "verse"},
  "xml_id": "SS.1.1.1",
  "line_ids": [],
  "text": "…",
  "language": "sa-Latn-t-sa-Deva",
  "edition_status": "provisional",
  "source": {
    "source_id": "…",
    "url": "…",
    "repository": "…",
    "ref": "main",
    "file_path": "…",
    "sha256": "…",
    "fetched_at": "…",
    "attribution": "…",
    "tei_header_credit": {},
    "license": {
      "license_id": "CC-BY-SA-3.0",
      "license_name": "…",
      "matched_phrase": "…",
      "availability_text": "…",
      "availability_status": "restricted"
    }
  }
}
```

Aṣṭāṅgahṛdaya records additionally expose `part` and `chapter`, and put original line IDs in `line_ids`.

### Retrieval-document helper

`passages_to_retrieval_documents()` and `write_retrieval_documents()` group records by work + sthāna + adhyāya. Each document contains citation-prefixed text and a `references` array with every included passage ID, canonical reference, XML ID, and line ID list. This is the intended boundary for a later merge into the hybrid RAG index: retrieval can operate at chapter scope without losing verse-level citations.

## Operational cautions

- The upstream branch refs are moving. Use `--refresh` only when intentionally updating the corpus, then review changed SHA-256 values and passage counts.
- Keep `classical_manifest.json`, `classical_passages.jsonl`, and `raw/` as one release.
- A cached file whose sidecar URL or SHA-256 does not match is rejected rather than silently reused.
- XML parsing and licensing success establish machine-readable provenance and reuse terms. They do not establish textual, philological, historical, or medical correctness.
- This corpus supports research and citation. It must not be used by itself to diagnose, prescribe, or infer clinical efficacy.
