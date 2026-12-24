"""Small read-only agent pipeline (M4): lexicon, retrieval and critic agents + deterministic arbiter.

No agent writes files, the lexicon or the index, and none makes network calls beyond the
configured retrieval backend. No LLM decides anything; an optional generator is disabled.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
import uuid
from typing import Any, Awaitable, Callable, Mapping, Sequence

from evidence import card_evidence, load_evidence_config
from claim_check import semantic_support_from_embedder
from generator import summarise
from lexicon import Lexicon, sources_differ
from query_rules import QueryRejected, analyse_query

LOGGER = logging.getLogger("anvesha.pipeline")

AgentFn = Callable[..., Awaitable[Any]]


# --- agents -----------------------------------------------------------------------------


async def lexicon_agent(analysis: Mapping[str, Any], lexicon: Lexicon) -> dict[str, Any]:
    """Best-match suggestions per matched term with provenance. Read-only; cannot approve."""
    bridges = []
    for match in analysis.get("lexicon_matches", []):
        suggestions = lexicon.suggest(match["query_term"])
        bridges.append(
            {
                "query_term": match["query_term"],
                "suggestions": [item.to_dict() for item in suggestions],
                "sources_differ": sources_differ(suggestions),
            }
        )
    return {"bridges": bridges}


def _card(hit: Any, query_variant: str) -> dict[str, Any]:
    chunk = hit.chunk
    return {
        "chunk_id": chunk["chunk_id"],
        "record_id": chunk["record_id"],
        "collection": chunk["collection"],
        "source_id": chunk.get("source_id"),   # which registered edition the passage came from (used for its link)
        "rank": hit.rank,
        "score": hit.score,
        "score_scope": hit.score_scope,
        "matched_by": list(hit.matched_by),
        "query_variant": query_variant,
        "title": chunk.get("title"),
        "text": chunk.get("text"),
        "licence": chunk.get("licence"),
        "reference": chunk.get("reference"),
        "citation": chunk.get("citation"),
        "expert_verified": chunk.get("expert_verified"),
        "retraction": chunk.get("retraction"),
    }


async def retrieval_agent(plan: Mapping[str, Any], index: Any) -> dict[str, Any]:
    """Per-collection hybrid retrieval for the original and the expanded query."""
    variants = {"original": plan["queries"]["original"]}
    if plan["queries"].get("expanded"):
        variants["expanded"] = plan["queries"]["expanded"]
    tasks = {
        (collection, name): asyncio.to_thread(index.search, collection, query, int(plan["quotas"][collection]))
        for collection in plan["collections"]
        for name, query in variants.items()
    }
    results = await asyncio.gather(*tasks.values())
    cards: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for (collection, name), hits in zip(tasks, results, strict=True):
        cards.setdefault(collection, {})[name] = [_card(hit, name) for hit in hits]
    return {"cards": cards}


def _flags_for(card: Mapping[str, Any], null_markers: Sequence[str]) -> list[str]:
    flags = []
    if not card.get("expert_verified"):
        flags.append("verification_status:unverified")
    if card["collection"] == "modern":
        evidence = card_evidence(card, load_evidence_config())
        if "retracted_per_metadata" in evidence["flags"]:
            flags.append("retraction:retracted_per_metadata")
        else:
            flags.append("retraction:not_checked" if card.get("retraction") is None else f"retraction:{card['retraction']}")
        text = str(card.get("text") or "").casefold()
        if any(marker in text for marker in null_markers):
            flags.append("reports_null_or_adverse_findings")
    reference = card.get("reference") or {}
    if card["collection"] == "classical" and reference.get("citable_as_verse") is False:
        flags.append(f"reference:{reference.get('reference_kind')}_not_a_verse_number")
    return flags


def check_card(card: Mapping[str, Any], retrieved_ids: set[str], audience: str, null_markers: Sequence[str]) -> tuple[bool, str | None, list[str]]:
    """Deterministic checks shared by the critic and the arbiter's fallback."""
    if not card.get("chunk_id") or card["chunk_id"] not in retrieved_ids:
        return False, "does not trace to a retrieved chunk", []
    licence = card.get("licence") or {}
    if audience == "public" and not (licence.get("status") == "cleared" and licence.get("redistribution_allowed") is True):
        return False, f"licence lane {licence.get('status')!r} not cleared for public output", []
    return True, None, _flags_for(card, null_markers)


