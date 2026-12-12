# Ayurveda literature RAG index

A small, framework-free pipeline that builds a Kaggle-ready hybrid retrieval index from the **Europe PMC REST API plus explicitly reviewed pinned sources**. It combines normalized multilingual E5 embeddings in FAISS with SQLite FTS5 lexical search, then fuses ranks with reciprocal rank fusion (RRF).

The pipeline is intended for literature-grounded educational answers. It is not a medical device and must not be used to diagnose, prescribe, or choose dosage.

## Corpus and licensing policy

The default Europe PMC query is:

```text
TITLE_ABS:(Ayurveda OR Ayurvedic OR Panchakarma OR Rasayana OR Prakriti)
```

You can replace it with `--query`. Search results use cursor pagination, retry transient failures with backoff, send a descriptive User-Agent, and checkpoint to `corpus.jsonl` plus `checkpoint.json`.

**Full text needs OA, a PMCID, and a commercially reusable licence.** `build_index.py` indexes Europe PMC `fullTextXML` only when the record is open access, has a PMCID, and its licence (Europe PMC `license` field plus the JATS `<license>` element) is CC0, CC BY, or CC BY-SA with no non-commercial or no-derivatives terms. A record already marked NC/ND is not downloaded. When the JATS licence turns out to be NC/ND or unrecognisable, the body is discarded and the abstract metadata is indexed instead. In a 20-record live sample of OA Ayurveda papers on 11 Dec 2026, 8 were CC BY (full text) and 12 were CC BY-NC or CC BY-NC-ND (abstract only). Publisher PDFs are never downloaded or scraped. Abstract metadata has its own copyright; review it before redistributing an index.

Stored paper metadata includes source URL, PMID, PMCID, DOI, title, journal, year, author string, OA flag, citation count, publication type, extracted licence text, `reuse_license` (canonical ID or null), `retrieved_at`, `source_version` where the upstream is versioned, pinned/trusted status, and whether content came from abstract metadata or OA full text.

Identical chunk text from different papers is embedded once. The other papers are stored in `chunk_aliases` and returned in each hit's `also_in` list, so every paper stays citable.

Index schema is `1.1`. The retriever refuses older indexes, and resuming a `1.0` checkpoint requires `--fresh` because that corpus predates the licence gate.

### Pinned official model paper

`pinned_sources.json` stores only the arXiv ID (`2511.02374`), the pinned version (`v2`), and the reviewed role of the official AyurParam paper. At build time the pipeline fetches title, authors and dates from the arXiv API for that exact version, the licence from arXiv OAI-PMH, and the text from `https://arxiv.org/html/2511.02374v2`, then records `source_version` and `retrieved_at`. Bibliography and author-detail material are removed. When the HTML has no abstract element, as with v2, the API abstract for the same version is used. There is no local fallback text: if any request fails, the version does not match, or the licence is not reusable, the build stops. Bump `arxiv_version` deliberately to index a newer version. Questions about AyurParam's identity, architecture, training, benchmark, or limitations force this trusted paper above ordinary search results. Disable this only for controlled experiments with `--no-pinned-sources`.

JATS is parsed with Python's standard-library XML parser. Abstract/body text excludes references, acknowledgments, tables, supplementary material, and author/contact blocks. Whitespace is normalized.

## Files

- `build_index.py`: fetch, checkpoint, parse, chunk, embed, and build all artifacts.
- `retriever.py`: dense + FTS5 hybrid retrieval and CLI search.
- `prompting.py`: grounded Hindi/English prompt builder with numbered citations and medical safety boundaries.
- `pinned_sources.json`: reviewed trusted sources that must always be indexed (currently the official AyurParam paper).
- `classical_sources.json`: reviewed Suśruta Saktumiva 2 and SARIT Aṣṭāṅgahṛdaya TEI registry plus license allowlist.
- `classical_ingest.py`: license-gated TEI downloader, parser, checkpoint manager, and retrieval-document helper.
- `CLASSICAL_LIBRARY.md`: classical source scope, provenance, output schema, licensing, and Kaggle instructions.
- `kaggle_quickstart.md`: notebook-oriented commands and code cells.
- `requirements.txt`: direct runtime dependencies; no LangChain or other orchestration framework.

