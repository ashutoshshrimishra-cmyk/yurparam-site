import json, os, zipfile, torch, spaces, gradio as gr
from huggingface_hub import snapshot_download, hf_hub_download
from transformers import AutoTokenizer, LlamaForCausalLM
from peft import PeftModel

path = snapshot_download("bharatgenai/AyurParam", local_dir="ayurparam", ignore_patterns=["*.py"])
cfg = json.load(open(f"{path}/config.json"))
cfg["architectures"] = ["LlamaForCausalLM"]
cfg["model_type"] = "llama"
cfg.pop("auto_map", None)
json.dump(cfg, open(f"{path}/config.json", "w"), indent=2)

z = hf_hub_download("ashutoshshrimishra/ayurparam-research-adapters",
                    "research_lora_v2_full.zip", token=os.environ["HF_TOKEN"])
zipfile.ZipFile(z).extractall("research")

tok = AutoTokenizer.from_pretrained(path)
model = LlamaForCausalLM.from_pretrained(path, torch_dtype=torch.bfloat16)
model = PeftModel.from_pretrained(model, "research/adapter", torch_device="cpu")
model.eval()

d = hf_hub_download("ashutoshshrimishra/ayurparam-research-adapters",
                    "DATA_V2.zip", token=os.environ["HF_TOKEN"])
SYSTEM = json.loads(zipfile.ZipFile(d).read("build_info.json"))["system_prompt"]

def build_prompt(question, sources):
    return f"{SYSTEM}\n\nSources:\n{sources}\n\nQuestion: {question}"

@spaces.GPU(duration=60)
def research(question, sources):
    model.to("cuda")
    msgs = [{"role": "user", "content": build_prompt(question, sources)}]
    text = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
    ids = tok(text, return_tensors="pt", add_special_tokens=False).to("cuda")
    ids.pop("token_type_ids", None)
    with torch.no_grad():
        out = model.generate(**ids, max_new_tokens=350, do_sample=False,
                             pad_token_id=tok.pad_token_id or tok.eos_token_id,
                             eos_token_id=tok.eos_token_id)
    return tok.decode(out[0][ids["input_ids"].shape[1]:], skip_special_tokens=True).strip()

gr.Interface(research, [gr.Textbox(label="Question"), gr.Textbox(label="Sources", lines=12)],
             gr.Textbox(label="Answer"), title="AyurParam Research",
             api_name="research").launch(show_error=True)
