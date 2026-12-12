# %% [markdown]
# # AyurParam research adapter v3 — T4 training (QLoRA), Colab or Kaggle
#
# Run cell by cell (GPU: T4). Nothing here is public: the HF repo stays private, the token
# comes from Colab Secrets / Kaggle Secrets (`HF_TOKEN`), and only `research_v3/…` paths are
# written (v2 is never touched).
#
# Order: setup → secrets → data + schema check → doctor-keyword guard → oversample (train
# only) → model → train (checkpoint every 25 steps to HF, resumable) → pick checkpoint on
# VAL → final v3 adapter → TEST once: v2 and v3, same questions, same scorer → report.
#
# MODE = "data_check" runs on CPU only (Kaggle Accelerator None): data, schema, doctor-keyword
# guard and oversampling counts, no model. Then MODE = "smoke" on GPU (tiny run, every step),
# then MODE = "full".

# %%
import os
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

MODE = "data_check"   # "data_check" (CPU) → "eval_only" (GPU, v2 baseline on VAL, no training) → "smoke" → "full"
IN_COLAB = "google.colab" in sys.modules
IN_KAGGLE = bool(os.environ.get("KAGGLE_KERNEL_RUN_TYPE"))
if IN_KAGGLE:
    # Kaggle "T4 x2": one GPU only, so the Trainer does not wrap the 4-bit model in DataParallel.
    os.environ.setdefault("CUDA_VISIBLE_DEVICES", "0")


@dataclass
class Settings:
    smoke: bool = True
    # Repo code (scorer, prompt format, claim check) — cloned from GitHub, branch below.
    repo_url: str = "https://github.com/ashutoshshrimishra-cmyk/yurparam-site.git"
    repo_branch: str = "feature/research-explorer-ui"
    repo_dir: str = "/content/yurparam-site"
    # Data (owner's private zip on Drive).
    data_zip: str = "/content/drive/MyDrive/DATA_V2.zip"
    data_dir: str = "/content/data_v2"
    system_prompt_file: str = "build_info.json"
    system_prompt_key: str = "system_prompt"
    # Doctor keywords (test-only; never trained on). Optional CSV with a 'keyword' or 'query' column.
    doctor_keywords_csv: str = "/content/drive/MyDrive/doctor_keywords.csv"
    # Optional list of the 40 v2-eval question IDs (one per line) to report that subset too.
    v2_eval_ids_file: str = "/content/drive/MyDrive/v2_eval_ids.txt"
    # Hugging Face (private).
    hf_repo_id: str = "ashutoshshrimishra/ayurparam-research-adapters"
    v2_subfolder: str = "research_v2_full/adapter_final"
    v2_zip: str = "research_lora_v2_full.zip"     # used if v2_subfolder has no adapter (adapter is in adapter/)
    v2_prompt_layout: str = "v2_single_user"      # what v2 was trained on (research Space format)
    prompt_layout: str = "fenced"                 # v3 layout (rag/research_prompt.py)
    eval_prefix: str = "research_v2_eval"         # eval_only writes only here
    eval_splits: tuple = ("val",)                 # decisions on val; test stays unused
    out_prefix: str = "research_v3"
    base_model_id: str = "bharatgenai/AyurParam"
    base_config_patch: dict = field(default_factory=lambda: {
        "set": {"model_type": "llama", "architectures": ["LlamaForCausalLM"]}, "remove": ["auto_map"]})
    local_hub_dir: str = ""          # tests only: write "uploads" to this folder instead of HF
    load_in_4bit: bool = True
    # Oversampling (train split only).
    rare_designs: tuple = ("meta_analysis", "systematic_review", "rct")
    oversample_factor: int = 3
    # Training.
    max_seq_len: int = 2048          # website context limit; v2 trained with 1536
    lora_r: int = 16
    lora_alpha: int = 32
    lora_dropout: float = 0.05
    target_modules: tuple = ("q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj")
    epochs: float = 2.0
    learning_rate: float = 1e-4      # v2 medium run (owner, 12 Dec): lr 1e-4, cosine
    lr_scheduler: str = "cosine"
    per_device_batch: int = 1
    grad_accum: int = 8
    save_every_steps: int = 25
    keep_local_checkpoints: int = 2
    seed: int = 42
    # Generation for scoring.
    max_new_tokens: int = 320
    max_sources: int = 3             # same as the website (generator_config.json max_sources)
    score_base: bool = False         # also score the base model on TEST (one more generation pass)
    use_semantic: bool = True        # e5 cross-lingual support for hi/hinglish claims (threshold UNCALIBRATED)
    allow_retest: bool = False       # test is run once; set True only deliberately
    output_dir: str = "/content/research_v3_run"

    def apply_environment(self) -> None:
        """Kaggle paths: inputs are read-only under /kaggle/input, outputs go to /kaggle/working."""
        if IN_KAGGLE:
            self.repo_dir = "/kaggle/working/yurparam-site"
            # Kaggle unzips uploaded datasets; data_zip may then be a folder (handled by extract_data).
            self.data_zip = "/kaggle/input/data-v2/DATA_V2.zip"
            self.data_dir = "/kaggle/working/data_v2"
            self.doctor_keywords_csv = "/kaggle/input/doctor-keywords/doctor_keywords.csv"
            self.v2_eval_ids_file = "/kaggle/input/doctor-keywords/v2_eval_ids.txt"
            self.output_dir = "/kaggle/working/research_v3_run"

    def apply_smoke(self) -> None:
        if self.smoke:
            self.out_prefix = f"{self.out_prefix}_smoke"
            self.save_every_steps = 2
            self.max_new_tokens = 24
            self.output_dir = f"{self.output_dir}_smoke"


