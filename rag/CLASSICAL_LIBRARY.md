# Classical Ayurveda library ingestion

`classical_ingest.py` creates a citation-preserving, license-gated JSONL corpus from selected TEI XML files. This is the first classical-library component for the AyurParam RAG track. It does not merge the records into the current Europe PMC index yet.

## Approved source scope

The registry in `classical_sources.json` contains only:

- 11 latest `_new.xml` provisional-edition files from `sushrutaproject1/Sushrutasamhita_Saktumiva2` on `main`;
- SARIT's `astangahrdayasamhita.xml` on `master`;
- SARIT's `carakasamhita.xml` on `master` (added 11 Dec 2026 after the owner's licence sign-off; see [`docs/CHARAKA_SOURCES.md`](../docs/CHARAKA_SOURCES.md)).

Saktumiva 1, 10k alignment files, manuscript transcription files, and other repository content are intentionally excluded. Aṣṭāṅgahṛdaya and Carakasaṃhitā come from SARIT, not Wisdomlib or other viewer sites. No other Caraka source is ingested: GRETIL and Āyurjñānam are NC-licensed, DCS was dropped by the owner, and the AIKosh PDFs are on hold.

Raw branch URLs select the latest file at ingestion time. Every accepted payload is therefore pinned in the generated metadata by its source URL, repository and ref, file path, fetch timestamp, and SHA-256 digest. Keep a released `raw/` directory and `classical_manifest.json` together when exact reproducibility matters.

## Licensing gate

Neither upstream repository has a top-level license that can authorize the complete corpus. The ingester therefore checks every TEI document independently:

1. It requires a `teiHeader`.
2. It extracts the document's own `availability` text.
3. It accepts the file only when that text contains a phrase from the explicit `license_allowlist` in `classical_sources.json`.
4. It stores the full normalized availability text, matched phrase, canonical license ID, and attribution in passage and build metadata.
5. A missing or unrecognized license rejects that source. The source contributes no passages, appears under `rejected_sources`, and makes the command return a non-zero status.

The initial allowlist covers Public Domain, CC BY 4.0, and CC BY-SA 3.0/4.0. Adding a source under another license requires an explicit, reviewed allowlist entry. A registry claim alone never bypasses the TEI-header check.

Non-commercial or no-derivatives terms reject a file even when an allowlisted phrase is also present. The check covers the availability text and attribute values such as `ref/@target`. The TEI `availability/@status` value is stored as `availability_status`. All 13 current files say `restricted` while their text grants CC BY-SA 3.0; that combination needs human licence review before redistribution and does not by itself reject a file. A registry entry may record such a review in `license_review` (decision, reviewer, date, note); it is copied into every passage's `source.license_review`. The Caraka entry carries the owner's acceptance. A review never bypasses the TEI-header check.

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

### Aṣṭāṅgahṛdayasaṃhitā

Each `<lg type="stanza">` becomes one passage. Child `<l xml:id="Ah...">` lines are combined after removing embedded labels and notes, including variant notes. The canonical stanza reference removes only the final line letter, for example `Ah.1.1.001a` and `Ah.1.1.001c` become `Ah.1.1.001`. Original line IDs remain in `line_ids`. Part and chapter numbers, names, and source headings are retained; they are also mapped to the common `sthana` and `adhyaya` fields used for grouping.

Passage IDs are deterministic hashes of source ID plus canonical reference. Only byte-for-byte-equivalent generated records with the same deterministic ID are removed. Equal Sanskrit text at different references or in different sources remains separate; textual variants are never merged.

### Carakasaṃhitā

SARIT's file is a root-text transcription of the Yādavaśarman Trivikramātmaja Ācārya (Trikamji) edition. Structure: `div` level1 = sthāna, level2 = adhyāya, level3 = pāda (Cikitsā 1 and 2 only). Text sits in `<lg>/<l>` verses and `<p>` prose. Every ID is also printed in a `<label>`, which is removed from the text.

