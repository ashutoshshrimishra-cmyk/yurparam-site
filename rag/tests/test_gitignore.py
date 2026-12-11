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
]
TRACKED = [
    "rag/build_index.py",
    "rag/classical_sources.json",
    "rag/pinned_sources.json",
    "rag/tests/test_gitignore.py",
    "docs/AUDIT_REPORT.md",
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