S = Settings(smoke=MODE == "smoke")   # data_check, eval_only and full use every record
S.apply_environment()
S.apply_smoke()
if MODE == "eval_only":
    S.out_prefix = S.eval_prefix
print(MODE, asdict(S))

# %% Setup (Colab / Kaggle): installs, Drive, repo code (public repo, no token needed)
if IN_COLAB or IN_KAGGLE:
    import subprocess

    packages = ["huggingface_hub>=0.24", "indic-transliteration>=2.3", "requests", "sentence-transformers>=3"]
    if MODE != "data_check":
        packages += ["transformers>=4.45", "peft>=0.13", "accelerate>=0.34", "bitsandbytes>=0.43"]
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", *packages], check=True)
    if IN_COLAB and MODE != "data_check":   # data_check reads local paths; mount Drive yourself if needed
        from google.colab import drive

        drive.mount("/content/drive")
    if not Path(S.repo_dir).exists():
        subprocess.run(["git", "clone", "--depth", "1", "--branch", S.repo_branch, S.repo_url, S.repo_dir], check=True)
sys.path.insert(0, str(Path(S.repo_dir) / "rag"))

# %% Secrets: token from Colab / Kaggle Secrets only (never printed, never written to disk).
# data_check needs no token.
if not os.environ.get("HF_TOKEN") and MODE != "data_check":
    if IN_COLAB:
        try:
            from google.colab import userdata

            os.environ["HF_TOKEN"] = userdata.get("HF_TOKEN")
        except Exception:  # noqa: BLE001 - no Colab secret: ask once, hidden, never printed
            import getpass

            os.environ["HF_TOKEN"] = getpass.getpass("HF token (hidden): ").strip()
    elif IN_KAGGLE:
        from kaggle_secrets import UserSecretsClient

        os.environ["HF_TOKEN"] = UserSecretsClient().get_secret("HF_TOKEN")
TOKEN = os.environ.get("HF_TOKEN") or None
print("HF token present:", bool(TOKEN))

# %% Library code (imported by the smoke test too)
import json  # noqa: E402
import random  # noqa: E402
import re  # noqa: E402
import shutil  # noqa: E402
import zipfile  # noqa: E402
from collections import Counter  # noqa: E402

import research_prompt as rp  # noqa: E402
import research_scorer as rs  # noqa: E402
import text_normalize as tn  # noqa: E402


class Hub:
    """Private HF repo, or a local folder in tests. Refuses to write outside out_prefix."""

    def __init__(self, settings: Settings) -> None:
        self.s = settings
        self.local = Path(settings.local_hub_dir) if settings.local_hub_dir else None
        if not self.local:
            from huggingface_hub import HfApi

            self.api = HfApi(token=TOKEN)
            info = self.api.model_info(settings.hf_repo_id)
            if not info.private:
                raise RuntimeError(f"{settings.hf_repo_id} is not private; refusing to upload")

    def _guard(self, path_in_repo: str) -> str:
        path = path_in_repo.strip("/")
        if not path.startswith(self.s.out_prefix + "/"):
            raise RuntimeError(f"refusing to write {path!r}: only {self.s.out_prefix}/… is allowed")
        return path

    def upload_folder(self, folder: Path, path_in_repo: str, message: str) -> None:
        path = self._guard(path_in_repo)
        if self.local:
            target = self.local / path
            shutil.rmtree(target, ignore_errors=True)
            shutil.copytree(folder, target)
            return
        self.api.upload_folder(repo_id=self.s.hf_repo_id, folder_path=str(folder), path_in_repo=path, commit_message=message)

    def upload_json(self, payload: dict, path_in_repo: str, message: str) -> None:
        path = self._guard(path_in_repo)
        data = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        if self.local:
            target = self.local / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            return
        self.api.upload_file(repo_id=self.s.hf_repo_id, path_or_fileobj=data, path_in_repo=path, commit_message=message)

    def exists(self, path_in_repo: str) -> bool:
        if self.local:
            return (self.local / path_in_repo).exists()
        return self.api.file_exists(self.s.hf_repo_id, path_in_repo)

    def latest_checkpoint(self) -> tuple[int, str] | None:
        prefix = f"{self.s.out_prefix}/checkpoints/"
        if self.local:
            root = self.local / prefix
            names = [p.name for p in root.iterdir()] if root.exists() else []
        else:
            names = {f[len(prefix):].split("/")[0] for f in self.api.list_repo_files(self.s.hf_repo_id) if f.startswith(prefix)}
        steps = sorted(int(n.split("-")[1]) for n in names if re.fullmatch(r"checkpoint-\d+", n))
        return (steps[-1], f"{prefix}checkpoint-{steps[-1]}") if steps else None

    def download_folder(self, path_in_repo: str, dest: Path) -> Path:
        if self.local:
            shutil.copytree(self.local / path_in_repo, dest / Path(path_in_repo).name, dirs_exist_ok=True)
            return dest / Path(path_in_repo).name
        from huggingface_hub import snapshot_download

        root = snapshot_download(self.s.hf_repo_id, allow_patterns=[f"{path_in_repo}/*"], token=TOKEN, local_dir=str(dest / "_dl"))
        return Path(root) / path_in_repo