async def critic_agent(
    retrieval: Mapping[str, Any], lexicon_output: Mapping[str, Any] | None, audience: str, config: Mapping[str, Any]
) -> dict[str, Any]:
    retrieved = {card["chunk_id"] for groups in retrieval["cards"].values() for cards in groups.values() for card in cards}
    markers = config["critic"]["null_adverse_markers"]
    verdicts: dict[str, dict[str, Any]] = {}
    for groups in retrieval["cards"].values():
        for cards in groups.values():
            for card in cards:
                ok, reason, flags = check_card(card, retrieved, audience, markers)
                verdicts[card["chunk_id"]] = {"pass": ok, "reason": reason, "flags": flags}
    bridge_flags = []
    for bridge in (lexicon_output or {}).get("bridges", []):
        for suggestion in bridge["suggestions"]:
            if suggestion["status"] != "approved" or suggestion["relation"] == "approximate":
                bridge_flags.append(
                    {"entry_id": suggestion["entry_id"], "status": suggestion["status"], "relation": suggestion["relation"],
                     "flag": "not an expert-approved equivalence"}
                )
    return {"verdicts": verdicts, "bridge_flags": bridge_flags}


# --- arbiter -----------------------------------------------------------------------------


def arbitrate(
    analysis: Mapping[str, Any],
    lexicon_output: Mapping[str, Any] | None,
    retrieval: Mapping[str, Any] | None,
    critic: Mapping[str, Any] | None,
    audience: str,
    config: Mapping[str, Any],
) -> dict[str, Any]:
    """Deterministic rules only. Never votes; never shows an item without a retrieved chunk."""
    dropped: list[dict[str, Any]] = []
    withheld: list[dict[str, Any]] = []
    groups: dict[str, Any] = {}
    if retrieval:
        retrieved = {card["chunk_id"] for g in retrieval["cards"].values() for cards in g.values() for card in cards}
        markers = config["critic"]["null_adverse_markers"]
        for collection, variants in retrieval["cards"].items():
            shown: dict[str, list[dict[str, Any]]] = {}
            for variant, cards in variants.items():
                kept = []
                for card in cards:
                    if critic and card["chunk_id"] in critic["verdicts"]:
                        verdict = critic["verdicts"][card["chunk_id"]]
                        ok, reason, flags = verdict["pass"], verdict["reason"], verdict["flags"]
                    else:
                        ok, reason, flags = check_card(card, retrieved, audience, markers)
                        flags = [*flags, "critic_unavailable"]
                    if ok:
                        # Study type and caution keys come from metadata rules, never from a model.
                        kept.append({**card, "flags": flags, "evidence": card_evidence(card, load_evidence_config())})
                    else:
                        dropped.append({"chunk_id": card.get("chunk_id"), "collection": collection, "variant": variant, "reason": reason})
                        if collection == "modern" and str(reason).startswith("licence lane"):
                            # Kept apart from the shown groups (the generator never sees them) so the
                            # research API can count them for gaps and list their metadata only.
                            withheld.append({**card, "query_variant": variant, "evidence": card_evidence(card, load_evidence_config())})
                shown[variant] = kept
            original_ids = [card["record_id"] for card in shown.get("original", [])]
            expanded_ids = [card["record_id"] for card in shown.get("expanded", [])]
            agreement = None
            if "expanded" in shown:
                base = set(original_ids) or set(expanded_ids)
                overlap = len(set(original_ids) & set(expanded_ids)) / len(base) if base else 1.0
                agreement = {
                    "overlap": round(overlap, 3),
                    "agree": overlap >= float(config["agents"]["agreement_min_overlap"]),
                    "display": "single list" if overlap >= float(config["agents"]["agreement_min_overlap"]) else "show both groups, labelled",
                }
            scopes = {card.get("score_scope") for cards in shown.values() for card in cards if card.get("score_scope")}
            scope = scopes.pop() if len(scopes) == 1 else f"{collection}-rrf"
            groups[collection] = {"groups": shown, "agreement": agreement, "score_scope": scope}
    return {
        "results": groups,
        "bridges": (lexicon_output or {}).get("bridges", []),
        "bridge_flags": (critic or {}).get("bridge_flags", []),
        "dropped": dropped,
        "licence_withheld": withheld,
    }


def semantic_support_from(index: Any) -> Any:
    """Cross-lingual claim support from the index's own embedder (max cosine to any source sentence)."""
    return semantic_support_from_embedder(getattr(index, "embedder", None))


# --- pipeline ---------------------------------------------------------------------------


async def _run(name: str, coro: Awaitable[Any], timeout_s: float, status: dict[str, Any]) -> Any:
    started = time.perf_counter()
    try:
        result = await asyncio.wait_for(coro, timeout_s)
        status[name] = {"state": "ok", "ms": round((time.perf_counter() - started) * 1000, 1)}
        return result
    except asyncio.TimeoutError:
        status[name] = {"state": "timeout", "ms": round((time.perf_counter() - started) * 1000, 1)}
    except Exception as error:  # noqa: BLE001 - an agent failure must never block the response
        status[name] = {"state": "error", "error": type(error).__name__, "ms": round((time.perf_counter() - started) * 1000, 1)}
    return None


