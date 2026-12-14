"""ANVESHA mapping guard (component 1), revised.

Two independent cheap checks on (claim, English abstract) pairs:

  A. Lexical overlap (stdlib only): fraction of claim content terms that
     appear in the passage.
  B. NLI entailment (optional): entailment / contradiction probabilities
     from a small cross-encoder NLI model running on CPU via ONNX Runtime.

Policy:
  - Both checks support the claim            -> final_guard "pass".
  - Both checks are against the claim        -> final_guard "fail".
  - The checks point in opposite directions  -> final_guard "unclear"
    (guard_status "disagreement").
  - Either check is weak or neutral          -> final_guard "unclear"
    (guard_status "weak_evidence").
  - NLI backend unavailable -> guard_status "not_evaluated", final_guard
    None. One check alone can never change a label.
  - "pass" only ALLOWS a reviewer to see a proposed label as supported. It
    never approves a mapping. Approval stays with the expert reviewer.

Revision note: the first version treated "lexical does_not_support + NLI
supports" and "lexical does_not_support + NLI contradicts" as agreement
and returned "pass". That was a bug; the cases are covered by tests now.

No accuracy claim is made here. Thresholds are defaults and must be
calibrated on the gold set. No GPU dependency: the default configuration
uses no third-party packages; the optional ONNX path uses onnxruntime
(MIT), transformers (Apache-2.0, tokenizer only) and a small NLI model.
Check the model's licence on its model card before using it.
"""

import argparse
import json
import re

STOPWORDS = {
    "a", "an", "the", "and", "or", "of", "in", "on", "to", "for", "with",
    "is", "are", "was", "were", "be", "been", "that", "this", "these",
    "those", "it", "its", "as", "by", "at", "from", "which", "we", "our",
    "not", "no", "can", "may", "also", "than", "then",
}


def tokenize(text):
    return {t for t in re.findall(r"\w+", text.lower()) if t not in STOPWORDS}


def lexical_overlap(claim, passage):
    """Score in [0, 1]: containment of claim content terms in the passage."""
    ct, pt = tokenize(claim), tokenize(passage)
    if not ct:
        return 0.0
    return len(ct & pt) / len(ct)


class NullNLI:
    """Default backend: no NLI model installed. Guard runs degraded."""

    available = False

    def score(self, premise, hypothesis):
        return None


class OnnxNLI:
    """Cross-encoder NLI on CPU via ONNX Runtime (no torch).

    Expects a local directory holding model.onnx and the tokenizer files of
    a cross-encoder NLI model (for example cross-encoder/nli-deberta-v3-small).
    Label order for cross-encoder/nli-* models: contradiction, entailment,
    neutral.
    """

    available = True
    LABELS = ["contradiction", "entailment", "neutral"]

    def __init__(self, model_dir, max_length=512):
        import numpy as np
        import onnxruntime
        from transformers import AutoTokenizer

        self.np = np
        self.session = onnxruntime.InferenceSession(
            f"{model_dir}/model.onnx", providers=["CPUExecutionProvider"]
        )
        self.tokenizer = AutoTokenizer.from_pretrained(model_dir)
        self.max_length = max_length
        self.input_names = {i.name for i in self.session.get_inputs()}

    def score(self, premise, hypothesis):
        enc = self.tokenizer(
            premise, hypothesis, truncation=True, max_length=self.max_length,
            return_tensors="np",
        )
        feed = {k: v.astype(self.np.int64) for k, v in enc.items()
                if k in self.input_names}
        logits = self.session.run(None, feed)[0][0]
        shifted = logits - logits.max()
        probs = self.np.exp(shifted) / self.np.exp(shifted).sum()
        return {label: float(p) for label, p in zip(self.LABELS, probs)}


def _lexical_verdict(score, support_thr, against_thr):
    if score >= support_thr:
        return "supports"
    if score <= against_thr:
        return "does_not_support"
    return "ambiguous"


def _nli_verdict(probs, entail_thr, contradict_thr):
    if probs is None:
        return None
    if probs["entailment"] >= entail_thr:
        return "supports"
    if probs["contradiction"] >= contradict_thr:
        return "contradicts"
    return "neutral"


def guard(claim, passage, nli=None, lex_support_thr=0.50, lex_against_thr=0.10,
          entail_thr=0.60, contradict_thr=0.60):
    lex_score = lexical_overlap(claim, passage)
    lex_v = _lexical_verdict(lex_score, lex_support_thr, lex_against_thr)
    nli_probs = nli.score(passage, claim) if nli is not None else None
    nli_v = _nli_verdict(nli_probs, entail_thr, contradict_thr)

    record = {
        "lexical": {"score": round(lex_score, 4), "verdict": lex_v},
        "nli": {"probs": nli_probs, "verdict": nli_v},
    }
    if nli_v is None:
        record["guard_status"] = "not_evaluated"
        record["final_guard"] = None
        record["warning"] = ("NLI backend unavailable; a single lexical check "
                             "alone can never change a mapping label.")
        return record

    lex_pos, lex_neg = lex_v == "supports", lex_v == "does_not_support"
    nli_pos, nli_neg = nli_v == "supports", nli_v == "contradicts"

    if (lex_pos and nli_neg) or (lex_neg and nli_pos):
        record["guard_status"] = "disagreement"
        record["final_guard"] = "unclear"
    elif lex_pos and nli_pos:
        record["guard_status"] = "agreement"
        record["final_guard"] = "pass"
    elif lex_neg and nli_neg:
        record["guard_status"] = "agreement_against"
        record["final_guard"] = "fail"
    else:
        record["guard_status"] = "weak_evidence"
        record["final_guard"] = "unclear"
    return record


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input", help="JSONL with {id, claim, passage}")
    ap.add_argument("output")
    ap.add_argument("--nli-backend", choices=["null", "onnx"], default="null")
    ap.add_argument("--nli-model", default=None,
                    help="directory with model.onnx + tokenizer (onnx backend)")
    args = ap.parse_args()

    nli = NullNLI()
    if args.nli_backend == "onnx":
        if not args.nli_model:
            raise SystemExit("--nli-model is required for the onnx backend")
        nli = OnnxNLI(args.nli_model)

    out = []
    with open(args.input, encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            rec = json.loads(line)
            res = guard(rec["claim"], rec["passage"], nli=nli)
            out.append({"id": rec.get("id"), **res})
    with open(args.output, "w", encoding="utf-8") as f:
        for rec in out:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    n_unclear = sum(1 for r in out if r.get("final_guard") == "unclear")
    print(f"guard: {len(out)} pairs, {n_unclear} routed to 'unclear', "
          f"backend={'onnx' if nli.available else 'null (degraded)'}")


if __name__ == "__main__":
    main()
