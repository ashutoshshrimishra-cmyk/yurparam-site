#!/usr/bin/env python3
"""Count what the index actually holds for one topic and write an evidence map.
Every number here is a count of records. Nothing is estimated or generated."""
import argparse
import json
import re
import unicodedata
from collections import Counter

BRANCHES = [
    ("concept", "Concept and classification", ["classification", "definition", "types of", "bheda", "lakṣaṇa", "laksana"]),
    ("causes", "Causes and mechanisms", ["cause", "aetiolog", "etiolog", "mechanism", "nidāna", "nidana", "hetu"]),
    ("physiology", "Physiology", ["physiolog", "doṣa", "dosha", "agni", "srotas", "ojas", "circadian"]),
    ("assessment", "Assessment and diagnosis", ["diagnos", "assessment", "questionnaire", "scale", "parīkṣā", "pariksa", "polysomnograph"]),
    ("disorders", "Disorders and applications", ["disorder", "disease", "roga", "vyādhi", "vyadhi", "syndrome"]),
    ("interventions", "Interventions", ["treatment", "therap", "cikitsā", "chikitsa", "rasāyana", "rasayana", "pañcakarma", "panchakarma", "abhyaṅga", "abhyanga", "herb", "auṣadha", "formulation"]),
    ("outcomes", "Clinical outcomes", ["outcome", "efficacy", "improv", "score", "quality of life", "reduction"]),
]

def fold(s):
    s = unicodedata.normalize("NFKD", str(s or "")).lower()
    return "".join(c for c in s if not unicodedata.combining(c))

def rows(path):
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                yield json.loads(line)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--topic", required=True)
    ap.add_argument("--slug", required=True)
    ap.add_argument("--terms", required=True, help="comma separated, IAST and English")
    ap.add_argument("--classical", required=True)
    ap.add_argument("--modern", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    terms = [fold(t) for t in a.terms.split(",") if t.strip()]
    hit = lambda text: any(t in text for t in terms)

    cls_hits, mod_hits = [], []
    for r in rows(a.classical):
        blob = fold(r.get("text", "")) + " " + fold((r.get("citation") or {}).get("title", ""))
        if hit(blob):
            cls_hits.append(r)
    for r in rows(a.modern):
        c = r.get("citation") or {}
        blob = fold(r.get("text", "")) + " " + fold(c.get("title", ""))
        if hit(blob):
            mod_hits.append(r)

    papers = {}
    for r in mod_hits:
        c = r.get("citation") or {}
        papers.setdefault(r.get("record_id"), c)

    def study_kind(c):
        t = fold(c.get("title", ""))
        if re.search(r"meta-analys|systematic review", t): return "Systematic review or meta-analysis"
        if re.search(r"randomi[sz]ed controlled|randomi[sz]ed trial|\brct\b", t): return "Randomized controlled trial"
        if re.search(r"clinical trial|controlled trial", t): return "Controlled clinical trial"
        if re.search(r"cohort|cross-sectional|observational|case-control|survey", t): return "Observational study"
        if re.search(r"in vitro|in vivo|animal|rats?\b|mice|preclinical|molecular docking", t): return "Preclinical or experimental"
        if re.search(r"case report|case series", t): return "Case report or series"
        if re.search(r"review|overview|perspective", t): return "Review"
        return "Other"

    types = Counter(study_kind(c) for c in papers.values())
    study_types = [{"label": str(k), "n": v} for k, v in types.most_common()]

    branches = []
    for bid, label, keys in BRANCHES:
        keys_f = [fold(k) for k in keys]
        cmatch = [r for r in cls_hits if any(k in fold(r.get("text", "")) for k in keys_f)]
        mmatch = {r.get("record_id") for r in mod_hits
                  if any(k in fold(r.get("text", "")) + " " + fold((r.get("citation") or {}).get("title", "")) for k in keys_f)}
        if not cmatch and not mmatch:
            continue
        branches.append({
            "id": bid, "label": label,
            "classical": len(cmatch), "modern": len(mmatch), "children": [],
            "records": {
                "classical": [str((r.get("citation") or {}).get("reference") or r.get("chunk_id"))[:60] for r in cmatch[:8]],
                "modern": [str((papers.get(x) or {}).get("pmid") or x)[:40] for x in list(mmatch)[:8]],
            },
        })

    rct = sum(v for k, v in types.items() if re.search(r"random|systematic|meta-analys", str(k), re.I))
    gaps = []
    if not cls_hits:
        gaps.append({"statement": "No classical passage was retrieved for this topic.", "kind": "candidate"})
    if rct == 0 and papers:
        gaps.append({"statement": "No retrieved study is labelled a randomized controlled trial, systematic review or meta-analysis.", "kind": "candidate"})
    for b in branches:
        if b["classical"] and not b["modern"]:
            gaps.append({"statement": f"{b['label']}: classical passages were retrieved but no modern study was.", "kind": "candidate"})

    out = {
        "topic": a.topic, "slug": a.slug, "terms": a.terms.split(","),
        "counts": {"classical": len(cls_hits), "modern": len(papers), "total": len(cls_hits) + len(papers)},
        "study_types": study_types,
        "branches": branches,
        "gaps": gaps,
        "questions": [],
        "insights": [
            f"The index holds {len(cls_hits)} classical passages and {len(papers)} research records for this topic.",
            f"{rct} of {len(papers)} records are labelled a randomized controlled trial, systematic review or meta-analysis." if papers else "No research record was retrieved for this topic.",
        ],
        "source": "counted from the ANVESHA index; thresholds uncalibrated",
    }
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print("likha:", a.out, "| classical:", len(cls_hits), "| papers:", len(papers), "| branches:", len(branches))

main()
