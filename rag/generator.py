"""Pluggable summary generator (M5). Optional; disabled by default.

The generator only sees 2-3 numbered, already-retrieved, licence-cleared source cards,
trimmed to the context limit (2048 tokens by default). Study type, caution lines and
PMID/DOI come from metadata (``evidence.py`` / card citations), not from the model. Every
answer goes through ``claim_check.verify_claims``; on any failure the response falls back
to source cards (retrieval-only). Tokens are read only from environment variables.
"""

from __future__ import annotations

import asyncio
import json
import os
import threading
import time
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol, Sequence
from urllib.parse import urlparse

import requests

import research_prompt as rp
from claim_check import verify_claims

DEFAULT_CONFIG = Path(__file__).with_name("generator_config.json")


class Generator(Protocol):
    def describe(self) -> dict[str, Any]: ...

    def count_tokens(self, text: str) -> int: ...

    def render(self, messages: Sequence[Mapping[str, str]]) -> str: ...

    def generate(self, prompt: str, max_new_tokens: int, temperature: float) -> str: ...


class GeneratorUnavailable(RuntimeError):
    pass


def load_generator_config(path: Path = DEFAULT_CONFIG) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def load_system_prompt(settings: Mapping[str, Any]) -> str | None:
    path = os.environ.get(str(settings.get("file_env") or ""), "")
    if not path:
        if settings.get("required"):
            raise GeneratorUnavailable(f"system prompt file not set ({settings.get('file_env')})")
        return None
    data = Path(path).read_text(encoding="utf-8")
    if path.endswith(".json"):
        value = json.loads(data)
        for key in str(settings.get("json_key") or "system_prompt").split("."):
            value = value.get(key) if isinstance(value, dict) else None
        if not isinstance(value, str) or not value.strip():
            raise GeneratorUnavailable(f"key {settings.get('json_key')!r} not found in {path}")
        return value
    return data


def patch_base_config(raw: Mapping[str, Any], patch: Mapping[str, Any]) -> dict[str, Any]:
    config = {key: value for key, value in raw.items() if key not in set(patch.get("remove", []))}
    config.update(patch.get("set", {}))
    return config


def numbered_sources(cards: Sequence[Mapping[str, Any]], max_sources: int, max_chars: int) -> list[dict[str, Any]]:
    sources = []
    for card in cards[:max_sources]:
        sources.append(
            {
                "number": len(sources) + 1,
                "chunk_id": card["chunk_id"],
                "collection": card.get("collection"),
                "title": card.get("title"),
                "text": str(card.get("text") or "")[:max_chars],
                "citation": card.get("citation"),
                "reference": card.get("reference"),
                "evidence": card.get("evidence"),
            }
        )
    return sources


def build_prompt(question: str, sources: Sequence[Mapping[str, Any]], system_prompt: str | None = None) -> str:
    """Plain rendering (no tokenizer); kept for tests and remote generators."""
    return rp.render(rp.build_messages(question, sources, system_prompt))


