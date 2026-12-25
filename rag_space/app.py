"""Anvesha Research API (M2) — Hugging Face Space (Docker, CPU).

Endpoints:
    GET  /health  → index and lexicon status (no secrets)
    POST /search  {"question": "...", "generate": false} → {mode, answer, sources, classical_refs, findings, gaps, meta}
    POST /verify  {"answer": "...", "sources": [{number, text, ...}]} → the sentences of ``answer`` that survive claim_check
                  (no generation model, no network; used by the website when AyurParam writes a summary from the retrieved
                  passages. The reply also carries ``details``, one row per sentence with its decision, reason and scores.
                  The local e5 embedder is used only if claim_check.semantic_in_verify_endpoint is true, and an NLI model
                  only if claim_check.nli_mode is "replace" or "and"; both are off by default.)

At start-up the private index dataset is downloaded with the Space secret HF_TOKEN
(never logged), validated against rag/index_config.json, and opened with UnifiedIndex
(hybrid words + character n-grams + e5 dense, RRF per collection). Audience is fixed to
"public": only cleared + redistributable items are returned. No language model is used unless the generator
is switched on in rag/generator_config.json AND the request sets "generate": true; then the model writes an
answer from the displayed sources only, every sentence is checked by claim_check, and any problem falls back to
the retrieval-only response (``mode``: "retrieval_only" or "grounded_answer").
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel

RAG_DIR = Path(os.environ.get("ANVESHA_RAG_DIR", Path(__file__).resolve().parent / "rag"))
sys.path.insert(0, str(RAG_DIR))

import concept_mapping as cm  # noqa: E402
import generator as gen  # noqa: E402
import lexicon as lx  # noqa: E402
import literature_search as ls  # noqa: E402
import literature_vocab as lv  # noqa: E402
import query_rules as qr  # noqa: E402
import research_gaps as rg  # noqa: E402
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
# Optional owner keyword mapping for the literature search. Off by default: docs/DECISIONS.md D-78 keeps the owner file out of the
# public Space. Set it only for a local or private run, with the file outside the repository.
KEYWORD_MAPPING = os.environ.get("ANVESHA_KEYWORD_MAPPING") or None

STATE: dict[str, Any] = {"ready": False, "error": None, "generator": None, "generator_config": None, "generator_status": "not started"}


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


def start_generator() -> None:
    """Optional answer writer. Disabled by default; a provider that cannot start leaves the site retrieval-only."""
    try:
        config = gen.load_generator_config()
        generator, reason = gen.safe_make_generator(config)
        STATE["generator_config"], STATE["generator"] = config, generator
        STATE["generator_status"] = (f"on ({generator.describe().get('provider')})" if generator is not None
                                     else (f"off: {reason}" if reason else "off (disabled in generator_config.json)"))
    except Exception as error:  # noqa: BLE001 - never stop the API because of the optional generator
        STATE["generator"], STATE["generator_status"] = None, f"off: {type(error).__name__}"
    LOGGER.info("generator %s", STATE["generator_status"])


def start_nli() -> None:
    """Optional NLI model for /verify. Loaded only when claim_check.nli_mode is not "off"; if it cannot load, /verify drops the
    sentences it would have checked (``nli_not_run``) and /health says why. Never stops the API."""
    STATE["nli"], STATE["nli_status"] = None, "off (claim_check.nli_mode is off)"
    try:
        rules = ra.ev.load_evidence_config()["claim_check"]
        if rules.get("nli_mode", "off") == "off":
            return
        import nli_support

        STATE["nli"] = nli_support.load_from_config(rules["nli"])
        STATE["nli_status"] = f"on ({rules['nli_mode']}, {rules['nli']['model_id']}@{str(rules['nli']['revision'])[:8]})"
    except Exception as error:  # noqa: BLE001 - optional; the sentences are dropped, not passed, while it is down
        STATE["nli"], STATE["nli_status"] = None, f"unavailable: {type(error).__name__}"
        LOGGER.exception("NLI model could not be loaded")
    LOGGER.info("nli %s", STATE["nli_status"])


def start() -> None:
    started = time.perf_counter()
    start_generator()
    try:
        index_dir = download_index()
        config = ui.load_config()
        lanes = ra.current_lanes()
        STATE["index"] = ra.LaneOverrideIndex(ui.open_unified_index(index_dir, config, load_reranker=True), lanes)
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
    start_nli()


LITERATURE: dict[str, Any] = {"searcher": None}
LITERATURE_LOCK = threading.Lock()


def literature_searcher() -> ls.LiteratureSearcher:
    """Created on first use, so the literature search works even while the index is still loading."""
    with LITERATURE_LOCK:
        if LITERATURE["searcher"] is not None and (STATE["ready"] == LITERATURE.get("with_index")):
            return LITERATURE["searcher"]
        vocabulary = lv.Vocabulary.builtin()
        if KEYWORD_MAPPING:
            vocabulary = lv.Vocabulary.from_keyword_mapping(Path(KEYWORD_MAPPING).read_text(encoding="utf-8"), vocabulary)
            LOGGER.warning("literature search uses an owner keyword mapping from ANVESHA_KEYWORD_MAPPING (D-78: local or private runs only)")
        semantic = None
        expansions = None
        if STATE["ready"]:
            embedder = getattr(STATE["index"], "embedder", None)
            semantic = ls.EmbedderScorer(embedder) if embedder is not None else None

            def expansions(question: str) -> list[dict[str, Any]]:
                try:
                    analysed = qr.analyse_query(question, STATE["lexicon"], STATE["query_config"], AUDIENCE)
                except qr.QueryRejected:
                    return []
                return analysed.get("expansions") or []

        searcher = ls.LiteratureSearcher(vocabulary=vocabulary, semantic=semantic, lexicon_expansions=expansions)
        previous = LITERATURE["searcher"]
        if previous is not None:   # keep running and cached jobs of the first searcher reachable; new questions use the new one
            searcher.jobs.update(previous.jobs)
        LITERATURE["searcher"], LITERATURE["with_index"] = searcher, STATE["ready"]
        return searcher


app = FastAPI(title="Anvesha Research API", version="1.0", docs_url=None, redoc_url=None)


@app.on_event("startup")
def _startup() -> None:
    start()


class SearchRequest(BaseModel):
    question: str
    generate: bool = False   # ask for a grounded answer; ignored (retrieval-only) unless the generator is on


class VerifyRequest(BaseModel):
    answer: str
    sources: list[dict[str, Any]]   # {number, text, title?, study_type?, pmid?, doi?}; checked by hand in verify()
    language: str | None = None


class LiteratureRequest(BaseModel):
    question: str
    wait_s: float | None = None   # how long this call may wait for the databases; the search itself keeps running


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
        "generator": STATE.get("generator_status"),
        "nli": STATE.get("nli_status"),
        "reranker": getattr(STATE.get("index"), "reranker_status", None),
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
            generate=request.generate, generator=STATE.get("generator"), generator_config=STATE.get("generator_config"),
        )
    except qr.QueryRejected as rejected:
        return JSONResponse(rejected.to_dict(), status_code=400)
    return JSONResponse(body)


@app.post("/verify")
def verify(request: VerifyRequest) -> JSONResponse:
    """Deterministic sentence check of a summary written elsewhere from the numbered passages in ``sources``."""
    if len(request.answer) > 6000 or len(request.sources) > 40:
        return JSONResponse({"error": "too_large"}, status_code=413)
    sources = []
    for item in request.sources:
        number, text = item.get("number"), item.get("text")
        if not isinstance(number, int) or isinstance(number, bool) or not isinstance(text, str):
            return JSONResponse({"error": "bad_sources"}, status_code=422)
        if len(text) > 6000:
            return JSONResponse({"error": "too_large"}, status_code=413)
        sources.append({"number": number, "text": text, **{key: item[key] for key in ("title", "study_type", "pmid", "doi")
                                                           if isinstance(item.get(key), str)}})
    result = ra.verify_answer(request.answer, sources, language=request.language,
                              semantic_support=ra.verify_semantic_hook(STATE.get("index")),
                              entailment=ra.verify_nli_hook(STATE.get("nli")))
    # One line per sentence for tuning: decision, reason, the number that decided it. Never the sentence or the passage text.
    for row in result["details"]:
        LOGGER.info("verify position=%s decision=%s reason=%s support=%s method=%s cited=%s", row["position"], row["decision"],
                    row["reason"], None if row["support"] is None else round(float(row["support"]), 3), row["method"], row["cited"])
    LOGGER.info("verify kept=%d dropped=%d reasons=%s settings=%s", len(result["claims"]), result["dropped"],
                result["dropped_reasons"], result["settings"])
    return JSONResponse(result)


@app.post("/literature")
async def literature(request: LiteratureRequest) -> JSONResponse:
    """Multi-database literature search with coverage assessment and, only when coverage is adequate, gap analysis.

    The first answer comes within the run deadline. While some databases are still searching, ``pending`` is true and the same
    request can be repeated to refresh. No abstract text is returned.
    """
    try:
        config = STATE.get("query_config") or qr.load_query_config()
        text = qr.validate_query(request.question, config)
        if STATE["ready"]:
            analysed = qr.analyse_query(text, STATE["lexicon"], STATE["query_config"], AUDIENCE)
            if analysed["route"] == "emergency":   # emergency handling stays with /search; no literature is fetched for it
                return JSONResponse({"skipped": "emergency_route"})
    except qr.QueryRejected as rejected:
        return JSONResponse(rejected.to_dict(), status_code=400)
    searcher = literature_searcher()
    try:
        snapshot = await asyncio.to_thread(searcher.search, text, True, request.wait_s)
    except ls.LiteratureBusy:
        return JSONResponse({"error": "literature_busy", "retry_after_s": 30}, status_code=429)
    payload = ls.public_payload(snapshot, searcher.config)
    payload["gap_analysis"] = rg.analyse(snapshot, searcher.config)
    return JSONResponse(payload)