- **References.** `canonical_reference` keeps SARIT's scheme, `Ca.<sthāna>.<adhyāya>[.<pāda>].<verse>`, for example `Ca.1.1.3` or `Ca.6.1.2.1`. Half-verse IDs (`ab`, `cd`, `ef`) of one verse become one passage; the original IDs stay in `line_ids`. Single-letter suffixes (`Ca.5.1.9a`, `…9b`) are separate paragraphs and keep their own references. Part IDs such as `Ca.1.18.7-2` are kept.
- **Unnumbered text is never merged into a numbered verse.** In the edition many verses and prose lines carry no number. A line without an ID inside the same `<lg>` as a numbered line belongs to that verse. Any other unnumbered `<lg>`, or run of `<p>`, becomes its own passage `<previous reference>+<n>` (for example `Ca.1.4.7+1`) with `numbered: false` and `follows_reference`.
- **ID defects** are repaired only when the file itself shows the right value, and each repair is logged in `id_corrections`. Surrounding whitespace is removed (`Ca.4.1.156 `). `Ca.2.7.71` is rebuilt from its visible label `Ca.2.7.7,(1)` as `Ca.2.7.7.1`. `Ca.1.18.7.-1` becomes `Ca.1.18.7-1` like its siblings. An ID that does not name a verse inside its own division (`Ca.2.7-1` in Nidāna 6, `Ca.6.12-103`) is not invented into a reference: it is listed in `rejected_xml_ids` and its text is kept as an unnumbered passage. A repeated ID or reference rejects the whole file.
- **Verse groups without IDs.** The file has 146 `<lg>` without any ID. 139 stand alone and each becomes its own unnumbered passage. The other 7 sit inside a numbered `<p>` (`Ca.2.7.19` "bhavanti cātra--- <lg>…") and stay part of that numbered passage.
- **Variant readings** are removed from the text and kept in `variant_readings`. That covers the 200 untyped `<note>` elements, 11 inline brace annotations written as plain text (`…okasātmyaṃ{ṅ.okasātmyaṃ}`, recorded as `type: inline_brace` with the siglum letter; the header does not explain the sigla), and the single `<app>`, where the `<lem>` reading stays in the text and the `<rdg>` (with its witness) is recorded. Each record has the line ID and the following words of text, to locate it. Variants are never merged into the text.
- **Edition footnotes.** The TEI header says `&` marks a footnote anchor of the printed edition, with the footnote text nearby. Bare `&` anchors are removed. Text inside a contained `(&…)` span goes to `edition_footnotes`, not the main text. When a span crosses passage boundaries (Cikitsā 15.22–35 and 30.219–220), the text is kept and `edition_footnote_unresolved: true` marks it for checking against the printed edition. A numbered verse that lies wholly inside a span (`Ca.1.27.277`) keeps its text with `text_is_edition_footnote: true`.
- **Other markup is kept verbatim.** The header documents `+` as the marker for undone sandhi or reversed avagraha (`dhīmatā+ātmasukhārthinā`, 251 times). Undocumented signs are left as they are: `` ` `` (231), `*` (149), `^` (4), and one parallel reference `(=Sū.sū.45.142cd)`. They are not edited out because their meaning is not stated in the file.
- **Labels.** A visible `<label>` that disagrees with its `xml:id` in any way other than the sub-number form is logged in `id_corrections` as "visible label differs from xml:id; xml:id kept". The live file has none.
- **Names** come only from the file: sthāna names from `<head>`, adhyāya and pāda names from the `… nāma …` colophon in `<trailer>`. Where sandhi fuses the name with `nāma` (for example `…nāmāṣṭamo`), `name` is null and the full `colophon` is kept rather than a guessed split.
- Chapter documents mark such text in their citations: `[Ca.1.27.277; printed-edition footnote]` and `[Ca.1.4.7+1; unnumbered in the edition]`, and each `references` entry carries `numbered` and `text_is_edition_footnote`.
- Output keeps e-text order in `sequence`. A check on the live file confirms exact letter conservation: every letter in the `<l>`/`<p>` text, after removing labels, notes, readings, brace annotations and anchors, is in a passage's `text` or `edition_footnotes`. A live run on 11 Dec 2026 produced 10,236 passages (9,665 numbered, 571 unnumbered) from 10,826 of the file's 10,828 IDs, grouped into 120 chapter documents. All 8 sthānas are covered.

Caraka records carry `evidence_category: classical_tradition`, like the other classical sources. They are not merged into the modern index.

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
  "schema_version": "1.0",
  "passage_id": "classical_<deterministic hash>",
  "corpus_type": "classical_ayurveda",
  "evidence_category": "classical_tradition",
  "work": "Suśrutasaṃhitā",
  "sthana": {"number": "1", "name": "Sūtrasthāna", "headings": []},
  "adhyaya": {"number": "1", "name": null, "headings": ["[Adhyāya 1]"]},
  "canonical_reference": "SS.1.1.1",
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
