"""EXPERIMENT, not used by the product: a multilingual NLI model on the hand-labelled /verify pairs.

    python tools/verify_nli_eval.py --model-dir DIR

DIR holds a downloaded copy of ``MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7`` (MIT licence):
``config.json``, ``tokenizer.json`` and ``onnx/model.onnx``. Needs ``onnxruntime``, ``numpy`` and the ``tokenizers`` package
(none is in the product's requirements). No network is used.

Method, fixed before the first run: the premise is the cited passage as the checker sees it (title + text), the hypothesis is
the sentence without its ``[n]`` marker, and a sentence counts as supported when "entailment" is the model's top label (no tuned
threshold). "Guards then NLI" keeps every rule of ``claim_check`` that runs before the support step (citation, number,
negation, quotation, study design) and lets the model replace only the word-overlap step.

The pairs (rag/tests/data/verify_pairs.json) were labelled by an AI agent and not reviewed by a person; results are
"n of N pairs correct" with false rejects and false passes, nothing more. See docs/VERIFY_EVAL.md.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rag"))

import claim_check as cc
import research_api as ra
import verify_eval as ve

# Reasons that come from the word-overlap step itself; every other reason is a guard that runs before it.
SUPPORT_STEP = {None, "not_supported_by_cited_source", "unverifiable_cross_language"}


def load_model(model_dir: Path, threads: int = 2):
    import numpy as np
    import onnxruntime as ort
    from tokenizers import Tokenizer

    tokenizer = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=512)
    tokenizer.enable_padding()
    options = ort.SessionOptions()
    options.intra_op_num_threads = threads
    session = ort.InferenceSession(str(model_dir / "onnx" / "model.onnx"), options, providers=["CPUExecutionProvider"])
    labels = json.loads((model_dir / "config.json").read_text(encoding="utf-8"))["id2label"]

    def classify(premise: str, hypothesis: str) -> dict[str, float]:
        encoded = tokenizer.encode(premise, hypothesis)
        feed = {"input_ids": np.array([encoded.ids], dtype=np.int64), "attention_mask": np.array([encoded.attention_mask], dtype=np.int64)}
        logits = session.run(None, feed)[0][0]
        weights = np.exp(logits - logits.max())
        weights /= weights.sum()
        return {labels[str(index)]: float(weights[index]) for index in range(len(weights))}

    return classify


def score(rows: list[dict[str, Any]], decide) -> str:
    wrong = [row for row in rows if decide(row) != (row["expected"] == "support")]
    rejects = [row["id"] for row in wrong if row["expected"] == "support"]
    passes = [row["id"] for row in wrong if row["expected"] == "not_support"]
    return f"{len(rows) - len(wrong)} of {len(rows)}  false rejects {len(rejects)} {rejects}  false passes {len(passes)} {passes}"


def evaluate(pairs: list[dict[str, Any]], data: dict[str, Any], classify) -> list[dict[str, Any]]:
    rows = []
    for pair in pairs:
        sources = data["cases"][pair["case"]]["sources"]
        cited = cc.cited_numbers(pair["sentence"])
        chosen = [source for source in sources if source["number"] in cited] or sources
        premise = " ".join(f"{source.get('title') or ''}. {source['text']}".strip(". ") for source in chosen)
        probabilities = classify(premise, cc.CITATION_RE.sub(" ", pair["sentence"]).strip())
        today = ra.verify_answer(pair["sentence"], sources, language=pair["language"], config=ve.variant_config("cited_text", False))
        reason = today["details"][0].get("reason") if today["details"] else None
        rows.append({"id": pair["id"], "kind": pair["kind"], "expected": pair["expected"], "today_kept": bool(today["claims"]),
                     "guard_dropped": reason not in SUPPORT_STEP, "reason": reason, "p": probabilities,
                     "entails": max(probabilities, key=probabilities.get) == "entailment"})
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--json", type=Path, help="write the rows as JSON")
    args = parser.parse_args()
    data = ve.load_pairs()
    classify = load_model(args.model_dir)
    main_rows = evaluate(data["pairs"], data, classify)
    stress_rows = evaluate(data.get("stress_pairs", []), data, classify)
    print("main pairs")
    print("  today (word overlap, no embedder)  ", score(main_rows, lambda r: r["today_kept"]))
    print("  NLI alone                          ", score(main_rows, lambda r: r["entails"]))
    print("  guards, then NLI                   ", score(main_rows, lambda r: not r["guard_dropped"] and r["entails"]))
    if stress_rows:
        print("stress pairs (written after the first NLI run)")
        print("  today                              ", score(stress_rows, lambda r: r["today_kept"]))
        print("  guards, then NLI                   ", score(stress_rows, lambda r: not r["guard_dropped"] and r["entails"]))
    print(f"\n{'id':<4} {'kind':<34} {'expected':<11} {'today':<7} {'guard':<5} {'entail':>6} {'neutral':>7} {'contra':>6}")
    for row in main_rows + stress_rows:
        p = row["p"]
        print(f"{row['id']:<4} {row['kind']:<34} {row['expected']:<11} {'kept' if row['today_kept'] else 'drop':<7} "
              f"{'DROP' if row['guard_dropped'] else '':<5} {p['entailment']:6.3f} {p['neutral']:7.3f} {p['contradiction']:6.3f}")
    if args.json:
        args.json.write_text(json.dumps(main_rows + stress_rows, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
