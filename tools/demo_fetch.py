#!/usr/bin/env python3
"""Demo Europe PMC fetch for a few topics, merged with the pilot corpus, then re-indexed.

    python3 tools/demo_fetch.py --topics <topics.json> --keywords <keyword file> --pilot-corpus <dir> \
        --classical-passages <classical_passages.jsonl> --work <dir> --out <index dir> [--per-topic 150]

``topics.json`` (kept outside the repo) lists, per topic, which PART1 rows give the terms:

    {"topic": "<row name>", "kind": "single", "rows": ["<row name>"], "extra_names": [],
     "extra_keywords": [], "guard": ["Ayurveda", "Ayurvedic"]}
    {"topic": "<row> in <condition>", "kind": "pair", "rows": ["<row name>"], "y_terms": ["<condition> (<ABBR>)"]}

Query rules (fixed, the same for every topic):

* single: TITLE_ABS:(names) OR (TITLE_ABS:(row keywords) AND TITLE_ABS:(guard))
* pair:   TITLE_ABS:(names or gloss) AND TITLE_ABS:(y_terms)
* A keyword's search form is the part before a bracket; an all-capital abbreviation in the
  bracket ("(ABBR)") and an "e.g." example ("(e.g., example)") are searched as well.

Writes ``search_log.json`` (database, query, date, hit count, and a decision with reason
for every fetched record) next to the index. Nothing here is a systematic search.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "rag"))

import build_index  # noqa: E402
import keyword_mapping as km  # noqa: E402
import unified_index as ui  # noqa: E402

DATABASE = "Europe PMC REST API (webservices/rest/search, resultType=core)"


def search_terms(keyword: str) -> list[str]:
    out = [km.search_form(keyword)]
    inner = re.search(r"\(([^)]*)\)", keyword)
    if inner:
        text = inner.group(1).strip()
        if re.fullmatch(r"[A-Z][A-Z0-9-]{1,9}", text):
            out.append(text)
        example = re.match(r"e\.g\.,?\s*(.+)", text)
        if example:
            out.append(example.group(1).strip())
    return [t for t in dict.fromkeys(out) if t]


def quoted(terms: list[str]) -> str:
    return " OR ".join(f'"{t.replace(chr(34), "")}"' for t in dict.fromkeys(terms))


def with_spellings(names: list[str]) -> list[str]:
    """Each Ayurveda name plus its variants by the general rules in keyword_mapping.SPELLING_RULES."""
    return [form for name in names for form in [name, *km.spelling_variants(name)]]


def build_query(spec: dict, rows: dict[str, dict], spellings: bool = False) -> str:
    """``spellings`` applies the general spelling rules to every name of every topic (never per topic)."""
    selected = [rows[name] for name in spec["rows"]]
    names = [n for row in selected for n in row["names"]] + list(spec.get("extra_names") or [])
    if spellings:
        names = with_spellings(names)
    if spec["kind"] == "pair":
        x_side = names + [row["gloss"] for row in selected if row["gloss"]]
        y_side = [t for term in spec["y_terms"] for t in search_terms(term)]
        return f"TITLE_ABS:({quoted(x_side)}) AND TITLE_ABS:({quoted(y_side)})"
    keywords = [t for row in selected for k in row["keywords"] for t in search_terms(k)] + list(spec.get("extra_keywords") or [])
    guard = " OR ".join(spec["guard"])
    return f"TITLE_ABS:({quoted(names)}) OR (TITLE_ABS:({quoted(keywords)}) AND TITLE_ABS:({guard}))"


def hit_count(session, query: str, timeout: float) -> int | None:
    data = build_index.get_json(session, f"{build_index.EUROPE_PMC_API}/search", {"query": query, "format": "json", "pageSize": 1}, timeout)
    return data.get("hitCount")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--topics", type=Path, required=True)
    parser.add_argument("--keywords", type=Path, required=True)
    parser.add_argument("--pilot-corpus", type=Path, required=True, help="build_index-style directory with corpus.jsonl")
    parser.add_argument("--classical-passages", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--per-topic", type=int, default=150)
    parser.add_argument("--timeout", type=float, default=45.0)
    parser.add_argument("--fetch-only", action="store_true")
    parser.add_argument("--build-only", action="store_true",
                        help="Skip fetching; build from --work/merged_corpus and --work/search_log.json of an earlier run")
    parser.add_argument("--reuse-vectors", type=Path,
                        help="An earlier unified index; copy its vectors for unchanged chunks instead of re-embedding")
    parser.add_argument("--spelling-variants", action="store_true",
                        help="Add the general spelling variants (keyword_mapping.SPELLING_RULES) of every name in every topic")
    parser.add_argument("--reuse-papers", type=Path, action="append", default=[],
                        help="corpus.jsonl from an earlier run; papers with the same id are not downloaded again")
    args = parser.parse_args(argv)
    # Inputs may live in the (private) repository; fetched corpora and indexes may not.
    for path in (args.work, args.out):
        try:
            path.resolve().relative_to(ROOT)
            print(f"refusing: {path} is inside the repository")
            return 2
        except ValueError:
            pass
    pilot = {p.paper_id: p for p in build_index.load_corpus(args.pilot_corpus / "corpus.jsonl")}
    corpus_dir = args.work / "merged_corpus"
    if args.build_only:
        log = json.loads((args.work / "search_log.json").read_text(encoding="utf-8"))
        papers = build_index.load_corpus(corpus_dir / "corpus.jsonl")
    else:
        log, papers = fetch(args, pilot, corpus_dir)
    if args.fetch_only:
        return 0
    return build(args, log, papers, len(pilot), corpus_dir)


def fetch(args: argparse.Namespace, pilot: dict, corpus_dir: Path) -> tuple[dict, list]:
    specs = json.loads(args.topics.read_text(encoding="utf-8"))
    rows = {name: row for row in km.parse(args.keywords.read_text(encoding="utf-8"))["part1"] for name in row["names"]}
    merged = dict(pilot)
    reuse = {p.paper_id: p for path in args.reuse_papers for p in build_index.load_corpus(path)}
    log = {"database": DATABASE, "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "systematic": False, "note": "Demo fetch for a few topics; not a systematic search.",
           "spelling_rules": list(km.SPELLING_RULES) if args.spelling_variants else None,
           "papers_reused_from_earlier_runs": [str(p) for p in args.reuse_papers], "topics": []}
    session = build_index.build_session(build_index.DEFAULT_USER_AGENT, 5, 1.0)
    try:
        for spec in specs:
            query = build_query(spec, rows, args.spelling_variants)
            slug = re.sub(r"[^a-z0-9]+", "_", spec["topic"].lower()).strip("_")
            directory = args.work / slug
            directory.mkdir(parents=True, exist_ok=True)
            fetched_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
            hits = hit_count(session, query, args.timeout)
            papers = build_index.fetch_corpus(directory, query, args.per_topic, 100, session, args.timeout, fresh=False,
                                                  reuse=reuse)
            decisions = []
            for rank, paper in enumerate(papers, start=1):
                entry = {"rank_in_fetch": rank, "paper_id": paper.paper_id, "pmid": paper.pmid, "title": paper.title}
                if not paper.sections:
                    decisions.append({**entry, "decision": "excluded", "reason": "no abstract or licence-cleared full text"})
                elif paper.paper_id in pilot:
                    decisions.append({**entry, "decision": "included", "reason": "already in pilot corpus"})
                elif paper.paper_id in merged:
                    decisions.append({**entry, "decision": "included", "reason": "already fetched for another demo topic"})
                else:
                    merged[paper.paper_id] = paper
                    lane = ui.modern_licence(paper)
                    decisions.append({**entry, "decision": "included", "reason": f"new; licence lane {lane['status']}"})
            log["topics"].append({"topic": spec["topic"], "query": query, "fetched_at": fetched_at, "hit_count": hits,
                                  "fetched": len(papers), "cap": args.per_topic, "screening": decisions})
            print(f"{spec['topic']}: hitCount={hits}, fetched={len(papers)}")
        pinned = build_index.load_pinned_papers(ROOT / "rag" / "pinned_sources.json", session, args.timeout)
        merged.update({paper.paper_id: paper for paper in pinned})
        log["pinned_sources"] = len(pinned)
    finally:
        session.close()
    corpus_dir.mkdir(parents=True, exist_ok=True)
    papers = sorted(merged.values(), key=lambda p: p.paper_id)
    build_index.write_corpus(corpus_dir / "corpus.jsonl", papers)
    log["merged_papers"] = len(papers)
    log["pilot_papers"] = len(pilot)
    (args.work / "search_log.json").write_text(json.dumps(log, ensure_ascii=False, indent=1), encoding="utf-8")
    return log, papers


def build(args: argparse.Namespace, log: dict, papers: list, pilot_count: int, corpus_dir: Path) -> int:
    args.out.parent.mkdir(parents=True, exist_ok=True)
    config = ui.load_config()
    passages = ui.read_jsonl(args.classical_passages)
    inputs = {"classical": {"passages_sha256": ui.sha256_file(args.classical_passages)},
              "modern": {"kind": "demo_fetch_plus_pilot", "pilot_papers": pilot_count, "merged_papers": len(papers),
                         "topics": [{k: t[k] for k in ("topic", "query", "fetched_at", "hit_count", "fetched")} for t in log["topics"]],
                         "database": DATABASE, "corpus_sha256": ui.sha256_file(corpus_dir / "corpus.jsonl")}}
    classical_vectors = modern_vectors = None
    embedder = None
    if args.reuse_vectors and config["embedding"]["provider"] != "none":
        embedder = ui.make_embedder(config["embedding"])
        classical_vectors, inputs["classical"]["vectors"] = ui.vectors_with_reuse(
            args.reuse_vectors, "classical", ui.classical_chunks(passages), config, embedder)
        modern_vectors, inputs["modern"]["vectors"] = ui.vectors_with_reuse(
            args.reuse_vectors, "modern", ui.modern_chunks(papers, config["modern_chunking"]), config, embedder)
        print("vectors:", {"classical": inputs["classical"]["vectors"], "modern": inputs["modern"]["vectors"]})
    manifest = ui.build_unified_index(args.out, config, passages, papers, modern_vectors, inputs, embedder=embedder,
                                      replace=True, classical_vectors=classical_vectors)
    problems = ui.validate_manifest(args.out, config)
    (args.out.parent / f"{args.out.name}_search_log.json").write_text(json.dumps(log, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({name: info["chunk_count"] for name, info in manifest["collections"].items()}), "problems:", problems)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