def extract_data(settings: Settings) -> Path:
    source, target = Path(settings.data_zip), Path(settings.data_dir)
    if source.is_dir():          # Kaggle auto-extracts uploaded zips
        return source
    if not target.exists():
        if not source.is_file():
            raise RuntimeError(f"data not found: {source} (set Settings.data_zip)")
        with zipfile.ZipFile(source) as archive:
            archive.extractall(target)
    return target


def find_split(root: Path, split: str) -> Path:
    candidates = sorted(p for p in root.rglob("*.jsonl") if re.search(rf"(^|[_\-./]){split}([_\-.]|$)", p.name.lower()))
    if len(candidates) != 1:
        raise RuntimeError(f"expected exactly one {split} .jsonl under {root}, found {[str(c) for c in candidates]}")
    return candidates[0]


def read_jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def load_system_prompt(root: Path, settings: Settings) -> str:
    files = sorted(root.rglob(settings.system_prompt_file))
    if len(files) != 1:
        raise RuntimeError(f"expected one {settings.system_prompt_file} under {root}, found {files}")
    info = json.loads(files[0].read_text(encoding="utf-8"))
    value = info
    for key in settings.system_prompt_key.split("."):
        value = value.get(key) if isinstance(value, dict) else None
    if not isinstance(value, str) or not value.strip():
        raise RuntimeError(f"{files[0]}: key {settings.system_prompt_key!r} not found; keys are {sorted(info)}")
    return value


def schema_check(records: list[dict], split: str, config: dict) -> list[dict]:
    """Normalise every record; stop with the exact keys seen if the schema does not fit."""
    normalised, errors = [], []
    for record in records:
        try:
            item = rs.normalise_record(record, config)
            item["answer"] = rs.pick(record, config["record_fields"]["answer"])
            if split != "test" and not item["answer"]:
                raise ValueError(f"record {item.get('id')!r} has no answer; keys {sorted(record)}")
            normalised.append(item)
        except (ValueError, TypeError, KeyError, AttributeError) as error:
            errors.append(f"{type(error).__name__}: {error} (keys: {sorted(record) if isinstance(record, dict) else type(record).__name__})")
    if errors:
        print(f"SCHEMA FAIL {split}: {len(errors)} of {len(records)} records")
        for line in errors[:5]:
            print("   ", line)
        raise RuntimeError(f"{split}: {len(errors)} records do not fit the scorer schema; first: {errors[:3]}")
    ids = [item.get("id") for item in normalised]
    if any(i is None for i in ids) or len(set(ids)) != len(ids):
        raise RuntimeError(f"{split}: every record needs a unique id")
    print(f"SCHEMA OK {split}: {len(normalised)} records; keys of first record: {sorted(records[0])}")
    return normalised


