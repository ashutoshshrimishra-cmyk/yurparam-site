"""CPU smoke test for training/research_v3_colab.py with a tiny random Llama.

ALL DATA IN THIS FILE IS SYNTHETIC TEST DATA. No network: the tiny model must already be
in the local HF cache (``hf-internal-testing/tiny-random-LlamaForCausalLM``), otherwise the
test is skipped. Uploads go to a local folder (``local_hub_dir``), never to Hugging Face.

Run:
    HF_HOME=/projects/sandbox/.hf_cache python -m pytest training/tests -q -p no:cacheprovider
"""

from __future__ import annotations

import importlib.util
import json
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "rag"))
TINY = "hf-internal-testing/tiny-random-LlamaForCausalLM"

transformers = pytest.importorskip("transformers")
pytest.importorskip("peft")


def load_script():
    spec = importlib.util.spec_from_file_location("research_v3_colab", ROOT / "training" / "research_v3_colab.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def tiny():
    try:
        tokenizer = transformers.AutoTokenizer.from_pretrained(TINY, local_files_only=True)
        model = transformers.AutoModelForCausalLM.from_pretrained(TINY, local_files_only=True)
    except OSError:
        pytest.skip(f"{TINY} not in the local HF cache")
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    return model, tokenizer


SOURCE_EN = ("In this randomized controlled trial of 60 adults, ashwagandha root extract reduced perceived "
             "stress scores compared with placebo over eight weeks.")
SOURCE_MA = "This meta-analysis of 12 trials found that guduchi lowered fasting glucose in adults with diabetes."
SOURCE_OBS = "In a survey of 200 practitioners, triphala was the most often used formulation for constipation."


def record(i: int, split: str) -> dict:
    """Cycle designs, languages and kinds; every record has a gold answer that cites [1]."""
    design = ["Randomized Controlled Trial", "Meta-Analysis", "Journal Article"][i % 3]
    text = {0: SOURCE_EN, 1: SOURCE_MA, 2: SOURCE_OBS}[i % 3]
    language = ["en", "hi", "hinglish"][i % 3] if i % 2 else "en"
    answer = {
        0: "Ashwagandha root extract reduced perceived stress scores compared with placebo in 60 adults [1].",
        1: "Guduchi lowered fasting glucose in adults with diabetes across 12 trials [1].",
        2: "Triphala was the most often used formulation for constipation among 200 practitioners [1].",
    }[i % 3]
    if language == "hi":
        answer = "अश्वगंधा की जड़ के अर्क ने आठ हफ़्तों में तनाव के स्कोर कम किए [1]।"
    elif language == "hinglish":
        answer = "Ashwagandha root ke extract ne aath hafton mein tanav ke score kam kiye [1]."
    return {
        "id": f"{split}-{i}",
        "question": f"What did study {i} find?" if i != 3 else "What does the evidence say about ashvagandha for stress?",
        "language": language,
        "kind": "findings",
        "sources": [{"number": 1, "title": f"Study {i}", "abstract": text, "pmid": str(10000 + i), "publication_type": design}],
        "answer": answer,
    }


@pytest.fixture()
def workspace(tmp_path):
    zip_path = tmp_path / "DATA_V2.zip"
    with zipfile.ZipFile(zip_path, "w") as archive:
        for split, count in (("train", 24), ("val", 10), ("test", 10)):
            lines = "\n".join(json.dumps(record(i, split), ensure_ascii=False) for i in range(count))
            archive.writestr(f"data_v2/{split}.jsonl", lines + "\n")
        archive.writestr("data_v2/build_info.json", json.dumps({"system_prompt": "You are a careful research summariser. TEST."}))
    doctor = tmp_path / "doctor_keywords.csv"
    doctor.write_text("keyword,language\nअश्वगन्धा,hi\n", encoding="utf-8")
    return tmp_path, zip_path, doctor


def settings_for(module, tmp_path, zip_path, doctor, output="out"):
    s = module.Settings(smoke=True, data_zip=str(zip_path), data_dir=str(tmp_path / "data"), doctor_keywords_csv=str(doctor),
                        v2_eval_ids_file=str(tmp_path / "none.txt"), local_hub_dir=str(tmp_path / "hub"),
                        load_in_4bit=False, use_semantic=False, output_dir=str(tmp_path / output))
    s.apply_smoke()
    return s


def test_data_preparation(workspace):
    module = load_script()
    tmp_path, zip_path, doctor = workspace
    s = settings_for(module, tmp_path, zip_path, doctor)
    data = module.prepare_data(s)
    info = data["info"]
    # Record 3 asks about "ashvagandha"; the doctor keyword is "अश्वगन्धा": same loose key, so it is removed.
    assert info["removed_for_doctor_keywords"] == {"train": 1, "val": 1}
    assert "train-3" not in {r["id"] for r in data["splits"]["train"]}
    assert "test-3" in {r["id"] for r in data["splits"]["test"]}     # test keeps doctor terms
    assert info["counts"] == {"train": 16, "val": 8, "test": 8}
    rare = sum(module.record_design(r) in s.rare_designs for r in data["splits"]["train"])
    assert rare > 0
    assert info["oversampling"]["added"] == rare * (s.oversample_factor - 1)
    assert info["train_after_oversampling"] == 16 + rare * (s.oversample_factor - 1)
    gold = info["gold_check"]["train"]
    assert gold["by_language"]["en"]["strict"] == gold["by_language"]["en"]["n"]
    # Without semantic support, Hindi/Hinglish gold answers cannot be verified against English sources.
    assert gold["by_language"]["hi"]["strict"] == 0
    assert "claim:unverifiable_cross_language" in dict(gold["top_failure_reasons"])
    assert info["semantic_calibration"] is None          # use_semantic=False

    def fake_semantic(claim, texts):                      # stands in for e5
        return 0.9 if any("stress" in text for text in texts) else 0.8

    calibration = module.semantic_calibration(data["splits"], fake_semantic, s)
    assert calibration["claims"] > 0
    row = next(r for r in calibration["table"] if r["threshold"] == 0.85)
    assert 0 <= row["positives_kept"] <= 1 and 0 <= row["negatives_kept"] <= 1


def test_hub_refuses_paths_outside_prefix(workspace):
    module = load_script()
    tmp_path, zip_path, doctor = workspace
    hub = module.Hub(settings_for(module, tmp_path, zip_path, doctor))
    with pytest.raises(RuntimeError, match="refusing"):
        hub.upload_json({}, "research_v2_full/adapter_final/x.json", "no")
    with pytest.raises(RuntimeError, match="refusing"):
        hub.upload_json({}, "research_v3/x.json", "smoke must not write the real prefix")


def test_train_resume_val_and_single_test(workspace, capsys):
    from peft import LoraConfig, get_peft_model

    module = load_script()
    tmp_path, zip_path, doctor = workspace
    s = settings_for(module, tmp_path, zip_path, doctor)
    hub = module.Hub(s)
    data = module.prepare_data(s)

    # A stand-in "v2" adapter in the local hub, at the configured v2 subfolder.
    base_v2, _ = tiny()
    v2 = get_peft_model(base_v2, LoraConfig(r=4, target_modules=["q_proj", "v_proj"], task_type="CAUSAL_LM"))
    v2.save_pretrained(tmp_path / "hub" / s.v2_subfolder)

    model, tokenizer = tiny()
    model, tokenizer, selection = module.train(s, data, hub, model, tokenizer)
    hub_root = tmp_path / "hub" / s.out_prefix
    assert sorted(p.name for p in (hub_root / "checkpoints").iterdir()) == ["checkpoint-2", "checkpoint-4", "checkpoint-6"]
    assert (hub_root / "adapter_final" / "adapter_config.json").exists()
    assert json.loads((hub_root / "selection.json").read_text())["steps"] == 6
    assert selection["best_checkpoint_by_val_loss"]

    # Resume: an empty local run folder pulls the latest checkpoint from the hub.
    s2 = settings_for(module, tmp_path, zip_path, doctor, output="out_resume")
    model2, tokenizer2 = tiny()
    capsys.readouterr()
    module.train(s2, data, hub, model2, tokenizer2)
    assert "resuming from HF research_v3_smoke/checkpoints/checkpoint-6" in capsys.readouterr().out

    val = module.val_report(s, data, model, tokenizer, hub)
    assert val["overall"]["n"] == 8 and set(val["by_language"]) <= {"en", "hi", "hinglish"}
    assert (hub_root / "val_report.json").exists()

    report = module.test_once(s, data, model, tokenizer, hub)
    assert report["v2"]["overall"]["n"] == report["v3"]["overall"]["n"] == 8
    assert json.loads((hub_root / "test_report.json").read_text())["smoke"] is True
    with pytest.raises(RuntimeError, match="already used"):
        module.test_once(s, data, model, tokenizer, hub)


def owner_record(i: int, split: str) -> dict:
    """Field names as reported by the owner for Data v2.4 (values synthetic)."""
    return {
        "id": f"{split}-{i}", "kind": "findings", "lang": "en", "design": "RCT",
        "question": f"What did trial {i} find?",
        "sources": [{"title": "Trial", "text": SOURCE_EN}],
        "answer": "Ashwagandha root extract reduced perceived stress scores compared with placebo in 60 adults [1].",
        "claims": ["Ashwagandha root extract reduced perceived stress scores"], "n_src": 1, "ref": [1, "PMID:12345678"],
    }


def test_data_check_with_owner_schema_uses_all_records(tmp_path):
    module = load_script()
    data_dir = tmp_path / "data_v2"
    data_dir.mkdir()
    for split, count in (("train", 30), ("val", 10), ("test", 12)):
        (data_dir / f"{split}.jsonl").write_text("\n".join(json.dumps(owner_record(i, split)) for i in range(count)) + "\n")
    (data_dir / "build_info.json").write_text(json.dumps({"version": "2.4", "system_prompt": "TEST", "seed": 1}))
    s = module.Settings(smoke=False, data_zip=str(tmp_path / "missing.zip"), data_dir=str(data_dir),
                        doctor_keywords_csv="", use_semantic=False, output_dir=str(tmp_path / "run"))
    data = module.prepare_data(s)
    assert data["info"]["counts"] == {"train": 30, "val": 10, "test": 12}
    assert data["info"]["kind_by_language"]["train"] == {"findings": {"en": 30}}
    first = data["splits"]["train"][0]
    assert first["sources"][0]["citation"] == {"pmid": "12345678"}
    assert first["sources"][0]["evidence"]["study_type"] == "rct"       # from the record design (one source)
    gold = data["info"]["gold_check"]["train"]["overall"]
    assert gold["strict"] == gold["n"] == 30


def test_eval_only_scores_v2_on_val_with_its_own_layout(workspace):
    """v2 baseline: adapter from the zip (adapter/ inside), string source blocks, VAL only, no training."""
    from peft import LoraConfig, get_peft_model

    module = load_script()
    tmp_path, _zip, doctor = workspace
    data_dir = tmp_path / "data_str"
    data_dir.mkdir()
    for split, count in (("train", 12), ("val", 4), ("test", 4)):
        rows = []
        for i in range(count):
            rec = owner_record(i, split)
            rec["sources"] = f"[1] Trial. TEST Journal, 2019. PMID 12345678. Publication type (metadata or title): randomized controlled trial.\nAbstract: {SOURCE_EN}"
            rows.append(json.dumps(rec, ensure_ascii=False))
        (data_dir / f"{split}.jsonl").write_text("\n".join(rows) + "\n", encoding="utf-8")
    (data_dir / "build_info.json").write_text(json.dumps({"system_prompt": "TEST SYSTEM"}))
    hub_dir = tmp_path / "hub"
    base, _ = tiny()
    adapter = get_peft_model(base, LoraConfig(r=4, target_modules=["q_proj", "v_proj"], task_type="CAUSAL_LM"))
    adapter.save_pretrained(tmp_path / "zipsrc" / "adapter")
    hub_dir.mkdir(parents=True)
    with zipfile.ZipFile(hub_dir / "research_lora_v2_full.zip", "w") as archive:
        for path in (tmp_path / "zipsrc").rglob("*"):
            archive.write(path, path.relative_to(tmp_path / "zipsrc"))
    s = module.Settings(smoke=False, data_zip=str(tmp_path / "none.zip"), data_dir=str(data_dir), doctor_keywords_csv="",
                        local_hub_dir=str(hub_dir), load_in_4bit=False, use_semantic=False, output_dir=str(tmp_path / "eval"),
                        max_new_tokens=8, out_prefix="research_v2_eval")
    data = module.prepare_data(s)
    assert data["splits"]["val"][0]["sources_text"].startswith("[1] Trial.")
    model, tokenizer = tiny()
    reports = module.eval_only(s, data, module.Hub(s), model, tokenizer)
    assert set(reports) == {"val"} and reports["val"]["lexical_only"]["overall"]["n"] == 4
    saved = json.loads((hub_dir / "research_v2_eval" / "v2_baseline_report.json").read_text())
    assert saved["layout"] == "v2_single_user" and all(a["layout"] == "v2_single_user" for a in saved["answers"]["val"])
    s.eval_splits = ("val", "test")
    with pytest.raises(RuntimeError, match="test split"):
        module.eval_only(s, data, module.Hub(s), model, tokenizer)
