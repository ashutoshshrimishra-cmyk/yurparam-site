"""ANVESHA option-order stability test (component 2), lightly revised.

On MCQ items, shuffle option order with several seeds and report how often
the chosen answer changes. This measures POSITION INVARIANCE (consistency),
not accuracy. Accuracy against the answer key is deliberately not computed.

Backends are pluggable. Two deterministic stdlib mocks ship for harness
validation:
  stable     : answers the option containing the marker "[correct]"
               (expected flip rate 0.0)
  positional : always answers whatever is in position A
               (expected flip rate close to 1.0 with enough items and seeds)
A real backend is a module exposing  answer(item, rng) -> option TEXT,
where the returned text must equal one of item["options"] exactly.

Revision note: duplicate option texts are now rejected (they make the
comparison ambiguous), and the mean per-item flip fraction is reported too.
"""

import argparse
import importlib
import json
import random


def stable_answer(item, rng):
    for opt in item["options"]:
        if "[correct]" in opt:
            return opt
    return item["options"][0]


def positional_answer(item, rng):
    return item["options"][0]


BACKENDS = {"stable": stable_answer, "positional": positional_answer}


def load_backend(spec):
    if spec in BACKENDS:
        return BACKENDS[spec]
    module_name, _, attr = spec.partition(":")
    return getattr(importlib.import_module(module_name), attr or "answer")


def run(items, answer_fn, seeds=5, base_seed=20261215):
    for it in items:
        if len(set(it["options"])) != len(it["options"]):
            raise ValueError(f"item {it.get('id')}: duplicate option texts")
    baseline = {it["id"]: answer_fn(it, random.Random(base_seed)) for it in items}
    flips = {it["id"]: 0 for it in items}
    for s in range(seeds):
        for it in items:
            opts = list(it["options"])
            random.Random(base_seed + 1000 + s).shuffle(opts)
            chosen = answer_fn(dict(it, options=opts), random.Random(base_seed + 1000 + s))
            if chosen != baseline[it["id"]]:
                flips[it["id"]] += 1
    n = len(items)
    flipped = sum(1 for v in flips.values() if v > 0)
    return {
        "metric": "option-order flip rate (position invariance only)",
        "n_items": n,
        "n_seeds": seeds,
        "items_flipped": flipped,
        "flip_rate": round(flipped / n, 4) if n else 0.0,
        "mean_flip_fraction": round(sum(flips.values()) / (n * seeds), 4) if n else 0.0,
        "per_item_flips_out_of_seeds": flips,
        "note": ("Consistency measurement only. It is NOT an accuracy measure "
                 "and supports no accuracy claim."),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input", help="JSONL with {id, question, options}")
    ap.add_argument("--backend", default="stable",
                    help="'stable', 'positional', or 'module:function'")
    ap.add_argument("--seeds", type=int, default=5)
    ap.add_argument("--base-seed", type=int, default=20261215)
    args = ap.parse_args()
    with open(args.input, encoding="utf-8") as f:
        items = [json.loads(line) for line in f if line.strip()]
    report = run(items, load_backend(args.backend), args.seeds, args.base_seed)
    report["backend"] = args.backend
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
