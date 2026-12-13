#!/usr/bin/env python3
"""Upload a unified index folder to the PRIVATE dataset ashutoshshrimishra/ayurparam-rag-index.

Owner approval (13 Dec 2026): private dataset only, no public sharing. The script refuses
to upload if the dataset exists and is public, and it never changes visibility.

Login first with the account that owns the dataset (browser login, no token pasted):
    hf auth login            # choose "Log in with your browser", account ashutoshshrimishra
    hf auth whoami           # must print ashutoshshrimishra

Then, from the repo root:
    python3 tools/upload_rag_index.py --index-dir m1_index

The index is checked first (manifest present, every file listed in the manifest present
with the right SHA-256) so a half-built index is never uploaded.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

REPO = "ashutoshshrimishra/ayurparam-rag-index"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def check_index(index_dir: Path) -> dict:
    manifest = json.loads((index_dir / "manifest.json").read_text(encoding="utf-8"))
    problems = []
    for name, info in manifest.get("collections", {}).items():
        for relative, expected in (info.get("files") or {}).items():
            path = index_dir / "collections" / name / relative
            want = expected.get("sha256") if isinstance(expected, dict) else expected
            if not path.exists():
                problems.append(f"missing {path}")
            elif want and sha256(path) != want:
                problems.append(f"checksum mismatch {path}")
    if problems:
        raise SystemExit("index check failed: " + "; ".join(problems[:5]))
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--index-dir", type=Path, required=True)
    parser.add_argument("--repo", default=REPO)
    args = parser.parse_args(argv)

    from huggingface_hub import HfApi
    from huggingface_hub.utils import RepositoryNotFoundError

    manifest = check_index(args.index_dir)
    api = HfApi()
    user = api.whoami()["name"]
    owner = args.repo.split("/")[0]
    if user != owner:
        print(f"logged in as {user!r}, but the dataset belongs to {owner!r}; run: hf auth login")
        return 1
    try:
        info = api.dataset_info(args.repo)
        if not info.private:
            print(f"{args.repo} exists and is PUBLIC; refusing to upload. Make it private on the website first.")
            return 1
    except RepositoryNotFoundError:
        api.create_repo(args.repo, repo_type="dataset", private=True)
    if not api.dataset_info(args.repo).private:
        print("dataset is not private; stopping")
        return 1
    commit = api.upload_folder(repo_id=args.repo, repo_type="dataset", folder_path=str(args.index_dir),
                               commit_message=f"unified index built {manifest.get('built_at')}")
    files = api.list_repo_files(args.repo, repo_type="dataset")
    print(json.dumps({"repo": args.repo, "private": True, "commit": getattr(commit, "oid", None),
                      "files": len(files), "built_at": manifest.get("built_at")}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