async def run_pipeline(
    query: Any,
    *,
    lexicon: Lexicon,
    index: Any,
    config: Mapping[str, Any],
    audience: str | None = None,
    agents: Mapping[str, AgentFn] | None = None,
    request_id: str | None = None,
    generator: Any | None = None,
    generator_config: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    request_id = request_id or uuid.uuid4().hex
    started = time.perf_counter()
    agents = {"lexicon": lexicon_agent, "retrieval": retrieval_agent, "critic": critic_agent, **(agents or {})}
    timeouts = {name: ms / 1000 for name, ms in config["agents"]["timeouts_ms"].items()}
    audience = audience or config["plan"]["default_audience"]
    try:
        analysis = analyse_query(query, lexicon, config, audience)
    except QueryRejected as rejected:
        log_request(request_id, config, {"outcome": "rejected", "code": rejected.code})
        return {"request_id": request_id, **rejected.to_dict()}
    if analysis["route"] == "emergency":
        log_request(request_id, config, {"outcome": "emergency"})
        return {
            "request_id": request_id, "route": "emergency", "explain": analysis["explain"],
            "emergency": analysis["emergency"], "results": None,
        }

    status: dict[str, Any] = {}
    deadline = float(config["agents"]["overall_deadline_ms"]) / 1000

    async def body() -> tuple[Any, Any, Any]:
        lex_task = asyncio.create_task(_run("lexicon", agents["lexicon"](analysis, lexicon), timeouts["lexicon"], status))
        ret_task = asyncio.create_task(_run("retrieval", agents["retrieval"](analysis["plan"], index), timeouts["retrieval"], status))
        retrieval = await ret_task
        lexicon_out = await lex_task
        critic = None
        if retrieval is not None:
            critic = await _run("critic", agents["critic"](retrieval, lexicon_out, audience, config), timeouts["critic"], status)
        return lexicon_out, retrieval, critic

    try:
        lexicon_out, retrieval, critic = await asyncio.wait_for(body(), deadline)
    except asyncio.TimeoutError:
        status.setdefault("pipeline", {"state": "deadline_exceeded"})
        lexicon_out = retrieval = critic = None
    for name in ("lexicon", "retrieval", "critic"):
        status.setdefault(name, {"state": "not_run"})
    arbitrated = arbitrate(analysis, lexicon_out, retrieval, critic, audience, config)
    summary: dict[str, Any] = {"enabled": False, "mode": "source_cards_only", "reason": "generator disabled"}
    if generator is not None and generator_config is not None:
        # Only cards that passed the arbiter (licence-cleared for this audience) are summarised.
        shown, seen = [], set()
        for group in arbitrated["results"].values():
            for variant in ("original", "expanded"):
                for card in group["groups"].get(variant) or []:
                    if card["chunk_id"] not in seen:
                        seen.add(card["chunk_id"])
                        shown.append(card)
        summary = await summarise(
            analysis["query"], shown, generator, generator_config,
            claim_language=analysis["explain"]["language"]["language"],
            semantic_support=semantic_support_from(index),
        )
    partial = [name for name, item in status.items() if item.get("state") != "ok"]
    response = {
        "request_id": request_id,
        "route": analysis["route"],
        "audience": audience,
        "explain": analysis["explain"],
        "expansions": analysis["expansions"],
        "plan": analysis["plan"],
        **arbitrated,
        "partial": bool(partial),
        "partial_reasons": partial,
        "agents": status,
        "summary": summary,
        "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
    }
    log_request(
        request_id,
        config,
        {
            "outcome": "partial" if partial else "ok", "route": analysis["route"],
            "language": analysis["explain"]["language"]["language"], "expansions": len(analysis["expansions"]),
            "dropped": len(arbitrated["dropped"]), "agents": status, "elapsed_ms": response["elapsed_ms"],
            **({"query": analysis["query"]} if config.get("logging", {}).get("log_query_text") else {}),
        },
    )
    return response


SECRET_RE = re.compile(r"(hf_[A-Za-z0-9]{8,}|sk-[A-Za-z0-9]{8,}|Bearer\s+\S+)")


def log_request(request_id: str, config: Mapping[str, Any], fields: Mapping[str, Any]) -> None:
    """One structured JSON line per request; query text only if configured; tokens redacted."""
    line = json.dumps({"event": "pipeline_request", "request_id": request_id, **fields}, ensure_ascii=False, default=str)
    LOGGER.info(SECRET_RE.sub("[REDACTED]", line))
