from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import os
import sys

from .memory import digest, require, sha
from .s2d import CFG, VARIANTS, parse


def check_model(directory):
    for name, key in (("tokenizer.json", "tokenizer_sha256"), ("chat_template.jinja", "template_sha256")):
        require(sha((directory / name).read_bytes()) == CFG[key], f"Unexpected {name}")
    shards = set(json.loads((directory / "model.safetensors.index.json").read_bytes())["weight_map"].values())
    require(bool(shards), "No model shards")
    checked = 0
    for part in shards:
        require((directory / part).is_file(), f"Missing shard {part}")
        meta = directory / ".cache/huggingface/download" / (part + ".metadata")
        if meta.is_file():
            require(meta.read_text().splitlines()[0].strip() == CFG["revision"], "Model revision mismatch")
            checked += 1
    if directory.name == CFG["revision"] and directory.parent.name == "snapshots":
        return "snapshot path"
    if checked == len(shards):
        return "shard metadata"
    print("Warning: the weight revision is not confirmed by local metadata.", file=sys.stderr)
    return "unverified"


def devices():
    value = os.environ.get("CUDA_VISIBLE_DEVICES", "")
    ids = [i.strip() for i in value.split(",")]
    require(all(i.isdigit() or i.startswith("GPU-") for i in ids) and len(set(ids)) == len(ids),
            "Set CUDA_VISIBLE_DEVICES to the GPUs allocated to this job")
    return ids


def serve(directory, port):
    require(len(devices()) == 2, "TP2 requires exactly two allocated visible GPUs")
    require(1 <= port <= 65535, "Invalid port")
    print("Model revision check:", check_model(directory), flush=True)
    os.environ.update(VLLM_NO_USAGE_STATS="1", NCCL_P2P_DISABLE="1", NCCL_IB_DISABLE="1",
                      NCCL_SOCKET_IFNAME="lo", VLLM_USE_FLASHINFER_SAMPLER="0")
    cmd = ["vllm", "serve", str(directory.resolve()), "--served-model-name", CFG["model"],
           "--host", "127.0.0.1", "--port", str(port), "--tensor-parallel-size", "2",
           "--dtype", "bfloat16", "--language-model-only", "--disable-custom-all-reduce",
           "--max-model-len", "131072", "--max-num-seqs", "24", "--gpu-memory-utilization", "0.90",
           "--reasoning-parser", "qwen3", "--enable-prefix-caching", "--seed", "0"]
    os.execvp(cmd[0], cmd)


def request_body(messages):
    return {"model": CFG["model"], "messages": messages, "temperature": CFG["temperature"],
            "top_p": CFG["top_p"], "seed": CFG["seed"], "max_tokens": CFG["max_tokens"],
            "n": 1, "chat_template_kwargs": {"enable_thinking": CFG["thinking"]}}


def save_prediction(out, item, answer, reason, extra):
    row = {"id": item["id"], "prediction": parse(answer), "finish_reason": reason,
           "context_hash": item["context_hash"], "answer_sha256": sha(answer.encode()), **extra}
    with (out / "predictions" / (item["id"] + ".json")).open("x", encoding="utf-8") as stream:
        json.dump(row, stream, ensure_ascii=False, allow_nan=False)


def run_vllm(items, out, variant, port, concurrency=None):
    import httpx
    require(1 <= port <= 65535, "Invalid port")
    endpoint = f"http://127.0.0.1:{port}/v1"
    with httpx.Client(trust_env=False, timeout=900, follow_redirects=False) as client:
        names = client.get(endpoint + "/models").raise_for_status().json()["data"]
        require(CFG["model"] in {item["id"] for item in names}, "Served model name mismatch")

        def one(item):
            payload = request_body(item["messages"])
            result = client.post(endpoint + "/chat/completions", json=payload).raise_for_status().json()
            require(result["model"] == CFG["model"], "Response model mismatch")
            choice, = result["choices"]
            require(choice["finish_reason"] in ("stop", "length"), "Unexpected finish reason")
            msg = choice["message"]
            answer = msg.get("content") or ""
            require("</think>" not in answer and "<think>" not in answer,
                    "Expected a server with the qwen3 reasoning parser")
            require(answer.strip() or choice["finish_reason"] == "length", "Empty response")
            save_prediction(out, item, answer, choice["finish_reason"], {"request_sha256": digest(payload)})

        with ThreadPoolExecutor(max_workers=concurrency or VARIANTS[variant]["concurrency"]) as pool:
            list(pool.map(one, items))


def tokenize(tokenizer, messages):
    options = {"enable_thinking": CFG["thinking"], "add_generation_prompt": True}
    text = tokenizer.apply_chat_template(messages, tokenize=False, **options)
    encoded = tokenizer.apply_chat_template(messages, tokenize=True, **options)
    ids = list(encoded["input_ids"] if hasattr(encoded, "keys") else encoded)
    require(ids == tokenizer(text, add_special_tokens=False)["input_ids"], "Template token mismatch")
    return ids


def partition(generated, opening, closing):
    eos = (248046, 248044)
    require(opening not in generated and generated.count(closing) <= 1
            and not any(t in eos for t in generated[:-1]), "Unexpected reasoning or stop markers")
    stopped = bool(generated and generated[-1] in eos)
    tokens = generated[:-1] if stopped else generated
    i = tokens.index(closing) if closing in tokens else len(tokens)
    return tokens[:i], tokens[i + 1:], "stop" if stopped else "length"


def tokenizer_for(path):
    from transformers import AutoTokenizer
    return AutoTokenizer.from_pretrained(path, local_files_only=True)


def validate_tokens(model, items):
    tokenizer = tokenizer_for(model)
    pairs = [[x["id"], tokenize(tokenizer, x["messages"])] for x in items]
    expected = VARIANTS["intracue"]["prompt_ids_sha256"]
    require(digest(pairs) == expected, "Main input token IDs differ from the original run")
    return {k: digest(tokens) for k, tokens in pairs}