class LocalPeftGenerator:
    """Base model + LoRA adapter, loaded lazily on first use (never at import)."""

    _lock = threading.Lock()

    def __init__(self, config: Mapping[str, Any]) -> None:
        self.config = config
        self.adapter = dict(config["adapter"])
        self._model = None
        self._tokenizer = None
        self.system_prompt = load_system_prompt(config.get("system_prompt") or {})

    def describe(self) -> dict[str, Any]:
        return {
            "provider": "local_peft",
            "adapter": f"{self.adapter.get('hf_repo_id')}/{self.adapter.get('subfolder')}",
            "revision": self.adapter.get("revision"),
            "base_model_id": self.adapter.get("base_model_id"),
        }

    def _token(self) -> str | None:
        return os.environ.get(str(self.adapter.get("token_env") or "HF_TOKEN")) or None

    def _adapter_dir(self) -> Path:
        local = os.environ.get(str(self.adapter.get("local_path_env") or ""), "")
        if local:
            path = Path(local)
        else:
            try:
                from huggingface_hub import snapshot_download
            except ImportError as error:
                raise GeneratorUnavailable("huggingface-hub is required") from error
            subfolder = str(self.adapter["subfolder"]).strip("/")
            root = snapshot_download(
                repo_id=self.adapter["hf_repo_id"],
                revision=self.adapter.get("revision"),
                allow_patterns=[f"{subfolder}/*"],
                token=self._token(),
            )
            path = Path(root) / subfolder
        if not (path / "adapter_config.json").is_file():
            raise GeneratorUnavailable(f"adapter_config.json not found under {path}")
        return path

    def _load(self) -> None:
        with self._lock:
            if self._model is not None:
                return
            try:
                import torch
                from peft import PeftModel
                from transformers import AutoModelForCausalLM, AutoTokenizer, LlamaConfig
            except ImportError as error:
                raise GeneratorUnavailable("Install torch, transformers and peft to use the local adapter") from error
            adapter_dir = self._adapter_dir()
            base = self.adapter.get("base_model_id") or json.loads((adapter_dir / "adapter_config.json").read_text())["base_model_name_or_path"]
            token = self._token()
            from huggingface_hub import hf_hub_download

            raw = json.loads(Path(hf_hub_download(base, "config.json", token=token)).read_text(encoding="utf-8"))
            base_config = LlamaConfig.from_dict(patch_base_config(raw, self.adapter.get("base_config_patch") or {}))
            kwargs: dict[str, Any] = {"config": base_config, "token": token, "dtype": torch.float16 if torch.cuda.is_available() else torch.float32}
            if self.adapter.get("load_in_4bit"):
                from transformers import BitsAndBytesConfig

                kwargs["quantization_config"] = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_compute_dtype=torch.float16)
            if torch.cuda.is_available():
                kwargs["device_map"] = self.adapter.get("device_map") or "auto"
            self._tokenizer = AutoTokenizer.from_pretrained(base, token=token)
            model = AutoModelForCausalLM.from_pretrained(base, **kwargs)
            self._model = PeftModel.from_pretrained(model, str(adapter_dir)).eval()

    def count_tokens(self, text: str) -> int:
        self._load()
        return len(self._tokenizer(text)["input_ids"])

    def render(self, messages: Sequence[Mapping[str, str]]) -> str:
        self._load()
        return rp.render(messages, self._tokenizer)

    def generate(self, prompt: str, max_new_tokens: int, temperature: float) -> str:
        import torch

        self._load()
        # The rendered prompt already holds the chat template's special tokens.
        inputs = self._tokenizer(prompt, return_tensors="pt", add_special_tokens=False).to(self._model.device)
        inputs.pop("token_type_ids", None)
        eos = self._tokenizer.eos_token_id
        # Stop at end-of-sequence: without it the research Space kept writing after the answer.
        kwargs: dict[str, Any] = {"max_new_tokens": max_new_tokens, "do_sample": temperature > 0, "eos_token_id": eos,
                                  "pad_token_id": self._tokenizer.pad_token_id if self._tokenizer.pad_token_id is not None else eos}
        if temperature > 0:
            kwargs["temperature"] = temperature
        with torch.no_grad():
            output = self._model.generate(**inputs, **kwargs)
        return self._tokenizer.decode(output[0][inputs["input_ids"].shape[1]:], skip_special_tokens=True)


class OpenAICompatibleGenerator:
    """Any server exposing /v1/chat/completions (vLLM, TGI, a Kaggle/Colab tunnel). Secrets from env only."""

    def __init__(self, config: Mapping[str, Any]) -> None:
        settings = config["openai_compatible"]
        self.base_url = os.environ.get(settings["base_url_env"], "").rstrip("/")
        self.api_key = os.environ.get(settings["api_key_env"], "")
        self.model = settings["model"]
        self.timeout = float(config["generation"]["timeout_ms"]) / 1000
        self.system_prompt = load_system_prompt(config.get("system_prompt") or {})

    def describe(self) -> dict[str, Any]:
        return {"provider": "openai_compatible", "model": self.model, "configured": bool(self.base_url)}

    def count_tokens(self, text: str) -> int:
        # Conservative estimate without the remote tokenizer: ~3 characters per token.
        return len(text) // 3 + 1

    def render(self, messages: Sequence[Mapping[str, str]]) -> str:
        return json.dumps(list(messages), ensure_ascii=False)

    def generate(self, prompt: str, max_new_tokens: int, temperature: float) -> str:
        if not (self.base_url.startswith("https://") or self.base_url.startswith("http://127.0.0.1")):
            raise GeneratorUnavailable("Generator URL must be https (or local)")
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        response = requests.post(
            f"{self.base_url}/v1/chat/completions",
            json={"model": self.model, "messages": json.loads(prompt), "max_tokens": max_new_tokens, "temperature": temperature},
            headers=headers,
            timeout=self.timeout,
        )
        response.raise_for_status()
        return str(response.json()["choices"][0]["message"]["content"])


