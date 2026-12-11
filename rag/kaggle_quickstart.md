# Kaggle quickstart

Run indexing in a **separate Kaggle session**, or unload AyurParam and clear CPU/GPU memory first. AyurParam and `intfloat/multilingual-e5-small` both use memory. A separate session is the safer choice.

Build a **500-paper pilot first**. Inspect search quality, runtime, and licenses before resuming toward the **full approximately 8k papers**. Europe PMC's live result count can vary.

Full text is indexed only for records marked OA with a PMCID **and** a CC0, CC BY or CC BY-SA licence without NC/ND terms. Other papers use abstract metadata. The code does not scrape publisher PDFs. The official AyurParam paper (arXiv:2511.02374, pinned to v2) is fetched from arXiv as a trusted source, with its metadata, licence and `retrieved_at`, so model-identity answers are grounded in its own documentation. The build needs network access to arXiv for this; it stops rather than inventing text.

Indexes are schema `1.1`. A checkpoint from an earlier build must be rebuilt with `--fresh`.

## 0. Run the tests (optional, CPU only)

```python
!python -m pip install -q -r requirements-dev.txt
!python -m pytest tests -q
```

## 1. Make the code available

Add the repository as a Kaggle input or clone it into `/kaggle/working` if internet access is enabled. Then change into the RAG folder:

```python
%cd /kaggle/working/yurparam-site/rag
```

## 2. Install dependencies

```python
!python -m pip install -q -r requirements.txt
```

Restart the notebook kernel only if Kaggle reports that a loaded package needs it.

## 3. Load `HF_TOKEN` safely, only if uploading

Create a Kaggle Secret named `HF_TOKEN`. It must be a Hugging Face token with **WRITE** access to the destination dataset. A READ token cannot upload. Never paste the token into a notebook cell, output, file, or Git commit.

```python
import os
from kaggle_secrets import UserSecretsClient

# Skip this entire cell when you do not plan to upload.
os.environ["HF_TOKEN"] = UserSecretsClient().get_secret("HF_TOKEN")
```

The scripts read the token only from the environment and never print it.

## 4. Build the 500-paper pilot

```python
!python build_index.py \
    --max-papers 500 \
    --batch-size 64 \
    --output-dir /kaggle/working/ayurveda_index
```

Default query:

```text
TITLE_ABS:(Ayurveda OR Ayurvedic OR Panchakarma OR Rasayana OR Prakriti)
```

To use another Europe PMC query, add `--query 'YOUR QUERY'`. Use a different output directory when changing the query, or pass `--fresh` to discard the existing corpus checkpoint.

## 5. Test hybrid search

```python
!python retriever.py \
    --index-dir /kaggle/working/ayurveda_index \
    --top-k 8 \
    --candidates 50 \
    --max-chunks-per-paper 2 \
    "What human clinical evidence exists for Panchakarma?"
```

Or use Python:

```python
import sys
sys.path.insert(0, "/kaggle/working/yurparam-site/rag")

from retriever import HybridRetriever
from prompting import build_grounded_prompt

question = "रसायन पर उपलब्ध clinical evidence कितना मजबूत है?"
with HybridRetriever("/kaggle/working/ayurveda_index") as retriever:
    hits = retriever.search(question, top_k=8, candidates=50, max_chunks_per_paper=2)

prompt, citations = build_grounded_prompt(
    question,
    hits,
    context_char_budget=12_000,
)
print(prompt[:3000])
print(citations)
```

## 6. Resume toward the full corpus

After validating the pilot, rerun against the same output directory with a larger limit. Do **not** pass `--fresh`; the builder uses `checkpoint.json` and `corpus.jsonl` to resume cursor pagination.

```python
!python build_index.py \
    --max-papers 8000 \
    --batch-size 64 \
    --output-dir /kaggle/working/ayurveda_index
```

If accelerator memory is tight, reduce `--batch-size` to 32 or 16. The exact full-corpus size depends on Europe PMC at build time.

## 7. Optional upload to Hugging Face

The command uploads the entire output folder as a dataset. The default repository ID is `ashutoshshrimishra/Anvesha`.

```python
!python build_index.py \
    --max-papers 8000 \
    --batch-size 64 \
    --output-dir /kaggle/working/ayurveda_index \
    --push-to-hub \
    --repo-id ashutoshshrimishra/Anvesha
```

You can also upload the completed folder without downloading more records by rerunning with the same `--max-papers`, output directory, query, and `--push-to-hub`. The script rebuilds deterministic local indexes from the checkpointed corpus, then uploads them.

## Expected artifacts

```text
/kaggle/working/ayurveda_index/
├── checkpoint.json
├── chunk_ids.npy
├── corpus.jsonl
├── index.faiss
├── manifest.json
└── metadata.sqlite3
```

Keep the FAISS index, NumPy ID map, SQLite database, and manifest together. Review `manifest.json` counts and sampled citations before using an index release.
