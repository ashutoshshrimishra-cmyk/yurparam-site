"""Optional NLI check for /verify: does the cited passage entail the sentence? (D-103, docs/VERIFY_EVAL.md)

Off unless ``claim_check.nli_mode`` is "replace" or "and" in evidence_config.json AND the caller passes the hook from
``entailment_hook``. The model is a multilingual NLI classifier run with onnxruntime on CPU. Nothing here is imported by
the rest of the product unless the switch is on, so onnxruntime and tokenizers are optional.

The rule is the one that was measured, with no tuned threshold: a sentence is entailed when "entailment" is the model's top
label. That rule is uncalibrated and the pairs it was measured on were labelled by an AI agent, not a person.

Failing closed: if the model is not loaded, a passage is too long to check, or the time budget is spent, the hook answers
``{"skipped": why}`` and claim_check drops the sentence with reason ``nli_not_run`` instead of falling back to the weaker check.
"""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

LABELS = ("entailment", "neutral", "contradiction")
SENTENCE_SPLIT = re.compile(r"(?<=[.!?।;])\s+|\n+")


def pack_windows(sentences: Sequence[str], sizes: Sequence[int], limit: int) -> list[list[str]]:
    """Group consecutive sentences into windows whose token sizes add up to at most ``limit``.

    A sentence larger than ``limit`` gets a window of its own (the tokenizer truncates it). Order is kept.
    """
    windows: list[list[str]] = []
    current: list[str] = []
    used = 0
    for sentence, size in zip(sentences, sizes, strict=True):
        if current and used + size > limit:
            windows.append(current)
            current, used = [], 0
        current.append(sentence)
        used += size
    if current:
        windows.append(current)
    return windows


class OnnxNli:
    """A multilingual NLI classifier from a local folder: ``config.json``, ``tokenizer.json``, ``onnx/model.onnx``."""

    def __init__(self, model_dir: str | Path, *, threads: int = 2, max_tokens: int = 512, max_windows: int = 4,
                 onnx_file: str = "onnx/model.onnx") -> None:
        import json

        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer

        folder = Path(model_dir)
        self._np = np
        self.max_tokens = int(max_tokens)
        self.max_windows = int(max_windows)
        self.tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=self.max_tokens)
        self.tokenizer.enable_padding()
        options = ort.SessionOptions()
        options.intra_op_num_threads = int(threads)
        self.session = ort.InferenceSession(str(folder / onnx_file), options, providers=["CPUExecutionProvider"])
        names = json.loads((folder / "config.json").read_text(encoding="utf-8"))["id2label"]
        self.labels = [str(names[str(index)]).lower() for index in range(len(names))]
        if sorted(self.labels) != sorted(LABELS):
            raise ValueError(f"unexpected NLI labels {self.labels}")

    def classify(self, premise: str, hypothesis: str) -> dict[str, float]:
        np = self._np
        encoded = self.tokenizer.encode(premise, hypothesis)
        feed = {"input_ids": np.array([encoded.ids], dtype=np.int64), "attention_mask": np.array([encoded.attention_mask], dtype=np.int64)}
        logits = self.session.run(None, feed)[0][0]
        weights = np.exp(logits - logits.max())
        weights /= weights.sum()
        return {label: float(weights[index]) for index, label in enumerate(self.labels)}

    def _size(self, text: str) -> int:
        return len(self.tokenizer.encode(text, add_special_tokens=False).ids)

    def windows(self, premise: str, hypothesis: str) -> list[str]:
        """The premise as one text if the pair fits, else consecutive sentences packed into windows that fit."""
        room = self.max_tokens - self._size(hypothesis) - 8   # special tokens
        if self._size(premise) <= room:
            return [premise]
        sentences = [part.strip() for part in SENTENCE_SPLIT.split(premise) if part.strip()]
        return [" ".join(window) for window in pack_windows(sentences, [self._size(s) for s in sentences], max(room, 32))]


def entailment_hook(model: OnnxNli | None, *, max_seconds: float, clock: Callable[[], float] = time.monotonic) -> Callable[[str, str], Mapping[str, Any]]:
    """The function ``verify_claims`` calls: ``(premise, hypothesis)`` → probabilities, or ``{"skipped": why}``.

    One hook per request: the time budget starts when it is made and is shared by every sentence of that request.
    A premise longer than the model takes is checked in windows and the window with the highest entailment decides; more
    windows than ``max_windows`` is skipped, not truncated.
    """
    deadline = clock() + float(max_seconds)

    def check(premise: str, hypothesis: str) -> Mapping[str, Any]:
        if model is None:
            return {"skipped": "model_not_loaded"}
        windows = model.windows(premise, hypothesis)
        if len(windows) > model.max_windows:
            return {"skipped": "passage_too_long"}
        best: dict[str, float] | None = None
        for window in windows:
            if clock() > deadline:
                return {"skipped": "time_budget"}
            probabilities = model.classify(window, hypothesis)
            if best is None or probabilities["entailment"] > best["entailment"]:
                best = probabilities
        return best or {"skipped": "empty_premise"}

    return check


def is_entailed(probabilities: Mapping[str, float]) -> bool:
    """The measured rule: entailment is the top label."""
    return max(LABELS, key=lambda label: probabilities.get(label, 0.0)) == "entailment"


def load_from_config(settings: Mapping[str, Any]) -> OnnxNli:
    """Download the pinned model files (config.json, tokenizer.json and the ONNX file only) and open them."""
    from huggingface_hub import snapshot_download

    onnx_file = str(settings.get("onnx_file", "onnx/model.onnx"))
    folder = snapshot_download(str(settings["model_id"]), revision=str(settings["revision"]),
                               allow_patterns=["config.json", "tokenizer.json", onnx_file])
    return OnnxNli(folder, threads=int(settings.get("threads", 2)), max_tokens=int(settings.get("max_tokens", 512)),
                   max_windows=int(settings.get("max_windows", 4)), onnx_file=onnx_file)