class GradioSpaceGenerator:
    """The research Space (``app_research.py``, Gradio, ZeroGPU): endpoint ``research(question, sources)``.

    The Space adds its own training system prompt, so only the question and the numbered source block are
    sent; the layout must be ``v2_single_user``. Any error, including an exhausted ZeroGPU quota (an
    ``error`` event or ``data: null``), raises, and the caller falls back to retrieval-only. The Hugging
    Face token is read from the environment and sent only to ``*.hf.space``.
    """

    def __init__(self, config: Mapping[str, Any]) -> None:
        settings = config["gradio_space"]
        if str(config["generation"].get("prompt_layout")) != "v2_single_user":
            raise GeneratorUnavailable("gradio_space needs generation.prompt_layout = v2_single_user")
        self.base_url = os.environ.get(settings["base_url_env"], "").strip().rstrip("/")
        if not self.base_url:
            raise GeneratorUnavailable(f"generator Space URL not set ({settings['base_url_env']})")
        parsed = urlparse(self.base_url)
        local = parsed.scheme == "http" and parsed.hostname in {"127.0.0.1", "localhost"}
        if not (local or (parsed.scheme == "https" and parsed.hostname)):
            raise GeneratorUnavailable("generator Space URL must be https (or local)")
        self.token = os.environ.get(settings["token_env"], "").strip() if (parsed.hostname or "").endswith(".hf.space") else ""
        self.api_name = str(settings["api_name"]).strip("/")
        self.timeout = float(config["generation"]["timeout_ms"]) / 1000
        self.system_prompt = None   # the Space owns its system prompt

    def describe(self) -> dict[str, Any]:
        return {"provider": "gradio_space", "api_name": self.api_name, "configured": True}

    def count_tokens(self, text: str) -> int:
        return len(text) // 3 + 1   # conservative, no tokenizer here

    def render(self, messages: Sequence[Mapping[str, str]]) -> str:
        if len(messages) != 1 or messages[0].get("role") != "user":
            raise GeneratorUnavailable("gradio_space expects one user message (v2_single_user)")
        return str(messages[0]["content"])

    def generate(self, prompt: str, max_new_tokens: int, temperature: float) -> str:
        head, separator, question = prompt.rpartition("\n\nQuestion: ")
        _, marker, sources = head.partition("Sources:\n")
        if not (separator and marker):
            raise GeneratorUnavailable("prompt is not in the v2_single_user layout")
        deadline = time.monotonic() + self.timeout
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        url = f"{self.base_url}/gradio_api/call/{self.api_name}"
        started = requests.post(url, json={"data": [question.strip(), sources.strip()]}, headers=headers, timeout=self.timeout)
        started.raise_for_status()
        event_id = started.json().get("event_id")
        if not isinstance(event_id, str) or not event_id:
            raise GeneratorUnavailable("Space returned no event id")
        event = None
        with requests.get(f"{url}/{event_id}", headers=headers, stream=True, timeout=max(1.0, deadline - time.monotonic())) as stream:
            stream.raise_for_status()
            for raw in stream.iter_lines(decode_unicode=True):
                if time.monotonic() > deadline:
                    raise TimeoutError("generator Space did not finish in time")
                if raw.startswith("event:"):
                    event = raw[6:].strip()
                elif raw.startswith("data:") and event == "complete":
                    value = json.loads(raw[5:].strip())
                    if isinstance(value, list) and value and isinstance(value[0], str) and value[0].strip():
                        return value[0].strip()
                    raise GeneratorUnavailable("Space returned no text")
                elif raw.startswith("data:") and event == "error":
                    raise GeneratorUnavailable("Space reported an error (for example, ZeroGPU quota used up)")
        raise GeneratorUnavailable("Space stream ended without an answer")