## Classical library ingestion

The classical pipeline is separate from the current Europe PMC index. It ingests only the 11 requested Saktumiva 2 provisional `_new.xml` files and SARIT's Aṣṭāṅgahṛdaya TEI; it does not use Saktumiva 1, alignment files, or Wisdomlib. Every individual XML file must contain an allowlisted reusable license in its own `teiHeader/availability`, otherwise that source is rejected and the command fails. Exact license text, attribution, URL, repository/ref/path, SHA-256, and fetch time are retained.

```bash
cd /kaggle/working/yurparam-site/rag
python classical_ingest.py \
  --output-dir /kaggle/working/classical_library \
  --write-documents
```

Downloads checkpoint under `classical_library/raw/` and are reused without network access unless `--refresh` is supplied. The command writes verse-level `classical_passages.jsonl`, `classical_manifest.json`, and optionally chapter-grouped `classical_documents.jsonl` with a complete passage-reference list. Suśruta records remain `provisional` unless the TEI itself explicitly supplies a stronger status. Classical statements are labeled separately from modern scientific evidence. See [`CLASSICAL_LIBRARY.md`](CLASSICAL_LIBRARY.md) for the schema, license policy, source limits, and more Kaggle examples.

## Build strategy

Start with a **500-paper pilot**. Verify retrieval quality, memory, runtime, corpus composition, and licenses before attempting the **full approximately 8k-paper corpus**. The exact result count changes as Europe PMC is updated.

Use a separate Kaggle session for indexing, or unload AyurParam and clear accelerator memory first. AyurParam and the embedding model both consume memory. Building and generation in the same constrained session can cause out-of-memory failures.

```bash
cd /kaggle/working/yurparam-site/rag
python -m pip install -r requirements.txt

# Pilot
python build_index.py --max-papers 500 --output-dir /kaggle/working/ayurveda_index

# Resume the same checkpoint toward the larger corpus. Do not use --fresh.
python build_index.py --max-papers 8000 --output-dir /kaggle/working/ayurveda_index
```

The second command resumes cursor pagination when the query and output directory match. `--fresh` deliberately discards only `corpus.jsonl` and `checkpoint.json` before refetching. Use a new output directory or `--fresh` when changing the query.

Useful build options:

```bash
python build_index.py --help
python build_index.py \
  --query 'TITLE_ABS:(Ayurveda OR Ayurvedic)' \
  --max-papers 500 \
  --page-size 100 \
  --batch-size 64 \
  --timeout 45 \
  --output-dir /kaggle/working/ayurveda_index
```

Chunks target 220 words with 40-word overlap and stay within source sections. Tiny and exact duplicate chunks are dropped. IDs and dense row ordering are deterministic. Passage embeddings use `passage: `, query embeddings use `query: `, vectors are normalized, and the FAISS index uses inner product. The model dimension is read dynamically from `intfloat/multilingual-e5-small` rather than hardcoded.

## Output artifacts

The output directory contains:

- `corpus.jsonl`: normalized paper content and metadata; also enables resume/rebuild.
- `checkpoint.json`: query, next cursor, count, completion state, and update time.
- `metadata.sqlite3`: normal paper/chunk tables plus an FTS5 index.
- `index.faiss`: `IndexFlatIP` dense vectors.
- `chunk_ids.npy`: dense row-to-SQLite chunk ID map.
- `manifest.json`: query, model, dynamic dimension, counts, timestamps, chunk settings, and schema version.

Do not separate `index.faiss`, `chunk_ids.npy`, and `metadata.sqlite3`; they form one versioned index.

## Search

```bash
python retriever.py \
  --index-dir /kaggle/working/ayurveda_index \
  --top-k 8 \
  --candidates 50 \
  --max-chunks-per-paper 2 \
  'What clinical evidence exists for Panchakarma?'
```

Python usage:

```python
from retriever import HybridRetriever
from prompting import build_grounded_prompt

with HybridRetriever('/kaggle/working/ayurveda_index') as retriever:
    hits = retriever.search(
        'प्रकृति और metabolic risk पर क्या evidence है?',
        top_k=8,
        candidates=50,
        max_chunks_per_paper=2,
    )

prompt, citations = build_grounded_prompt(
    'प्रकृति और metabolic risk पर क्या evidence है?',
    hits,
    context_char_budget=12_000,
)
```

