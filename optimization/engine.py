from contextlib import nullcontext
from hashlib import sha256
import importlib.metadata
import os

from adapters import engine
from adapters.tokenization import thinking_prompt_ids
from intracue.generation import check_model, tokenize
from intracue.inputs import JOBS
from intracue.memory import require, digest
from .data import CONFIG
from .editors import local
from .lens import READER, split, sites, extract


def weight_hash(directory):
    path = directory / "adapter_model.safetensors"
    with path.open("rb") as f:
        h = sha256()
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
        return h.hexdigest()


def seed(job, key, stage):
    if not job.startswith("wb_"):
        return CONFIG["seed"]
    if stage == "test":
        return JOBS[job]["seed_by_id"][key]
    return CONFIG["seed"]


def packet(tok, ids, generated, job, key, sampling_seed):
    tt, at, start, close = split(tok, ids, generated, job.endswith("_gemma"))
    def decode(tokens):
        return tok.decode(tokens, skip_special_tokens=True, clean_up_tokenization_spaces=False)
    return dict(AT=decode(at), TT=decode(tt), sha256=digest([key, ids, generated]),
                prompt_sha256=digest(ids), generated_sha256=digest(generated), seed=sampling_seed,
                prompt_n=len(ids), generated_n=len(generated), thinking_n=len(tt),
                sites=sites(CONFIG["profiles"][job], len(ids), start, len(tt), close))


class Engine:
    def __init__(self, job, model, adapter=None, port=None, train=True, device="auto"):
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
        from transformers import AutoModelForCausalLM
        import torch
        self.job, self.port = job, port
        self.spec = JOBS[job]
        self.profile = CONFIG["profiles"][job]
        self.gemma = job.endswith("_gemma")
        self.wb = job.startswith("wb_")
        self.reader = bool(train and self.profile["adapter"])
        require(self.reader == bool(adapter), "Supply a reader adapter exactly for training with LT")
        require(model.is_dir(), "Expected local model weights")
        reference = JOBS["med_gemma" if self.gemma else "med_9b" if job.endswith("_9b") else "med_main"]
        require(self.spec["revision"] == reference["revision"], "Unexpected generator revision")
        self.tok = engine.tokenizer(reference, model)
        verified_revision = model.parent.name == "snapshots" and model.name == reference["revision"]
        if self.spec["model"] == "qwen3.6-27b":
            verified_revision = check_model(model) != "unverified"
        elif model.parent.name == "snapshots":
            require(verified_revision, "Different local model revision")
        self.info = dict(backend="vllm" if port else "transformers", model=self.spec["model"],
                         target_revision=self.spec["revision"], snapshot_metadata_verified=verified_revision,
                         dtype="bfloat16", versions={k: importlib.metadata.version(k)
                         for k in ("torch", "transformers", "tokenizers")})
        if self.reader:
            ref = READER["adapters"][self.profile["adapter"]]
            if adapter.parent.name == "snapshots":
                require(adapter.name == ref["revision"], "Wrong reader revision")
            actual = weight_hash(adapter)
            require(actual == ref.get("weight_sha256", actual), "Wrong reader weights")
            self.info.update(adapter_sha256=actual, target_adapter_revision=ref["revision"],
                             peft=importlib.metadata.version("peft"))
        if port and not self.reader:
            return
        require(torch.cuda.is_available() and torch.cuda.is_bf16_supported(), "A BF16 GPU is required")
        cls = AutoModelForCausalLM
        if self.gemma:
            from transformers import Gemma4ForConditionalGeneration
            cls = Gemma4ForConditionalGeneration
        self.info.update(gpus=[torch.cuda.get_device_name(i) for i in range(torch.cuda.device_count())],
                         cuda=torch.version.cuda, placement=device)
        base = cls.from_pretrained(model, local_files_only=True, dtype=torch.bfloat16,
                                   device_map="auto" if device == "auto" else {"": 0},
                                   attn_implementation="sdpa")
        self.net = self.base = base
        if self.reader:
            from peft import PeftModel
            self.net = PeftModel.from_pretrained(base, str(adapter), local_files_only=True, is_trainable=False)
            self.base = self.net.get_base_model()
            self.lora = next(m for m in self.net.modules() if hasattr(m,"lora_A") and len(m.lora_A))
        self.net.eval().requires_grad_(False)
        require(not any(p.requires_grad for p in self.net.parameters()), "Unfrozen parameters")

    def generate(self, messages, key, stage):
        import torch
        tok = self.tok
        ids = thinking_prompt_ids(tok, messages) if self.wb else tokenize(tok, messages)
        cap = self.profile["test_max_tokens" if stage == "test" else "train_max_tokens"]
        stop = [1, 106, 50] if self.gemma else [248046, 248044]
        value = seed(self.job, key, stage)
        sampling = self.wb if stage == "test" else self.profile["sampling_during_optimization"]
        params = {"temperature":1., "top_p":.95, "top_k":64} if sampling else {"temperature":0}
        if self.port:
            body = dict(model=self.spec["model"], prompt=ids, max_tokens=cap, seed=value,
                        n=1, stream=False, return_token_ids=True, add_special_tokens=False,
                        stop_token_ids=stop, **params)
            data = local(self.port, "completions", body)
            choice, = data["choices"]
            received = choice.get("prompt_token_ids") or data.get("prompt_token_ids")
            require(received == ids and data["model"] == body["model"], "Model or prompt IDs differ")
            require(choice["finish_reason"] in ("stop", "length"), "Aborted generation")
            generated = choice["token_ids"]
        else:
            opts = dict(do_sample=sampling, max_new_tokens=cap, eos_token_id=stop, use_cache=True,
                        pad_token_id=0 if self.gemma else 248044, num_beams=1, disable_compile=True)
            if sampling:
                opts.update(params)
            else:
                opts.update(temperature=None, top_k=None, top_p=None)
            device = self.base.get_input_embeddings().weight.device
            x = torch.tensor([ids], device=device)
            if not self.gemma:
                opts.update(position_ids=torch.arange(len(ids), device=device).unsqueeze(0),
                            cache_implementation="dynamic")
            with (self.net.disable_adapter() if self.reader else nullcontext()), torch.inference_mode():
                require(not self.reader or self.lora.disable_adapters, "Reader active during generation")
                torch.manual_seed(value)
                seq, = self.base.generate(input_ids=x, attention_mask=torch.ones_like(x), **opts).tolist()
            require(seq[:len(ids)] == ids, "Generated prefix changed")
            generated = seq[len(ids):]
        require(0 < len(generated) <= cap and all(type(x) is int for x in generated), "Invalid token sequence")
        output = packet(tok, ids, generated, self.job, key, value)
        output["length_stop"] = len(generated) == cap and generated[-1] not in stop
        if stage in ("train", "preview") and self.reader:
            require(not self.lora.disable_adapters, "Reader was left disabled")
            if getattr(self, "workspace_records", False):
                output["_sequence"] = (ids, generated)
            output["LT"] = extract(self.job, key, self.net, tok, ids+generated,
                                   output["sites"], output["sha256"])
        return output