def doctor_terms(path: str) -> list[str]:
    if not path or not Path(path).exists():
        return []
    import csv

    with open(path, encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    column = next((c for c in ("keyword", "query") if rows and c in rows[0]), None)
    if column is None:
        raise RuntimeError(f"{path}: needs a 'keyword' or 'query' column")
    return sorted({tn.loose_key(row[column]) for row in rows if tn.loose_key(row[column] or "")})


def drop_doctor_terms(records: list[dict], terms: list[str]) -> tuple[list[dict], list[str]]:
    """Remove any train/val record whose question contains a doctor keyword (whole-word, spelling-insensitive)."""
    kept, removed = [], []
    for record in records:
        key = f" {tn.loose_key(record['question'])} "
        if any(f" {term} " in key for term in terms):
            removed.append(record["id"])
        else:
            kept.append(record)
    return kept, removed


def record_design(record: dict) -> str | None:
    gold = rs.design_study_type(record.get("design"))
    if gold and gold != "design_not_stated":
        return gold
    designs = {s["evidence"]["study_type"] for s in record["sources"]} - {"design_not_stated"}
    return designs.pop() if len(designs) == 1 else None


def oversample(train: list[dict], settings: Settings) -> tuple[list[dict], dict]:
    rng = random.Random(settings.seed)
    extra = [dict(r, _copy=k) for r in train if record_design(r) in settings.rare_designs for k in range(1, settings.oversample_factor)]
    out = train + extra
    rng.shuffle(out)
    before = Counter(record_design(r) or "other" for r in train)
    after = Counter(record_design(r) or "other" for r in out)
    return out, {"before": dict(before), "after": dict(after), "added": len(extra)}


def to_features(record: dict, tokenizer, system_prompt: str, settings: Settings) -> dict | None:
    """Prompt via the same research_prompt format the website uses; loss only on the answer.

    A record that does not fit in max_seq_len is dropped, not trimmed: trimming source text
    could cut the sentence an answer cites, which would teach unsupported claims.
    """
    answer_ids = tokenizer(str(record["answer"]) + (tokenizer.eos_token or ""), add_special_tokens=False)["input_ids"]
    fitted, report = rp.fit_sources(
        record["question"], record["sources"], system_prompt, lambda t: len(tokenizer(t, add_special_tokens=False)["input_ids"]),
        tokenizer, context_limit=settings.max_seq_len, answer_tokens=len(answer_ids), max_sources=len(record["sources"]))
    if not fitted or report["trimmed"] or len(fitted) < len(record["sources"]):
        return None
    prompt = rp.render(rp.build_messages(record["question"], fitted, system_prompt), tokenizer)
    prompt_ids = tokenizer(prompt, add_special_tokens=False)["input_ids"]
    if len(prompt_ids) + len(answer_ids) > settings.max_seq_len:
        return None
    return {"input_ids": prompt_ids + answer_ids, "labels": [-100] * len(prompt_ids) + answer_ids}


def collate(batch, pad_id):
    import torch

    width = max(len(b["input_ids"]) for b in batch)
    ids = torch.full((len(batch), width), pad_id, dtype=torch.long)
    labels = torch.full((len(batch), width), -100, dtype=torch.long)
    mask = torch.zeros((len(batch), width), dtype=torch.long)
    for i, b in enumerate(batch):
        n = len(b["input_ids"])
        ids[i, :n] = torch.tensor(b["input_ids"])
        labels[i, :n] = torch.tensor(b["labels"])
        mask[i, :n] = 1
    return {"input_ids": ids, "labels": labels, "attention_mask": mask}


def load_base(settings: Settings):
    import torch
    from huggingface_hub import hf_hub_download
    from transformers import AutoModelForCausalLM, AutoTokenizer, LlamaConfig

    raw = json.loads(Path(hf_hub_download(settings.base_model_id, "config.json", token=TOKEN)).read_text(encoding="utf-8"))
    patch = settings.base_config_patch
    raw = {k: v for k, v in raw.items() if k not in set(patch.get("remove", []))}
    raw.update(patch.get("set", {}))
    config = LlamaConfig.from_dict(raw)
    kwargs = {"config": config, "token": TOKEN}
    if settings.load_in_4bit:
        from transformers import BitsAndBytesConfig

        kwargs["quantization_config"] = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                                                           bnb_4bit_compute_dtype=torch.float16, bnb_4bit_use_double_quant=True)
        kwargs["device_map"] = {"": 0}
    tokenizer = AutoTokenizer.from_pretrained(settings.base_model_id, token=TOKEN)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    model = AutoModelForCausalLM.from_pretrained(settings.base_model_id, **kwargs)
    return model, tokenizer


def generate_answers(model, tokenizer, records: list[dict], system_prompt: str, settings: Settings, layout: str | None = None) -> list[dict]:
    """Greedy answers. ``layout`` is the prompt layout the adapter was trained on.

    v2_single_user with the record's own source block (``sources_text``) reproduces the
    research Space exactly; that block is not trimmed, so records over the context limit
    are generated as is and marked ``over_context``.
    """
    import torch

    layout = layout or settings.prompt_layout
    model.eval()
    out = []
    count = lambda t: len(tokenizer(t, add_special_tokens=False)["input_ids"])  # noqa: E731
    for record in records:
        if layout == "v2_single_user" and record.get("sources_text"):
            fitted = record["sources"]
            prompt = rp.render(rp.build_messages(record["question"], fitted, system_prompt, layout, record["sources_text"]), tokenizer)
        else:
            fitted, _ = rp.fit_sources(record["question"], record["sources"], system_prompt, count, tokenizer,
                                       context_limit=settings.max_seq_len, answer_tokens=settings.max_new_tokens,
                                       max_sources=max(settings.max_sources, 1), layout=layout)
            prompt = rp.render(rp.build_messages(record["question"], fitted, system_prompt, layout), tokenizer)
        inputs = tokenizer(prompt, return_tensors="pt", add_special_tokens=False).to(model.device)
        inputs.pop("token_type_ids", None)
        eos = tokenizer.eos_token_id
        with torch.no_grad():
            ids = model.generate(**inputs, max_new_tokens=settings.max_new_tokens, do_sample=False, eos_token_id=eos,
                                 pad_token_id=tokenizer.pad_token_id if tokenizer.pad_token_id is not None else eos)
        text = tokenizer.decode(ids[0][inputs["input_ids"].shape[1]:], skip_special_tokens=True).strip()
        out.append({"id": record["id"], "answer": text, "sources_used": len(fitted), "layout": layout,
                    "over_context": inputs["input_ids"].shape[1] + settings.max_new_tokens > settings.max_seq_len})
    return out


