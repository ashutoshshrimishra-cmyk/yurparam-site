"""Anvesha Research API (M2) — Hugging Face Space (Docker, CPU).

Endpoints:
    GET  /health  → index and lexicon status (no secrets)
    POST /search  {"question": "..."} → {answer, sources, classical_refs, findings, gaps, meta}

At start-up the private index dataset is downloaded with the Space secret HF_TOKEN
(never logged), validated against rag/index_config.json, and opened with UnifiedIndex
(hybrid words + character n-grams + e5 dense, RRF per collection). Audience is fixed to
"public": only cleared + redistributable items are returned. No language model is used.
"""

from __future__ import annotations

import logging
import os
import sys
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel

RAG_DIR = Path(os.environ.get("ANVESHA_RAG_DIR", Path(__file__).resolve().parent / "rag"))
sys.path.insert(0, str(RAG_DIR))

import concept_mapping as cm  # noqa: E402
import lexicon as lx  # noqa: E402
import query_rules as qr  # noqa: E402
import research_api as ra  # noqa: E402
import unified_index as ui  # noqa: E402

LOGGER = logging.getLogger("anvesha.space")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

INDEX_REPO = os.environ.get("ANVESHA_INDEX_REPO", "ashutoshshrimishra/ayurparam-rag-index")
INDEX_REVISION = os.environ.get("ANVESHA_INDEX_REVISION") or None
INDEX_DIR = Path(os.environ.get("ANVESHA_INDEX_DIR", "/tmp/anvesha_index"))
LEXICON_DIR = Path(os.environ.get("ANVESHA_LEXICON_DIR", "/tmp/anvesha_lexicon"))
CONCEPT_MAPPINGS = os.environ.get("ANVESHA_CONCEPT_MAPPINGS") or None   # reviewer log, outside the repo
AUDIENCE = "public"

STATE: dict[str, Any] = {"ready": False, "error": None}


def download_index() -> Path:
    if (INDEX_DIR / "manifest.json").exists():
        return INDEX_DIR
    from huggingface_hub import snapshot_download

    token = os.environ.get("HF_TOKEN") or None
    snapshot_download(INDEX_REPO, repo_type="dataset", revision=INDEX_REVISION, token=token, local_dir=str(INDEX_DIR))
    return INDEX_DIR


def load_lexicon(query_config: dict[str, Any]) -> tuple[Any, str]:
    """Rebuild the lexicon from its pinned, licence-checked source; empty lexicon if that fails."""
    try:
        if not (LEXICON_DIR / "lexicon.jsonl").exists():
            lx.build_lexicon(LEXICON_DIR, lx.load_source_decisions())
        return lx.Lexicon.load(LEXICON_DIR, query_config), "built from pinned sources"
    except Exception as error:  # noqa: BLE001 - expansions are optional; retrieval still works
        LOGGER.warning("lexicon unavailable (%s); running without expansions", type(error).__name__)
        return lx.Lexicon([], query_config["lexicon"]), f"unavailable: {type(error).__name__}"


def start() -> None:
    started = time.perf_counter()
    try:
        index_dir = download_index()
        config = ui.load_config()
        lanes = ra.current_lanes()
        STATE["index"] = ra.LaneOverrideIndex(ui.open_unified_index(index_dir, config), lanes)
        STATE["query_config"] = qr.load_query_config()
        STATE["lexicon"], STATE["lexicon_status"] = load_lexicon(STATE["query_config"])
        STATE["citation_index"] = ra.citation_index_from_chunks(ra.classical_chunks(index_dir))
        STATE["concept_mappings"] = cm.load_reviewed(Path(CONCEPT_MAPPINGS)) if CONCEPT_MAPPINGS else []
        manifest = __import__("json").loads((index_dir / "manifest.json").read_text(encoding="utf-8"))
        STATE["index_built_at"] = manifest.get("built_at")
        STATE["index_info"] = {"built_at": manifest.get("built_at"),
                               "modern_query": (manifest.get("inputs", {}).get("modern") or {}).get("query")}
        STATE["index_chunks"] = {name: info.get("chunk_count") for name, info in manifest.get("collections", {}).items()}
        STATE["lanes"] = {source: {"status": lane["status"], "redistribution_allowed": lane["redistribution_allowed"]}
                          for source, lane in lanes.items()}
        STATE["ready"] = True
        LOGGER.info("ready in %.1f s", time.perf_counter() - started)
    except Exception as error:  # noqa: BLE001 - /health reports it; no stack trace to clients
        STATE["error"] = f"{type(error).__name__}: {error}"
        LOGGER.exception("start-up failed")


app = FastAPI(title="Anvesha Research API", version="1.0", docs_url=None, redoc_url=None)


@app.on_event("startup")
def _startup() -> None:
    start()


class SearchRequest(BaseModel):
    question: str


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "ready": STATE["ready"],
        "error": STATE["error"],
        "index_repo": INDEX_REPO,
        "audience": AUDIENCE,
        "index_built_at": STATE.get("index_built_at"),
        "index_chunks": STATE.get("index_chunks"),
        "lexicon": STATE.get("lexicon_status"),
        "classical_lanes": STATE.get("lanes"),
        "mode": "retrieval_only",
    }


@app.post("/search")
async def search(request: SearchRequest) -> JSONResponse:
    if not STATE["ready"]:
        return JSONResponse({"error": "index_not_ready"}, status_code=503)
    try:
        body = await ra.answer_question(
            request.question, index=STATE["index"], lexicon=STATE["lexicon"], query_config=STATE["query_config"],
            citation_index=STATE["citation_index"], audience=AUDIENCE,
            index_info=STATE.get("index_info"), concept_mappings=STATE.get("concept_mappings", []),
        )
    except qr.QueryRejected as rejected:
        return JSONResponse(rejected.to_dict(), status_code=400)
    return JSONResponse(body)
