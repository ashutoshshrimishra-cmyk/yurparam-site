#!/usr/bin/env python3
"""Create or update the PRIVATE research API Space (Docker, CPU basic, no GPU quota).

Uploads rag_space/ plus the rag/ modules and configs it needs; nothing else (no index, no
data). Sets the Space secret HF_TOKEN (read access to the private index dataset), asked
with getpass and never printed. From the repo root, logged in as the Space owner:

    hf auth login && hf auth whoami        # ashutoshshrimishra
    python3 tools/deploy_rag_space.py

The Space URL is printed at the end; set it on Vercel as AYURPARAM_RAG_API_URL.
"""

from __future__ import annotations

import argparse
import getpass
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPACE = "ashutoshshrimishra/ayurparam-rag-api"
RAG_FILES = [
    "agents.py", "answer_guards.py", "build_index.py", "concept_mapping.py", "evidence_tiers.py", "gap_engine.py", "study_extraction.py", "citations.py", "claim_check.py", "classical_ingest.py", "evidence.py", "generator.py",
    "lexicon.py", "query_rules.py", "research_api.py", "research_prompt.py", "retriever.py", "text_normalize.py",
    "unified_index.py", "nli_support.py", "literature_vocab.py", "literature_sources.py", "literature_search.py", "research_gaps.py",
    "literature_config.json", "literature_concepts.json",
    "classical_display.json", "classical_sources.json", "evidence_config.json", "generator_config.json", "index_config.json", "index_config.bge-m3.json",
    "gap_engine_config.json", "study_extraction_config.json", "lexicon_sources.json", "query_config.json", "research_api_config.json", "source_candidates.json", "pinned_sources.json",
]


def stage(target: Path) -> None:
    shutil.copytree(ROOT / "rag_space", target, dirs_exist_ok=True)
    (target / "rag").mkdir(exist_ok=True)
    for name in RAG_FILES:
        source = ROOT / "rag" / name
        if source.exists():
            shutil.copy2(source, target / "rag" / name)
    i18n = ROOT / "rag" / "i18n"
    if i18n.exists():
        shutil.copytree(i18n, target / "rag" / "i18n", dirs_exist_ok=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--space", default=SPACE)
    parser.add_argument("--skip-secret", action="store_true", help="keep the existing HF_TOKEN secret")
    args = parser.parse_args(argv)

    from huggingface_hub import HfApi

    api = HfApi()
    user = api.whoami()["name"]
    if user != args.space.split("/")[0]:
        print(f"logged in as {user!r}; log in as {args.space.split('/')[0]!r} first (hf auth login)")
        return 1
    api.create_repo(args.space, repo_type="space", space_sdk="docker", space_hardware="cpu-basic", private=True, exist_ok=True)
    if not api.space_info(args.space).private:
        print(f"{args.space} is public; refusing to deploy. Make it private on the website first.")
        return 1
    if not args.skip_secret:
        token = getpass.getpass("READ token for the private index dataset (hidden): ").strip()
        if not token:
            print("no token entered; stopping")
            return 1
        api.add_space_secret(args.space, "HF_TOKEN", token)
    with tempfile.TemporaryDirectory() as tmp:
        stage(Path(tmp))
        api.upload_folder(repo_id=args.space, repo_type="space", folder_path=tmp, commit_message="deploy research API")
    host = args.space.replace("/", "-").replace("_", "-").lower()
    print(f"Space page: https://huggingface.co/spaces/{args.space}")
    print(f"API base URL (AYURPARAM_RAG_API_URL): https://{host}.hf.space")
    return 0


if __name__ == "__main__":
    sys.exit(main())
