"""Rank test for one PMID on a demo index (local script, outside the repo). No tuning."""
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, "/projects/sandbox/yurparam-site/rag")
import lexicon as lx  # noqa: E402
import query_rules as qr  # noqa: E402
import research_api as ra  # noqa: E402
import unified_index as ui  # noqa: E402

IDX = Path(sys.argv[1])
QUERY = sys.argv[2]
PMID = sys.argv[3]
raw = ui.open_unified_index(IDX, ui.load_config())
in_corpus = any((json.loads(line).get("citation") or {}).get("pmid") == PMID for line in open(IDX / "collections" / "modern" / "chunks.jsonl"))
hits = raw.search("modern", QUERY, top_k=50)
records = []
for hit in hits:
    chunk = hit.chunk if hasattr(hit, "chunk") else hit.record
    if chunk.get("record_id") not in [r["record_id"] for r in records]:
        records.append({"record_id": chunk.get("record_id"), "pmid": (chunk.get("citation") or {}).get("pmid") or chunk.get("pmid"),
                        "title": chunk.get("title"), "lane": chunk["licence"]["status"]})
raw_rank = next((i for i, r in enumerate(records, 1) if r["pmid"] == PMID), None)
index = ra.LaneOverrideIndex(raw, ra.current_lanes())
qc = qr.load_query_config()
# local: lexicon with the owner source (local_only); public: the Space build (owner source skipped)
lexicons = {"local": lx.Lexicon.load(Path("/projects/sandbox/lexicon_local"), qc),
            "public": lx.Lexicon.load(Path("/projects/sandbox/lexicon_build"), qc)}
cit = ra.citation_index_from_chunks(ra.classical_chunks(IDX))
out = {"index": str(IDX), "query": QUERY, "pmid": PMID, "pmid_in_index": in_corpus,
       "raw_modern_rank_top50_records": raw_rank, "raw_top5": records[:5]}
for audience in ("local", "public"):
    answer = asyncio.run(ra.answer_question(QUERY, index=index, lexicon=lexicons[audience], query_config=qc, citation_index=cit, audience=audience))
    sources = answer["sources"]
    rank = next((s["number"] for s in sources if str(s.get("pmid")) == PMID), None)
    withheld = answer.get("withheld_records") or {}
    position = next((i for i, r in enumerate(withheld.get("records") or [], 1) if str(r.get("pmid")) == PMID), None)
    out[audience] = {"rank": rank, "withheld_list_position": position, "withheld_count": withheld.get("count"),
                     "expanded_results_used": answer["meta"]["expanded_results_used"],
                     "expansions": [(e["term"], e["status"]) for e in answer["meta"]["expansions"]],
                     "gaps": answer["gaps"], "answer": answer["answer"], "n_sources": len(sources), "route": answer["meta"].get("route"),
                     "top5": [{"n": s["number"], "pmid": s.get("pmid"), "title": s["title"], "abstract_only": s.get("abstract_only")} for s in sources[:5]]}
print(json.dumps(out, ensure_ascii=False, indent=1))