def make_generator(config: Mapping[str, Any]) -> Generator | None:
    """None when disabled. A provider that cannot start raises GeneratorUnavailable."""
    if not config.get("enabled") or config.get("provider") == "none":
        return None
    if config["provider"] == "local_peft":
        return LocalPeftGenerator(config)
    if config["provider"] == "openai_compatible":
        return OpenAICompatibleGenerator(config)
    if config["provider"] == "gradio_space":
        return GradioSpaceGenerator(config)
    raise ValueError(f"Unknown generator provider {config['provider']!r}")


def safe_make_generator(config: Mapping[str, Any]) -> tuple[Generator | None, str | None]:
    """Start-up helper: (generator, None) or (None, reason) — never raises, so the site stays up."""
    try:
        return make_generator(config), None
    except (GeneratorUnavailable, ValueError, OSError) as error:
        return None, f"{type(error).__name__}: {error}"


def _prepare(question: str, sources: list[dict[str, Any]], generator: Generator, settings: Mapping[str, Any]) -> tuple[str, list[dict[str, Any]], dict[str, Any]]:
    system_prompt = getattr(generator, "system_prompt", None)
    layout = str(settings.get("prompt_layout") or "fenced")
    fitted, report = rp.fit_sources(
        question, sources, system_prompt, generator.count_tokens, None,
        context_limit=int(settings["context_limit_tokens"]), answer_tokens=int(settings["max_new_tokens"]),
        max_sources=int(settings["max_sources"]), layout=layout,
    )
    # rp.fit_sources renders without a tokenizer; re-check with the generator's own template.
    prompt = generator.render(rp.build_messages(question, fitted, system_prompt, layout))
    while fitted and generator.count_tokens(prompt) > int(settings["context_limit_tokens"]) - int(settings["max_new_tokens"]):
        fitted = fitted[:-1]
        prompt = generator.render(rp.build_messages(question, fitted, system_prompt, layout))
    report["prompt_tokens"] = generator.count_tokens(prompt) if fitted else None
    report["sources_used"] = len(fitted)
    report["prompt_layout"] = layout
    return prompt, fitted, report


async def summarise(
    question: str,
    cards: Sequence[Mapping[str, Any]],
    generator: Generator | None,
    config: Mapping[str, Any],
    claim_language: str | None = None,
    semantic_support: Callable[[str, Sequence[str]], float] | None = None,
) -> dict[str, Any]:
    """Generate, then verify every claim. Any failure returns source cards only."""
    settings = config["generation"]
    sources = numbered_sources(cards, int(settings["max_sources"]), int(settings["max_source_chars"]))
    if generator is None:
        return {"enabled": False, "mode": "source_cards_only", "reason": "generator disabled", "sources": []}
    if not sources:
        return {"enabled": True, "mode": "source_cards_only", "reason": "no cleared sources to summarise", "sources": []}
    timeout = float(settings["timeout_ms"]) / 1000
    try:
        prompt, fitted, context = await asyncio.wait_for(asyncio.to_thread(_prepare, question, sources, generator, settings), timeout)
        if not fitted:
            return {"enabled": True, "mode": "source_cards_only", "reason": "sources do not fit the context limit", "sources": []}
        text = await asyncio.wait_for(
            asyncio.to_thread(generator.generate, prompt, int(settings["max_new_tokens"]), float(settings["temperature"])), timeout
        )
    except asyncio.TimeoutError:
        return {"enabled": True, "mode": "source_cards_only", "reason": "generator timeout", "sources": []}
    except Exception as error:  # noqa: BLE001 - fall back to retrieval-only on any failure
        return {"enabled": True, "mode": "source_cards_only", "reason": f"generator error: {type(error).__name__}", "sources": []}
    verified = verify_claims(text, fitted, claim_language=claim_language, semantic_support=semantic_support)
    return {
        "enabled": True,
        "generator": generator.describe(),
        "context": context,
        "sources": [{"number": s["number"], "chunk_id": s["chunk_id"]} for s in fitted],
        **verified,
    }