def make_semantic(settings: Settings):
    """Same e5 embedder and support function as the website (index_config.json → embedding)."""
    if not settings.use_semantic:
        return None
    import claim_check as cc
    import unified_index as ui

    index_config = json.loads((Path(ui.__file__).with_name("index_config.json")).read_text(encoding="utf-8"))
    return cc.semantic_support_from_embedder(ui.make_embedder(index_config["embedding"]))


def gold_check(splits: dict, config: dict, semantic, template=None) -> dict:
    """Score the dataset's own answers (train/val only; test stays untouched until test_once).

    Gold answers should pass. Where they fail, the scorer or the data is wrong, and the
    model can not be expected to beat that ceiling. Report this before training.
    """
    out = {}
    for name in ("train", "val"):
        items = [r for r in splits[name] if r.get("answer")]
        results = [rs.score_answer(r, r["answer"], config, semantic, template) for r in items]
        report = rs.aggregate(results)
        out[name] = {k: report[k] for k in ("overall", "by_language", "by_kind", "top_failure_reasons", "semantic_support_used")}
    return out


def semantic_calibration(splits: dict, semantic, settings: Settings, limit: int = 200) -> dict | None:
    """Data for choosing claim_check.semantic_min_support (CPU, train/val gold only).

    positive = a Hindi/Hinglish gold claim vs the sources it cites; negative = the same claim
    vs the sources of a different record. For each threshold: share of positives kept and
    share of negatives wrongly kept. The threshold is not changed here; the owner decides.
    """
    if semantic is None:
        return None
    import claim_check as cc

    rng = random.Random(settings.seed)
    pool = [r for name in ("train", "val") for r in splits[name] if r["language"] in ("hi", "hinglish") and r.get("answer")]
    rng.shuffle(pool)
    pool = pool[:limit]
    positives, negatives = [], []
    for i, rec in enumerate(pool):
        other = pool[(i + 1) % len(pool)] if len(pool) > 1 else None
        by_number = {s["number"]: s["text"] for s in rec["sources"]}
        for claim in cc.split_claims(str(rec["answer"])):
            cited = [by_number[n] for n in cc.cited_numbers(claim) if n in by_number]
            body = cc.CITATION_RE.sub(" ", claim).strip()
            if not cited or len(body.split()) < 4:
                continue
            positives.append(semantic(body, cited))
            if other and other["id"] != rec["id"]:
                negatives.append(semantic(body, [s["text"] for s in other["sources"]]))
    if not positives:
        return {"claims": 0}

    def share(values, threshold):
        return round(sum(v >= threshold for v in values) / len(values), 3) if values else None

    table = [{"threshold": t / 100, "positives_kept": share(positives, t / 100), "negatives_kept": share(negatives, t / 100)}
             for t in range(78, 93)]
    return {"records": len(pool), "claims": len(positives), "negatives": len(negatives), "table": table,
            "current_threshold": ev_threshold(), "note": "negatives = claim vs another record's sources; UNCALIBRATED until the owner picks"}


def ev_threshold() -> float:
    import evidence as ev

    return float(ev.load_evidence_config()["claim_check"]["semantic_min_support"])


def score(records: list[dict], answers: list[dict], config: dict, semantic=None, template=None) -> dict:
    by_id = {r["id"]: r for r in records}

    def seen(record: dict, answer: dict) -> dict:
        # Score only against the sources the model was actually shown.
        used = answer.get("sources_used")
        return dict(record, sources=record["sources"][:used]) if used else record

    results = [rs.score_answer(seen(by_id[a["id"]], a), a["answer"], config, semantic, template) for a in answers]
    return {**rs.aggregate(results), "per_answer": results}


def summary_table(report: dict, label: str) -> str:
    lines = [f"== {label}: strict {report['overall']['strict']}/{report['overall']['n']}, basic {report['overall']['basic']}/{report['overall']['n']}, "
             f"fake-ID answers {report['overall']['fake_id_answers']}"]
    for group in ("by_language", "by_kind"):
        for key, block in report[group].items():
            lines.append(f"   {group[3:]:8s} {key:12s} strict {block['strict']}/{block['n']}  basic {block['basic']}/{block['n']}")
    lines.append(f"   top failures: {report['top_failure_reasons'][:6]}")
    return "\n".join(lines)