The retriever returns structured dictionaries with RRF score, section, snippet, source URL, IDs, bibliographic metadata, OA status, license, pinned/trusted status, and content source. FTS input is reduced to quoted word tokens so user-supplied FTS operators cannot alter the query. Model-self queries such as `AyurParam क्या है?` or `Who are you?` explicitly prioritize the pinned official paper rather than relying on an accidental vector match.

## Unified index (classical + modern, M1)

`unified_index.py` builds both collections and one `manifest.json` with a single command, and refuses to load an index that does not match `index_config.json`.

```bash
# Everything from scratch: classical TEI ingestion + a 500-paper Europe PMC pilot
python unified_index.py build --output-dir /kaggle/working/anvesha_index \
  --work-dir /kaggle/working/anvesha_inputs --run-classical-ingest --fetch-europe-pmc 500

# Reuse a Kaggle-built modern index (build_index.py output) without re-embedding
python unified_index.py build --output-dir OUT --classical-passages classical_output/classical_passages.jsonl \
  --modern-kaggle /kaggle/working/ayurveda_index

python unified_index.py check --index-dir OUT                         # exit 1 on any mismatch
python unified_index.py search --index-dir OUT "ashwagandha sleep"   # each collection separately
```

Layout: `OUT/manifest.json` and `OUT/collections/{classical,modern}/` holding `chunks.jsonl`, `lexical.sqlite3` and, when dense search is configured, `dense.faiss` with `dense_ids.npy`. `lexical.sqlite3` has an FTS5 word table and an FTS5 `trigram` table over folded text. Folding removes Latin diacritics only, so `jivitamanv` finds `jīvitamanvicchan`; Devanagari is left unchanged.

- **Config values, not code constants:** embedding provider, model ID, dimension, prefixes and normalisation; tokenizers; reranker; modern chunking; RRF settings. Set `embedding.provider` to `none` for a lexical-only index that needs no model.
- **Startup check (`open_unified_index`):** refuses to load and lists every problem when any of these differ from config: index format, schema, embedding settings, tokenizers, a required collection, dense presence, file checksums, lexical row counts, or FAISS rows and dimension.
- **Kaggle reuse:** the Kaggle manifest must name the configured model, dimension and chunking. Its chunk IDs must equal those rebuilt from its `corpus.jsonl` plus `pinned_papers.jsonl`; vectors are then re-ordered, not re-computed.
- **Licence lane:** classical chunks keep their registry lane; `pending` and `blocked` are refused. A modern chunk is `cleared` only for licence-gated OA full text and the CC BY arXiv paper; abstract metadata is `review`, for the local index only. The manifest sets `public_export_allowed` only when every chunk is redistributable.
- **Scores:** reciprocal-rank fusion of words + n-grams + dense **within one collection**. Each hit carries `score_scope` (`classical-rrf` or `modern-rrf`). Never compare scores across collections. No reranker is configured yet (`reranker.provider: none`).

## Optional Hugging Face dataset upload

The default dataset repository is `ashutoshshrimishra/Anvesha`:

```bash
python build_index.py \
  --max-papers 500 \
  --output-dir /kaggle/working/ayurveda_index \
  --push-to-hub \
  --repo-id ashutoshshrimishra/Anvesha
```

The token is read only from the `HF_TOKEN` environment variable and is never printed. In Kaggle, put it in **Kaggle Secrets**, retrieve it at runtime, and assign it to `os.environ`. The token must have **WRITE** permission for the target dataset. A READ token cannot upload. Never hardcode or commit a token. See `kaggle_quickstart.md` for the exact secret-loading cell.

## Operational notes

- Europe PMC availability and rate limits can change. Keep the default polite User-Agent or pass an equally descriptive `--user-agent`.
- The build logs full-text failures and falls back to abstracts instead of aborting the corpus.
- FTS5 must be enabled in the Python SQLite build. Kaggle's standard Python image normally includes it.
- `IndexFlatIP` is exact and simple, but memory and query cost grow linearly. It is appropriate for this corpus size.
- `manifest.json` should be used to pin an index release. Rebuilding from an evolving API may change corpus contents even with deterministic chunking.