class DemoEngine:
    info = {"backend": "synthetic", "model": "fixture"}

    def __init__(self, job):
        self.job = job

    def generate(self, messages, key, stage):
        content = "\n".join(x["content"] for x in messages)
        edited = "Check the output format" in content
        name = "violet" if edited else "gray"
        if self.job.startswith("med_"):
            answer = "Answer: " + ("4" if edited else "5")
        elif self.job.startswith("s2d"):
            answer = "[DIAGNOSIS]" + ("allergy" if edited else "gray") + "[/DIAGNOSIS]"
        elif self.job.startswith("hp"):
            answer = 'Supporting Facts: [["Example", 0]]\nAnswer: ' + name
        elif self.job == "mu":
            answer = 'Supporting Passages: [0]\nAnswer: ' + name
        else:
            answer = name
        p = CONFIG["profiles"][self.job]
        points = sites(p, 64, 64, 16, 80)
        source = digest([key, content, answer])
        item = dict(AT=answer, TT="Synthetic reasoning", sha256=source, prompt_sha256=digest(content),
                    generated_sha256=digest(answer), seed=42, prompt_n=64, generated_n=20, thinking_n=16,
                    sites=points, length_stop=False)
        if stage in ("train", "preview") and p["adapter"]:
            if self.job == "s2d_gemma":
                points = [("last_32", 63)]
            item["LT"] = [dict(layer=l, position=pos, index=i, text="Fictional evidence",
                               valid=True, source=source) for l in p["layers"] for pos,i in points]
        return item
