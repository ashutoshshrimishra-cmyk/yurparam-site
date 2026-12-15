"""Live literature search over PubMed, Europe PMC, Crossref and OpenAlex.

Steps (all rules, no language model):

1. ``literature_vocab.build_plan``: names, keywords, spellings, formulations and modern terms,
   written as queries (D-75 / D-80).
2. Every query is sent to every database that can run it, page by page, until the result list
   ends or the page limit is reached. Databases run in separate thread pools; a slow database
   never blocks the others, and keeps running after the first answer so that a second request
   for the same question gets the finished set (``pending`` says so).
3. Records are merged by DOI, PMID, PMCID or normalised title, and each record remembers every
   database and query that found it.
4. Relevance: whole-word matches of the plan's terms in title and abstract, with the question's
   topic words as extra slots. Optional semantic re-ranking with the index embedder; when it is
   not available the answer says so.
5. Categories: direct Ayurvedic research, research on named formulations, related contemporary
   research.
6. A coverage assessment decides whether research-gap analysis may run at all.

Public output carries metadata only: abstract text stays inside the server (D-81).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol, Sequence

import evidence as ev
import literature_sources as src
import literature_vocab as lv
import text_normalize as tn

DEFAULT_CONFIG = Path(__file__).with_name("literature_config.json")
SOURCE_ORDER = ("pubmed", "europe_pmc", "openalex", "crossref")
POOL_SIZE = {"pubmed": 2, "europe_pmc": 2, "openalex": 2, "crossref": 1}
SCHEMA = "anvesha-literature/1.0"


def load_config(path: Path = DEFAULT_CONFIG) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


class SemanticScorer(Protocol):
    name: str

    def score(self, question: str, texts: Sequence[str]) -> list[float]: ...


class EmbedderScorer:
    """Cosine similarity with the index embedder (normalised vectors, e5 prefixes)."""

    def __init__(self, embedder: Any, name: str = "index embedder") -> None:
        self.embedder = embedder
        self.name = name

    def score(self, question: str, texts: Sequence[str]) -> list[float]:
        import numpy as np

        query = np.asarray(self.embedder.encode_query(question), dtype="float32").reshape(-1)
        passages = np.asarray(self.embedder.encode_passages(list(texts)), dtype="float32")
        return [float(value) for value in passages @ query]


# ---- merging --------------------------------------------------------------------------------------


def _title_key(record: Mapping[str, Any]) -> str | None:
    title = re.sub(r"[\W_]+", " ", str(record.get("title") or "").casefold()).strip()
    return f"title:{title}" if len(title) >= 12 else None


def record_keys(record: Mapping[str, Any]) -> list[str]:
    keys = []
    if record.get("doi"):
        keys.append(f"doi:{record['doi']}")
    if record.get("pmid"):
        keys.append(f"pmid:{record['pmid']}")
    if record.get("pmcid"):
        keys.append(f"pmcid:{str(record['pmcid']).upper()}")
    title = _title_key(record)
    if title:
        keys.append(title)
    return keys


def merge_records(records: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """One record per paper. A title match also needs the same year (within one) to avoid joining different papers."""
    merged: list[dict[str, Any]] = []
    index: dict[str, int] = {}
    for record in records:
        position = next((index[key] for key in record_keys(record) if key in index and not key.startswith("title:")), None)
        if position is None:
            title = _title_key(record)
            if title and title in index:
                year_a, year_b = merged[index[title]].get("year"), record.get("year")
                if year_a is None or year_b is None or abs(int(year_a) - int(year_b)) <= 1:
                    position = index[title]
        if position is None:
            position = len(merged)
            merged.append({**record, "sources": list(record.get("sources") or []), "queries": list(record.get("queries") or []),
                           "publication_types": list(record.get("publication_types") or []), "mesh": list(record.get("mesh") or []),
                           "keywords": list(record.get("keywords") or [])})
        else:
            target = merged[position]
            for field in ("title", "year", "journal", "authors", "doi", "pmid", "pmcid", "url", "language", "open_access"):
                if target.get(field) in (None, "") and record.get(field) not in (None, ""):
                    target[field] = record[field]
            if len(str(record.get("abstract") or "")) > len(str(target.get("abstract") or "")):
                target["abstract"] = record["abstract"]
            for field in ("sources", "queries", "publication_types", "mesh", "keywords"):
                target[field] = list(dict.fromkeys([*target.get(field, []), *(record.get(field) or [])]))
        for key in record_keys(merged[position]):
            index.setdefault(key, position)
    for record in merged:
        key = (record_keys(record) or [str(id(record))])[0]
        record["id"] = "L" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:10]
    return merged


# ---- study design and population (metadata first, then the title; never a guess) -----------------

TITLE_DESIGN_RULES = (
    ("trial_protocol", r"\bprotocol\b"),
    ("systematic_review", r"\bsystematic review"),
    ("meta_analysis", r"\bmeta-?analy"),
    ("rct", r"\brandomi[sz]ed\b"),
    ("clinical_trial", r"\b(clinical (trial|study)|open[- ]label|pilot (clinical )?study)\b"),
    ("case_report", r"\bcase (report|series)\b"),
    ("observational", r"\b(cross-sectional|cohort|observational|survey)\b"),
    ("review", r"\b(review|literature review|overview)\b"),
)


def classify_design(record: Mapping[str, Any]) -> tuple[str, str]:
    """(study_type, basis). Publication-type metadata first, then wording in the title, else design_not_stated."""
    result = ev.classify_modern({"publication_type": [t for t in record.get("publication_types") or []]}, ev.load_evidence_config())
    if result["study_type"] != "design_not_stated":
        return result["study_type"], "publication_type"
    title = str(record.get("title") or "")
    for study_type, pattern in TITLE_DESIGN_RULES:
        if re.search(pattern, title, re.IGNORECASE):
            return study_type, "title"
    return "design_not_stated", "none"


def classify_population(record: Mapping[str, Any], cfg: Mapping[str, Any]) -> tuple[str, str]:
    """(human | animal_or_lab | not_determined, basis). MeSH check tags first, then the title and abstract."""
    mesh = {str(m).casefold() for m in record.get("mesh") or []}
    if "humans" in mesh:
        return "human", "mesh"
    if "animals" in mesh:
        return "animal_or_lab", "mesh"
    text = f"{record.get('title') or ''} {record.get('abstract') or ''}"
    if re.search(cfg["gaps"]["animal_pattern"], text, re.IGNORECASE):
        return "animal_or_lab", "text"
    if re.search(r"\b(patients?|participants?|volunteers?|children|women|men|healthy adults?|subjects)\b", text, re.IGNORECASE):
        return "human", "text"
    return "not_determined", "none"


# ---- relevance and categories ---------------------------------------------------------------------


class Matcher:
    """Whole-phrase matching in the spelling-insensitive key space of ``text_normalize.loose_key``."""

    def __init__(self, plan: Mapping[str, Any], cfg: Mapping[str, Any]) -> None:
        by_role: dict[str, list[str]] = {}
        for term in plan["terms"]:
            by_role.setdefault(term["role"], []).append(term["text"])
        formulations = by_role.get("formulation", [])
        by_role["formulation"] = lv.with_spellings(formulations)
        self.groups = {role: [(text, tn.loose_key(text)) for text in texts if tn.loose_key(text)] for role, texts in by_role.items()}
        guard = list(cfg["guard_words"]) + list(cfg["relevance"]["ayurveda_markers"])
        self.markers = [tn.loose_key(word) for word in dict.fromkeys(guard) if tn.loose_key(word)]
        self.context = [(text, tn.loose_key(text)) for text in plan["context_terms"] if tn.loose_key(text)]
        self.kind = plan["kind"]

    @staticmethod
    def _has(text_key: str, phrase_key: str) -> bool:
        return f" {phrase_key} " in f" {text_key} "

    def hits(self, text_key: str, role: str) -> list[str]:
        return [text for text, key in self.groups.get(role, []) if self._has(text_key, key)]

    def marker(self, text_key: str) -> bool:
        return any(self._has(text_key, key) for key in self.markers)

    def context_hits(self, text_key: str) -> list[str]:
        return [text for text, key in self.context if self._has(text_key, key)]


def assess(record: Mapping[str, Any], matcher: Matcher, cfg: Mapping[str, Any]) -> dict[str, Any]:
    """Category, matched terms and a lexical relevance score for one record (None category = not relevant)."""
    text_key = tn.loose_key(f"{record.get('title') or ''} {str(record.get('abstract') or '')[:3000]}")
    names = matcher.hits(text_key, "ayurvedic_name") + matcher.hits(text_key, "spelling_variant")
    keywords = matcher.hits(text_key, "research_keyword")
    formulations = matcher.hits(text_key, "formulation")
    modern = matcher.hits(text_key, "contemporary")
    lexical_terms = matcher.hits(text_key, "lexicon_expansion")
    context = matcher.context_hits(text_key)
    marker = matcher.marker(text_key)
    title_key = tn.loose_key(str(record.get("title") or ""))
    in_title = any(matcher.hits(title_key, role) for role in ("ayurvedic_name", "spelling_variant", "research_keyword", "formulation",
                                                              "contemporary", "lexicon_expansion"))
    category, matched = None, []
    if matcher.kind == "concept":
        if formulations and (names or keywords or modern):   # a formulation counts only next to the practice it belongs to
            category, matched = "formulation", formulations
        elif names or (keywords and marker):
            category, matched = "direct", names or keywords
        elif modern:
            category, matched = "related_contemporary", modern
        elif lexical_terms:
            category, matched = ("direct" if marker else "related_contemporary"), lexical_terms
        slots = 1 + len(matcher.context)
        matched_slots = (1 if category else 0) + len(context)
    else:
        slots = max(len(matcher.context), 1)
        matched_slots = min(len(context) + len(lexical_terms), slots)
        if matched_slots / slots >= cfg["relevance"]["min_lexical"] or lexical_terms:
            category = "direct" if marker else "related_contemporary"
            matched = lexical_terms or context
    lexical = matched_slots / slots if slots else 0.0
    return {
        "category": category, "matched_terms": list(dict.fromkeys(matched + context))[:8], "lexical": round(lexical, 3),
        "context_match": len(context) == len(matcher.context), "ayurveda_marker": marker,
        "match_in": "title" if in_title else "abstract", "formulations": formulations,
    }


# ---- coverage -------------------------------------------------------------------------------------


def coverage_assessment(databases: Sequence[Mapping[str, Any]], plan: Mapping[str, Any], relevant: int, cfg: Mapping[str, Any],
                        semantic_used: bool, pending: bool) -> dict[str, Any]:
    rules = cfg["coverage"]
    text = rules["criteria_text"]
    ok = [d for d in databases if d["status"] in ("ok", "partial") and d["records_returned"] > 0]
    depth_ok = [d for d in ok if d["exhausted"] or d["pages_read"] >= rules["min_pages_or_exhausted"]]
    n_terms = len({(t["role"], t["text"].casefold()) for t in plan["terms"] if t["role"] not in ("guard", "spelling_variant")})
    criteria = [
        {"id": "databases", "met": len(ok) >= rules["min_databases"], "text": text["databases"].format(n=rules["min_databases"]),
         "detail": f"{len(ok)} of {len(databases)} returned records"},
        {"id": "terms", "met": n_terms >= rules["min_search_terms"], "text": text["terms"].format(n=rules["min_search_terms"]),
         "detail": f"{n_terms} terms used"},
        {"id": "depth", "met": bool(ok) and len(depth_ok) == len(ok), "text": text["depth"].format(n=rules["min_pages_or_exhausted"]),
         "detail": f"{len(depth_ok)} of {len(ok)} databases read to the end or {rules['min_pages_or_exhausted']}+ pages"},
        {"id": "relevant", "met": relevant >= rules["min_relevant"], "text": text["relevant"].format(n=rules["min_relevant"]),
         "detail": f"{relevant} relevant publications"},
    ]
    met = {c["id"]: c["met"] for c in criteria}
    if all(met.values()) and not pending:
        status = "adequate"
    elif met["databases"] and met["terms"]:
        status = "limited"
    else:
        status = "insufficient"
    reasons = [c["text"] for c in criteria if not c["met"]]
    if pending:
        reasons.append("Some databases are still searching; the result will be refreshed.")
    return {
        "status": status, "label": rules["labels"][status], "gap_analysis_enabled": status == "adequate", "criteria": criteria,
        "reasons": reasons, "semantic_ranking": semantic_used, "calibrated": False, "disclaimer": rules["disclaimer"],
        "gap_withheld_note": None if status == "adequate" else rules["gap_withheld"],
    }


# ---- one search job ---------------------------------------------------------------------------------


class Job:
    def __init__(self, key: str, question: str, plan: dict[str, Any], tasks: int) -> None:
        self.key, self.question, self.plan = key, question, plan
        self.created = time.monotonic()
        self.runs: list[dict[str, Any]] = []
        self.remaining = tasks
        self.lock = threading.Lock()
        self.done = threading.Event()
        self.semantic: dict[str, float] = {}
        if tasks == 0:
            self.done.set()

    def finish(self, run: dict[str, Any]) -> None:
        with self.lock:
            self.runs.append(run)
            self.remaining -= 1
            if self.remaining <= 0:
                self.done.set()


class LiteratureBusy(RuntimeError):
    """Too many searches are running at once; the caller should retry later."""


class LiteratureSearcher:
    def __init__(self, vocabulary: lv.Vocabulary | None = None, config: Mapping[str, Any] | None = None,
                 fetch: src.Fetcher | None = None, semantic: SemanticScorer | None = None,
                 lexicon_expansions: Callable[[str], Sequence[Mapping[str, Any]]] | None = None,
                 stopwords: Sequence[str] = ()) -> None:
        self.config = dict(config or load_config())
        self.vocabulary = vocabulary or lv.Vocabulary.builtin()
        self.fetch = fetch or src.http_fetch
        self.semantic = semantic
        self.lexicon_expansions = lexicon_expansions
        self.stopwords = list(dict.fromkeys([*self.config["relevance"]["context_stopwords"], *stopwords]))
        self.pools = {name: ThreadPoolExecutor(max_workers=POOL_SIZE[name], thread_name_prefix=f"lit-{name}") for name in SOURCE_ORDER}
        self.throttle = src.Throttle(0.12 if os.environ.get("NCBI_API_KEY") else 0.35)
        self.jobs: dict[str, Job] = {}
        self.lock = threading.Lock()

    # -- planning ---------------------------------------------------------------------------------
    def plan_for(self, question: str) -> dict[str, Any]:
        expansions = self.lexicon_expansions(question) if self.lexicon_expansions else ()
        return lv.build_plan(question, self.vocabulary, self.stopwords, self.config["guard_words"], expansions)

    def _tasks(self, plan: Mapping[str, Any]) -> list[tuple[str, dict[str, Any], str]]:
        """(source, query, query text) for every database that can run the query."""
        out = []
        for name in SOURCE_ORDER:
            if not self.config["sources"][name].get("enabled", True):
                continue
            for query in plan["queries"]:
                if name == "crossref":   # no Boolean search: plain name queries only
                    if query["role"] in ("ayurvedic_name", "free_text"):
                        out += [(name, query, text) for text in lv.to_crossref(query)]
                    continue
                text = {"pubmed": lv.to_pubmed, "europe_pmc": lv.to_europepmc, "openalex": lv.to_openalex}[name](query)
                out.append((name, query, text))
        return out

    def _run_task(self, job: Job, name: str, query: Mapping[str, Any], text: str, deadline: float) -> None:
        cfg, run_cfg = self.config["sources"][name], self.config["run"]
        base = {"source": name, "label": cfg["label"], "query_id": query["id"], "query_label": query["label"], "query_text": text,
                "role": query["role"], "capped": query.get("capped", False)}
        page_size = int(cfg["page_size"])
        pages = max(1, int(cfg["max_pages"]) // (2 if query.get("capped") else 1))
        fetch = lambda url, params, kind="json", timeout=run_cfg["request_timeout_s"]: self.fetch(url, params, kind=kind, timeout=timeout)  # noqa: E731
        try:
            timeout = float(run_cfg["request_timeout_s"])
            if name == "pubmed":
                result = src.search_pubmed(fetch, text, page_size, pages, timeout, deadline, self.throttle)
            elif name == "europe_pmc":
                result = src.search_europepmc(fetch, text, page_size, pages, timeout, deadline)
            elif name == "openalex":
                result = src.search_openalex(fetch, text, page_size, pages, timeout, deadline)
            else:
                result = src.search_crossref(fetch, text, page_size, pages, timeout, deadline)
            for record in result["records"]:
                record["queries"] = [query["id"]]
            run = {**base, "status": "ok" if result["exhausted"] or result["pages"] >= pages else "partial", "error": None, **result}
        except Exception as error:  # noqa: BLE001 - a database failure must never fail the whole search
            run = {**base, "status": "error", "error": type(error).__name__ + (f": {error}" if isinstance(error, src.SourceError) else ""),
                   "records": [], "total": None, "pages": 0, "exhausted": False}
        job.finish(run)

    # -- public entry -----------------------------------------------------------------------------
    def search(self, question: str, wait: bool = True, wait_s: float | None = None) -> dict[str, Any]:
        key = hashlib.sha1(" ".join(tn.words(question.casefold())).encode("utf-8")).hexdigest()
        ttl, deadline_s = float(self.config["run"]["cache_ttl_s"]), float(self.config["run"]["deadline_s"])
        with self.lock:
            job = self.jobs.get(key)
            if job is not None and time.monotonic() - job.created > ttl:
                job = None
            if job is None:
                running = sum(1 for other in self.jobs.values() if not other.done.is_set())
                if running >= int(self.config["run"].get("max_running_jobs", 4)):
                    raise LiteratureBusy(f"{running} literature searches are already running")
                plan = self.plan_for(question)
                tasks = self._tasks(plan)
                job = Job(key, question, plan, len(tasks))
                self.jobs[key] = job
                while len(self.jobs) > int(self.config["run"]["cache_max"]):
                    oldest = min(self.jobs.values(), key=lambda j: j.created)
                    self.jobs.pop(oldest.key, None)
                hard = time.monotonic() + max(deadline_s * 4, 120.0)
                for name, query, text in tasks:
                    self.pools[name].submit(self._run_task, job, name, query, text, hard)
        if wait:
            job.done.wait(timeout=deadline_s if wait_s is None else max(0.0, min(float(wait_s), deadline_s)))
        return self.snapshot(job)

    # -- snapshot -----------------------------------------------------------------------------------
    def snapshot(self, job: Job) -> dict[str, Any]:
        cfg = self.config
        with job.lock:
            runs = sorted(job.runs, key=lambda r: (SOURCE_ORDER.index(r["source"]), r["query_id"], r["query_text"]))
            pending = not job.done.is_set()
        plan = job.plan
        raw = [record for run in runs for record in run["records"]]
        merged = merge_records(raw)
        matcher = Matcher(plan, cfg)
        relevant: list[dict[str, Any]] = []
        dropped = 0
        for record in merged:
            judged = assess(record, matcher, cfg)
            if judged["category"] is None:
                dropped += 1
                continue
            design, basis = classify_design(record)
            population, pop_basis = classify_population(record, cfg)
            relevant.append({**record, **judged, "design": design, "design_basis": basis, "population": population,
                             "population_basis": pop_basis})
        semantic_used = self._rerank(job, relevant)
        order = {name: i for i, name in enumerate(cfg["categories"]["order"])}
        relevant.sort(key=lambda r: (order[r["category"]], not r["context_match"], r["match_in"] != "title", -(r["relevance"]), -(r.get("year") or 0)))
        databases = self._databases(runs)
        coverage = coverage_assessment(databases, plan, len(relevant), cfg, semantic_used, pending)
        by_category = {name: sum(1 for r in relevant if r["category"] == name) for name in cfg["categories"]["order"]}
        return {
            "question": job.question, "pending": pending, "plan": plan, "databases": databases, "runs": runs, "records": relevant,
            "counts": {"retrieved": len(raw), "unique": len(merged), "relevant": len(relevant), "not_relevant": dropped,
                       "by_category": by_category, "core": sum(1 for r in relevant if r["context_match"] and r["category"] != "related_contemporary"),
                       "in_title": sum(1 for r in relevant if r["match_in"] == "title")},
            "coverage": coverage, "semantic": {"used": semantic_used, "name": getattr(self.semantic, "name", None)},
        }

    def _rerank(self, job: Job, records: list[dict[str, Any]]) -> bool:
        for record in records:
            record["relevance"] = record["lexical"]
        if self.semantic is None or not records:
            return False
        limit = int(self.config["run"].get("semantic_max_records", 60))
        todo = [r for r in sorted(records, key=lambda r: -r["lexical"])[:limit] if r["id"] not in job.semantic]
        if todo:
            try:
                scores = self.semantic.score(job.question, [f"{r.get('title') or ''}. {str(r.get('abstract') or '')[:1200]}" for r in todo])
            except Exception:  # noqa: BLE001 - semantic ranking is optional
                return False
            job.semantic.update({r["id"]: s for r, s in zip(todo, scores, strict=True)})
        weight = float(self.config["relevance"]["semantic_weight"])
        for record in records:
            if record["id"] in job.semantic:
                record["semantic"] = round(job.semantic[record["id"]], 4)
                record["relevance"] = round((1 - weight) * record["lexical"] + weight * max(0.0, min(1.0, job.semantic[record["id"]])), 4)
        return True

    @staticmethod
    def _databases(runs: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
        out = []
        for name in SOURCE_ORDER:
            mine = [r for r in runs if r["source"] == name]
            if not mine:
                continue
            states = {r["status"] for r in mine}
            out.append({
                "source": name, "name": mine[0]["label"], "queries": len(mine), "pages_read": sum(r["pages"] for r in mine),
                "records_returned": sum(len(r["records"]) for r in mine), "hits_reported": sum(r["total"] or 0 for r in mine),
                "exhausted": all(r["exhausted"] for r in mine if r["status"] != "error") and states != {"error"},
                "status": "error" if states == {"error"} else ("partial" if "error" in states or "partial" in states else "ok"),
                "error": next((r["error"] for r in mine if r["error"]), None),
            })
        return out


# ---- public payload -----------------------------------------------------------------------------------


def public_record(record: Mapping[str, Any]) -> dict[str, Any]:
    """Metadata only. No abstract text, no MeSH list, no raw publication types."""
    return {
        "id": record["id"], "title": record.get("title"), "year": record.get("year"), "journal": record.get("journal"),
        "authors": record.get("authors"), "doi": record.get("doi"), "pmid": record.get("pmid"), "url": record.get("url"),
        "sources": record.get("sources"), "category": record.get("category"), "study_type": record.get("design"),
        "study_type_basis": record.get("design_basis"), "population": record.get("population"),
        "matched_terms": record.get("matched_terms"), "relevance": record.get("relevance"),
        "context_match": record.get("context_match"), "match_in": record.get("match_in"),
        "abstract_available": bool(record.get("abstract")),
    }


def public_payload(snapshot: Mapping[str, Any], cfg: Mapping[str, Any] | None = None) -> dict[str, Any]:
    cfg = cfg or load_config()
    plan = snapshot["plan"]
    labels = cfg["categories"]["labels"]
    counts = snapshot["counts"]
    per_category = int(cfg["display"]["max_per_category"])   # every category keeps its best records; none is crowded out
    records = [public_record(r) for name in cfg["categories"]["order"]
               for r in [x for x in snapshot["records"] if x["category"] == name][:per_category]]
    years = [r["year"] for r in snapshot["records"] if r.get("year")]
    queries = [{"database": r["label"], "query_id": r["query_id"], "label": r["query_label"], "text": r["query_text"], "status": r["status"],
                "hits_reported": r["total"], "records_returned": len(r["records"]), "pages_read": r["pages"], "exhausted": r["exhausted"],
                "error": r["error"]} for r in snapshot["runs"]]
    return {
        "schema": SCHEMA, "question": snapshot["question"], "pending": snapshot["pending"],
        "plan": {"kind": plan["kind"], "vocabulary": plan["vocabulary"], "context_terms": plan["context_terms"],
                 "concepts": plan["concepts"],
                 "terms": [{k: t[k] for k in ("text", "role", "status", "source")} for t in plan["terms"] if t["role"] != "spelling_variant"],
                 "spelling_variant_count": sum(1 for t in plan["terms"] if t["role"] == "spelling_variant")},
        "databases": snapshot["databases"], "queries": queries,
        "counts": {**counts, "displayed": len(records), "year_min": min(years) if years else None, "year_max": max(years) if years else None},
        "categories": [{"id": name, "label": labels[name], "count": counts["by_category"].get(name, 0),
                        "note": (cfg["categories"].get("notes") or {}).get(name)} for name in cfg["categories"]["order"]],
        "records": records, "coverage": snapshot["coverage"], "semantic": snapshot["semantic"],
        "generated_by": "rules and database metadata; no language model",
        "initial_per_category": cfg["display"]["initial_per_category"],
    }
