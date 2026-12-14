"""Generated corpora contain third-party licensed text and must stay out of git."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]

IGNORED = [
    "classical_output/raw/sushruta.xml",
    "rag/classical_output/classical_passages.jsonl",
    "classical_library/raw/sarit.xml",
    "index_output/corpus.jsonl",
    "rag/index_output/index.faiss",
    "ayurveda_index/metadata.sqlite3",
    "rag/.pytest_cache/v/cache/lastfailed",
    "doctor_review/round1.csv",
    "docs/doctor_keywords.csv",
    "doctor_keywords_2026.csv",
    "data_v2/train.jsonl",
    "training/research_v3_run_smoke/checkpoint-2/adapter_model.safetensors",
    "caraka_pilot/out/verse_table.jsonl",
    "verse_review/log.jsonl",
    "rag/verse_review_su1_sample20.csv",
    "out/verse_table.jsonl",
]
TRACKED = [
    "rag/build_index.py",
    "rag/classical_sources.json",
    "rag/pinned_sources.json",
    "rag/tests/test_gitignore.py",
    "docs/AUDIT_REPORT.md",
    "docs/doctor_keyword_review_template.csv",
    "training/research_v3_colab.py",
    "rag/caraka_verse_table.py",
    "rag/verse_review.py",
    "rag/tests/test_caraka_pilot.py",
    "docs/CLASSICAL_SOURCES.md",
]


def check_ignore(paths):
    if shutil.which("git") is None or not (REPO / ".git").exists():
        pytest.skip("git checkout not available")
    result = subprocess.run(
        ["git", "check-ignore", "--no-index", "--stdin"],
        cwd=REPO,
        input="\n".join(paths),
        capture_output=True,
        text=True,
        check=False,
    )
    return set(result.stdout.split())


def test_generated_artifacts_are_ignored():
    assert check_ignore(IGNORED) == set(IGNORED)


def test_source_files_are_not_ignored():
    assert check_ignore(TRACKED) == set()


SANDBOX_ARTIFACTS = [
    "m1_index/manifest.json",
    "m1_index/collections/classical/dense.faiss",
    "m1_index_parts/m1_index.tar.gz.part00",
    "m1_work/europe_pmc/corpus.jsonl",
    "m1_work/classical/raw/sarit_carakasamhita.xml",
    ".hf_cache/hub/models--intfloat--multilingual-e5-small/config.json",
    ".venv-rag/bin/python",
    ".kiro/sessions/x/messages.jsonl",
    "lexsrc/herb.json",
    "space_test/answers_run1.json",
    "api_sample.json",
    "space_sample_brahma.json",
    "eval_private/gold_questions.jsonl",
    "rag/gold_questions_real.jsonl",
    "docs/expert_review_filled_round1.csv",
    "aacharya/brain/data/kosha/siddhanta_kosha.json",
    "concept_mappings/log.jsonl",
    "docs/concept_mapping_review_round1.csv",
]


def test_sandbox_artifacts_and_private_eval_files_are_ignored():
    assert check_ignore(SANDBOX_ARTIFACTS) == set(SANDBOX_ARTIFACTS)

