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

Revision 2 (owner review, 2026-12-15):
  - Each item gets its own permutations: the RNG seed is a SHA-256 hash of
    the item id and the seed number (stable across Python runs; the built-in
    hash() is salted per process and is not used).
  - The original order is never used as a "shuffle", and a permutation is
    used at most once per item. An item with k options has only k! - 1
    usable permutations, so a 2-option item gets one permutation even with
    5 seeds. The number actually used is reported per item, and the flip
    fraction is divided by it.
  - seeds must be at least 1; items need at least 2 options.
"""

import argparse
import hashlib
import importlib
import json
import math
import random

MAX_DRAWS = 1000   # draws per (item, seed) before giving up on finding a new permutation


def item_seed(item_id, seed):
    """Stable 64-bit seed from the item id and a seed number."""
    digest = hashlib.sha256(f"{item_id}\x1f{seed}".encode("utf-8")).hexdigest()
    return int(digest[:16], 16)


def item_permutations(options, item_id, seeds, base_seed):
    """Up to ``seeds`` distinct permutations of ``options``, never the original order.

    Returns a list of (seed_number, permuted_options, rng_seed).
    """
    original = tuple(options)
    available = math.factorial(len(options)) - 1
    seen, out = set(), []
    for s in range(seeds):
        if len(seen) >= available:
            break
        rng_seed = item_seed(item_id, base_seed + 1000 + s)
        rng = random.Random(rng_seed)
        for _ in range(MAX_DRAWS):
            perm = list(options)
            rng.shuffle(perm)
            key = tuple(perm)
            if key != original and key not in seen:
                seen.add(key)
                out.append((s, perm, rng_seed))
                break
    return out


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
    if not isinstance(seeds, int) or seeds < 1:
        raise ValueError(f"seeds must be an integer of at least 1 (got {seeds!r})")
    for it in items:
        if len(it["options"]) < 2:
            raise ValueError(f"item {it.get('id')}: needs at least 2 options to shuffle")
        if len(set(it["options"])) != len(it["options"]):
            raise ValueError(f"item {it.get('id')}: duplicate option texts")
    baseline = {it["id"]: answer_fn(it, random.Random(item_seed(it["id"], base_seed))) for it in items}
    flips = {it["id"]: 0 for it in items}
    used = {it["id"]: 0 for it in items}
    for it in items:
        for _, opts, rng_seed in item_permutations(it["options"], it["id"], seeds, base_seed):
            used[it["id"]] += 1
            chosen = answer_fn(dict(it, options=opts), random.Random(rng_seed))
            if chosen != baseline[it["id"]]:
                flips[it["id"]] += 1
    n = len(items)
    flipped = sum(1 for v in flips.values() if v > 0)
    total_used = sum(used.values())
    return {
        "metric": "option-order flip rate (position invariance only)",
        "n_items": n,
        "n_seeds": seeds,
        "items_flipped": flipped,
        "flip_rate": round(flipped / n, 4) if n else 0.0,
        "mean_flip_fraction": round(sum(flips.values()) / total_used, 4) if total_used else 0.0,
        "per_item_flips_out_of_seeds": flips,
        "per_item_permutations_used": used,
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
    if args.seeds < 1:
        ap.error(f"--seeds must be at least 1 (got {args.seeds})")
    with open(args.input, encoding="utf-8") as f:
        items = [json.loads(line) for line in f if line.strip()]
    report = run(items, load_backend(args.backend), args.seeds, args.base_seed)
    report["backend"] = args.backend
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
