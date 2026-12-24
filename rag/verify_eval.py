"""Run the /verify claim checker over the hand-labelled pairs and report false rejects and false passes.

    python rag/verify_eval.py                      # the settings in evidence_config.json, per-pair table
    python rag/verify_eval.py --grid               # every support_basis, with and without the semantic backstop
    python rag/verify_eval.py --grid --embedder    # the same, with the index's embedder (needs sentence-transformers and the model)
    python rag/verify_eval.py --nli-dir DIR --stress   # add the NLI model (a local copy of the pinned one) and the 13 stress sentences
    python rag/verify_eval.py --json out.json      # also write the rows

The pairs (``rag/tests/data/verify_pairs.json``) were labelled by an AI agent and are not yet reviewed by a person, and
there are few of them. They can show that a change breaks or fixes a known pair. They cannot choose a threshold or
support an accuracy claim, so the report says "n of N pairs correct", false rejects and false passes, nothing more.
No network is used; ``--embedder`` loads the embedding model from the local cache or downloads it once.
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path
from typing import Any, Callable

RAG_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(RAG_DIR))

import claim_check as cc  # noqa: E402
import research_api as ra  # noqa: E402
from evidence import load_evidence_config  # noqa: E402

PAIRS = RAG_DIR / "tests" / "data" / "verify_pairs.json"


def load_pairs(path: Path = PAIRS) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def load_embedder() -> Any:
    import unified_index as ui

    index_config = json.loads((RAG_DIR / "index_config.json").read_text(encoding="utf-8"))
    return ui.make_embedder(index_config["embedding"])


def variant_config(basis: str, backstop: bool, nli_mode: str = "off") -> dict[str, Any]:
    config = copy.deepcopy(load_evidence_config())
    config["claim_check"]["support_basis"] = basis
    config["claim_check"]["semantic_backstop"] = backstop
    config["claim_check"]["nli_mode"] = nli_mode
    return config


def load_nli(model_dir: Path) -> Any:
    import nli_support

    return nli_support.OnnxNli(model_dir)


def run_variant(data: dict[str, Any], config: dict[str, Any], hook: Callable[[str, Any], float] | None,
                raw_semantic: Callable[[str, Any], float] | None = None, nli_model: Any = None,
                key: str = "pairs") -> dict[str, Any]:
    """One row per pair plus the counts. A pair is 'kept' if the checker returns its sentence."""
    import nli_support

    rows = []
    for pair in data[key]:
        sources = data["cases"][pair["case"]]["sources"]
        entailment = nli_support.entailment_hook(nli_model, max_seconds=1e9) if nli_model is not None else None
        out = ra.verify_answer(pair["sentence"], sources, language=pair["language"], semantic_support=hook, config=config,
                               entailment=entailment)
        detail = out["details"][0] if out["details"] else {}
        kept = bool(out["claims"])
        row = {
            "id": pair["id"], "kind": pair["kind"], "expected": pair["expected"], "kept": kept,
            "correct": kept == (pair["expected"] == "support"),
            "reason": detail.get("reason"), "support": detail.get("support"), "method": detail.get("method"),
            "scores": detail.get("scores"),
        }
        if raw_semantic is not None:
            cited = cc.cited_numbers(pair["sentence"])
            texts = [str(s["text"]) for s in sources if s["number"] in cited]
            row["semantic_raw"] = round(float(raw_semantic(cc.CITATION_RE.sub(" ", pair["sentence"]), texts)), 4) if texts else None
        rows.append(row)
    wrong = [r for r in rows if not r["correct"]]
    return {
        "n": len(rows), "correct": len(rows) - len(wrong),
        "false_rejects": [r["id"] for r in wrong if r["expected"] == "support"],
        "false_passes": [r["id"] for r in wrong if r["expected"] == "not_support"],
        "rows": rows,
    }


def format_rows(result: dict[str, Any]) -> str:
    lines = [f"{'id':<4} {'kind':<30} {'expected':<11} {'got':<8} {'support':>7} {'method':<9} {'sem_raw':>7}  reason"]
    for r in result["rows"]:
        support = "" if r["support"] is None else f"{r['support']:.3f}"
        raw = "" if r.get("semantic_raw") is None else f"{r['semantic_raw']:.3f}"
        flag = "  " if r["correct"] else "!!"
        lines.append(f"{flag}{r['id']:<4} {r['kind']:<30} {r['expected']:<11} {'kept' if r['kept'] else 'dropped':<8} "
                     f"{support:>7} {r['method'] or '':<9} {raw:>7}  {r['reason'] or ''}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pairs", type=Path, default=PAIRS)
    parser.add_argument("--basis", choices=cc.SUPPORT_BASES, help="override claim_check.support_basis")
    parser.add_argument("--backstop", action="store_true", help="turn claim_check.semantic_backstop on (needs --embedder)")
    parser.add_argument("--grid", action="store_true", help="every basis, backstop off and (with --embedder) on")
    parser.add_argument("--embedder", action="store_true", help="load the index's embedder for the semantic path")
    parser.add_argument("--nli-dir", type=Path, help="a local copy of the NLI model (config.json, tokenizer.json, onnx/model.onnx); needs onnxruntime")
    parser.add_argument("--nli-mode", choices=("replace", "and"), help="with --nli-dir: the mode for the single run (default replace)")
    parser.add_argument("--stress", action="store_true", help="also run the stress sentences (written after the first NLI run)")
    parser.add_argument("--json", type=Path, help="write the results as JSON")
    args = parser.parse_args(argv)

    data = load_pairs(args.pairs)
    labels = [p["expected"] for p in data["pairs"]]
    print(f"{len(labels)} pairs ({labels.count('support')} support, {labels.count('not_support')} not_support). "
          f"{data['label_status']}")
    hook = raw = None
    if args.embedder:
        try:
            hook = cc.semantic_support_from_embedder(load_embedder())
        except Exception as error:   # no sentence-transformers or no model: say so, do not guess
            print(f"semantic path NOT evaluated: {type(error).__name__}: {error}")
        raw = hook
    nli_model = None
    if args.nli_dir:
        try:
            nli_model = load_nli(args.nli_dir)
        except Exception as error:   # no onnxruntime or no model files: say so, do not guess
            print(f"NLI path NOT evaluated: {type(error).__name__}: {error}")
    base = load_evidence_config()["claim_check"]
    if args.grid:
        variants = [(basis, backstop, "off") for basis in cc.SUPPORT_BASES for backstop in ((False, True) if hook else (False,))]
        if nli_model is not None:
            variants += [("cited_text", False, "replace"), ("cited_text", False, "and")]
    else:
        nli_mode = (args.nli_mode or "replace") if nli_model is not None else "off"
        variants = [(args.basis or base.get("support_basis", "cited_text"), args.backstop or bool(base.get("semantic_backstop", False)), nli_mode)]
    results = {}
    keys = ["pairs", "stress_pairs"] if args.stress and data.get("stress_pairs") else ["pairs"]
    for basis, backstop, mode in variants:
        name = (f"basis={basis} backstop={'on' if backstop else 'off'} semantic_hook={'yes' if hook else 'no'} "
                f"nli={mode if nli_model is not None else 'off'}")
        for key in keys:
            results[name if key == "pairs" else f"{name} [stress]"] = run_variant(
                data, variant_config(basis, backstop, mode), hook, raw if key == "pairs" else None,
                nli_model if mode != "off" else None, key)
    if not args.grid:
        for name, result in results.items():
            print(f"\n{name}\n{format_rows(result)}")
    print("\nsummary (n of N pairs correct)")
    for name, result in results.items():
        print(f"  {name:<78} {result['correct']:>2} of {result['n']}  false rejects {len(result['false_rejects'])} {result['false_rejects']}  "
              f"false passes {len(result['false_passes'])} {result['false_passes']}")
    if args.json:
        args.json.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