# %% Data + schema check + doctor-keyword guard + oversampling
def prepare_data(settings: Settings) -> dict:
    config = rs.load_config()
    root = extract_data(settings)
    system_prompt = load_system_prompt(root, settings)
    splits = {name: schema_check(read_jsonl(find_split(root, name)), name, config) for name in ("train", "val", "test")}
    overlap = {r["id"] for r in splits["train"]} & ({r["id"] for r in splits["val"]} | {r["id"] for r in splits["test"]})
    question_overlap = {tn.loose_key(r["question"]) for r in splits["train"]} & {tn.loose_key(r["question"]) for r in splits["test"]}
    if overlap:
        raise RuntimeError(f"ids shared between train and val/test: {sorted(overlap)[:5]}")
    terms = doctor_terms(settings.doctor_keywords_csv)
    removed = {}
    for name in ("train", "val"):
        splits[name], removed[name] = drop_doctor_terms(splits[name], terms)
    if settings.smoke:
        splits = {"train": splits["train"][:16], "val": splits["val"][:8], "test": splits["test"][:8]}
    train, oversampling = oversample(splits["train"], settings)
    semantic = make_semantic(settings)
    # Uncited lines the training template writes into many gold answers (learned from train only).
    template = rs.template_from_gold(splits["train"], config, min_count=max(3, len(splits["train"]) // 50))
    info = {
        "counts": {name: len(items) for name, items in splits.items()},
        "train_after_oversampling": len(train),
        "oversampling": oversampling,
        "doctor_keywords": len(terms),
        "removed_for_doctor_keywords": {k: len(v) for k, v in removed.items()},
        "train_test_question_overlap": len(question_overlap),
        "languages": {name: dict(Counter(r["language"] for r in items)) for name, items in splits.items()},
        "kinds": {name: dict(Counter(r["kind"] for r in items)) for name, items in splits.items()},
        "kind_by_language": {name: {kind: dict(Counter(r["language"] for r in items if r["kind"] == kind))
                                    for kind in sorted({r["kind"] for r in items})} for name, items in splits.items()},
        "sources_per_record": {name: dict(sorted(Counter(len(r["sources"]) for r in items).items())) for name, items in splits.items()},
        "website_max_sources": settings.max_sources,
        "semantic_support": "e5, threshold UNCALIBRATED" if semantic else "off (hi/hinglish claims drop as unverifiable)",
        "template_lines_from_train": template,
        "gold_check": gold_check(splits, config, semantic, template),
        "semantic_calibration": semantic_calibration(splits, semantic, settings),
    }
    print(json.dumps(info, ensure_ascii=False, indent=1))
    return {"splits": splits, "train": train, "system_prompt": system_prompt, "config": config, "info": info,
            "semantic": semantic, "template": template}


# %% Train with HF checkpoints every N steps; resume from the latest one
def train(settings: Settings, data: dict, hub: Hub, model=None, tokenizer=None):
    from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
    from transformers import Trainer, TrainerCallback, TrainingArguments

    if model is None:
        model, tokenizer = load_base(settings)
    if settings.load_in_4bit:
        model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)
    lora = LoraConfig(r=settings.lora_r, lora_alpha=settings.lora_alpha, lora_dropout=settings.lora_dropout,
                      target_modules=list(settings.target_modules), task_type="CAUSAL_LM")
    model = get_peft_model(model, lora)

    def features(items):
        rows = [to_features(r, tokenizer, data["system_prompt"], settings) for r in items]
        return [r for r in rows if r], sum(r is None for r in rows)

    train_rows, dropped_train = features(data["train"])
    val_rows, dropped_val = features(data["splits"]["val"])
    print(f"tokenised: train {len(train_rows)} (dropped {dropped_train} over {settings.max_seq_len} tokens), val {len(val_rows)} (dropped {dropped_val})")

    class PushCheckpoint(TrainerCallback):
        def on_save(self, args, state, control, **kwargs):
            folder = Path(args.output_dir) / f"checkpoint-{state.global_step}"
            if folder.exists():
                hub.upload_folder(folder, f"{settings.out_prefix}/checkpoints/checkpoint-{state.global_step}",
                                  f"v3 checkpoint {state.global_step}")
                print(f"pushed checkpoint-{state.global_step}")

    output = Path(settings.output_dir)
    resume = None
    local = sorted(output.glob("checkpoint-*"), key=lambda p: int(p.name.split("-")[1])) if output.exists() else []
    if local:
        resume = str(local[-1])
    else:
        remote = hub.latest_checkpoint()
        if remote:
            output.mkdir(parents=True, exist_ok=True)
            resume = str(hub.download_folder(remote[1], output))
            print("resuming from HF", remote[1])
    import torch

    args = TrainingArguments(
        output_dir=str(output), num_train_epochs=settings.epochs, max_steps=6 if settings.smoke else -1,
        learning_rate=settings.learning_rate, lr_scheduler_type=settings.lr_scheduler, per_device_train_batch_size=settings.per_device_batch,
        per_device_eval_batch_size=1, gradient_accumulation_steps=1 if settings.smoke else settings.grad_accum,
        eval_strategy="steps", eval_steps=settings.save_every_steps, save_strategy="steps",
        save_steps=settings.save_every_steps, save_total_limit=settings.keep_local_checkpoints,
        load_best_model_at_end=True, metric_for_best_model="eval_loss", greater_is_better=False,
        logging_steps=1 if settings.smoke else 5, seed=settings.seed, report_to=[],
        fp16=torch.cuda.is_available(), gradient_checkpointing=settings.load_in_4bit,
        optim="paged_adamw_8bit" if settings.load_in_4bit else "adamw_torch", remove_unused_columns=False,
    )
    trainer = Trainer(model=model, args=args, train_dataset=train_rows, eval_dataset=val_rows,
                      data_collator=lambda b: collate(b, tokenizer.pad_token_id), callbacks=[PushCheckpoint()])
    trainer.train(resume_from_checkpoint=resume)
    best = trainer.state.best_model_checkpoint
    final = output / "adapter_final"
    trainer.model.save_pretrained(final)
    hub.upload_folder(final, f"{settings.out_prefix}/adapter_final", "v3 final adapter (best on val loss)")
    selection = {"best_checkpoint_by_val_loss": best, "best_val_loss": trainer.state.best_metric,
                 "steps": trainer.state.global_step, "dropped_over_length": {"train": dropped_train, "val": dropped_val}}
    hub.upload_json(selection, f"{settings.out_prefix}/selection.json", "v3 checkpoint selection (val)")
    return trainer.model, tokenizer, selection


# %% VAL generation score (decisions only on val)
def val_report(settings, data, model, tokenizer, hub):
    answers = generate_answers(model, tokenizer, data["splits"]["val"], data["system_prompt"], settings)
    report = score(data["splits"]["val"], answers, data["config"], data["semantic"], data.get("template"))
    print(summary_table(report, "v3 on VAL"))
    hub.upload_json({"report": report, "answers": answers}, f"{settings.out_prefix}/val_report.json", "v3 val report")
    return report


# %% TEST once: v2 and v3, same questions, same scorer
def test_once(settings, data, model, tokenizer, hub):
    marker = f"{settings.out_prefix}/test_report.json"
    if hub.exists(marker) and not settings.allow_retest:
        raise RuntimeError(f"{marker} exists: the test split was already used. Set allow_retest=True only deliberately.")
    records = data["splits"]["test"]
    v3 = generate_answers(model, tokenizer, records, data["system_prompt"], settings)
    model.load_adapter(str(fetch_v2_adapter(settings)), adapter_name="v2")
    model.set_adapter("v2")
    v2 = generate_answers(model, tokenizer, records, data["system_prompt"], settings, settings.v2_prompt_layout)
    model.set_adapter("default")
    answers = {"v2": v2, "v3": v3}
    if settings.score_base:
        with model.disable_adapter():
            answers["base"] = generate_answers(model, tokenizer, records, data["system_prompt"], settings)
    report = {name: score(records, items, data["config"], data["semantic"], data.get("template")) for name, items in answers.items()}
    report["notes"] = [
        "Same questions and same scorer for every model; each adapter gets the prompt layout it was trained on "
        f"(v3: {settings.prompt_layout}, v2: {settings.v2_prompt_layout}, base: {settings.prompt_layout}).",
        "Format-and-faithfulness score against each example's sources; not scientific accuracy.",
    ]
    subset_ids = set(Path(settings.v2_eval_ids_file).read_text().split()) if Path(settings.v2_eval_ids_file).exists() else set()
    if subset_ids:
        subset = [r for r in records if str(r["id"]) in subset_ids]
        report["v2_eval_subset"] = {
            "n": len(subset),
            "v2": score(subset, [a for a in v2 if str(a["id"]) in subset_ids], data["config"], data["semantic"], data.get("template")),
            "v3": score(subset, [a for a in v3 if str(a["id"]) in subset_ids], data["config"], data["semantic"], data.get("template")),
        }
    for name in answers:
        print(summary_table(report[name], f"{name} on TEST ({len(records)} q)"))
    hub.upload_json({"report": report, "answers": answers, "smoke": settings.smoke}, marker, "v2 vs v3 test report (single use)")
    return report


def fetch_v2_adapter(settings: Settings) -> Path:
    """v2 adapter folder: ``v2_subfolder`` if it holds an adapter, else ``adapter/`` from ``v2_zip``."""
    dest = Path(settings.output_dir) / "_v2"
    if settings.local_hub_dir:
        folder = Path(settings.local_hub_dir) / settings.v2_subfolder
        zip_path = Path(settings.local_hub_dir) / settings.v2_zip
    else:
        from huggingface_hub import hf_hub_download, snapshot_download

        root = Path(snapshot_download(settings.hf_repo_id, allow_patterns=[f"{settings.v2_subfolder}/*"], token=TOKEN, local_dir=str(dest)))
        folder = root / settings.v2_subfolder
        zip_path = None if (folder / "adapter_config.json").exists() else Path(
            hf_hub_download(settings.hf_repo_id, settings.v2_zip, token=TOKEN, local_dir=str(dest)))
    if (folder / "adapter_config.json").exists():
        return folder
    if zip_path and zip_path.exists():
        with zipfile.ZipFile(zip_path) as archive:
            archive.extractall(dest / "v2_zip")
        found = sorted((dest / "v2_zip").rglob("adapter_config.json"))
        if found:
            return found[0].parent
    raise RuntimeError(f"no v2 adapter in {settings.v2_subfolder} or {settings.v2_zip}")


def eval_only(settings: Settings, data: dict, hub: Hub, model=None, tokenizer=None) -> dict:
    """v2 baseline: no training, VAL only by default, v2's own prompt layout, same scorer as v3."""
    from peft import PeftModel

    if any(split == "test" for split in settings.eval_splits) and not settings.allow_retest:
        raise RuntimeError("eval_only on test would use the test split before v3; keep eval_splits=('val',)")
    if model is None:
        model, tokenizer = load_base(settings)
    model = PeftModel.from_pretrained(model, str(fetch_v2_adapter(settings)))
    reports, answers = {}, {}
    for split in settings.eval_splits:
        records = data["splits"][split]
        answers[split] = generate_answers(model, tokenizer, records, data["system_prompt"], settings, settings.v2_prompt_layout)
        reports[split] = {
            "with_semantic": score(records, answers[split], data["config"], data["semantic"], data["template"]),
            "lexical_only": score(records, answers[split], data["config"], None, data["template"]),
        }
        print(summary_table(reports[split]["with_semantic"], f"v2 on {split.upper()} ({len(records)} q), e5 semantic (UNCALIBRATED)"))
        print(summary_table(reports[split]["lexical_only"], f"v2 on {split.upper()} ({len(records)} q), lexical only"))
        failed = [r for r in reports[split]["with_semantic"]["per_answer"] if not r["strict"]]
        print("first failed lines:")
        for item in failed[:8]:
            print(f"  {item['id']} {item['language']}/{item['kind']}: {item['reasons'][:3]} {item['failed_lines'][:1]}")
    payload = {"report": reports, "answers": answers, "adapter": settings.v2_zip, "layout": settings.v2_prompt_layout,
               "settings": {"max_new_tokens": settings.max_new_tokens, "greedy": True, "eval_splits": list(settings.eval_splits)},
               "notes": ["Format-and-faithfulness score against each example's sources; not scientific accuracy.",
                         "Semantic threshold for Hindi/Hinglish claims is uncalibrated; lexical_only is the conservative number."]}
    hub.upload_json(payload, f"{settings.out_prefix}/v2_baseline_report.json", "v2 baseline on val (eval_only)")
    return reports


# %% Run (Colab / Kaggle)
if __name__ == "__main__" and (IN_COLAB or IN_KAGGLE) and MODE == "data_check":
    DATA = prepare_data(S)   # CPU only: no model, no uploads
    REPORT_PATH = Path(S.output_dir).parent / "data_check_report.json"
    REPORT_PATH.write_text(json.dumps(DATA["info"], ensure_ascii=False, indent=1), encoding="utf-8")
    print("SEMANTIC CALIBRATION TABLE:")
    print(json.dumps(DATA["info"]["semantic_calibration"], ensure_ascii=False, indent=1))
    print("full report written to", REPORT_PATH)
elif __name__ == "__main__" and (IN_COLAB or IN_KAGGLE) and MODE == "eval_only":
    hub = Hub(S)
    DATA = prepare_data(S)
    BASELINE = eval_only(S, DATA, hub)
elif __name__ == "__main__" and (IN_COLAB or IN_KAGGLE):
    hub = Hub(S)
    DATA = prepare_data(S)
    hub.upload_json({"settings": asdict(S), "data": DATA["info"]}, f"{S.out_prefix}/run_info.json", "v3 run info")
    MODEL, TOKENIZER, SELECTION = train(S, DATA, hub)
    VAL = val_report(S, DATA, MODEL, TOKENIZER, hub)
    # Review VAL before running TEST. TEST runs once.
    TEST = test_once(S, DATA, MODEL, TOKENIZER, hub)
