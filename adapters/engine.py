from concurrent.futures import ThreadPoolExecutor
from hashlib import sha1
import os

from adapters.tokenization import partition, thinking_prompt_ids
from adapters.workspace import seed
from intracue.inputs import canonical
from intracue.memory import digest, require, sha
from intracue.run import save, emit


def tokenizer(cfg, model):
    from transformers import AutoTokenizer
    require(model.is_dir(), "Expected a local model snapshot")
    for name, expected in cfg["model_files"].items():
        data = (model / name).read_bytes()
        actual = sha(data) if len(expected) == 64 else sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
        require(actual == expected, "Wrong local metadata: " + name)
    return AutoTokenizer.from_pretrained(model, local_files_only=True)


def plan(cfg, cases, tok):
    is_wb = cfg["dataset"].startswith("wb_")
    ids = {}
    requests = []
    for c in cases:
        key = c["id"]
        if key not in ids:
            if is_wb:
                prompt = thinking_prompt_ids(tok, c["messages"])
                opener, closer = tok.convert_tokens_to_ids(["<think>", "</think>"])
                require(prompt.count(opener) == 1 and closer not in prompt, "Wrong prompt delimiters")
            else:
                prompt = tok.apply_chat_template(c["messages"], tokenize=True, add_generation_prompt=True,
                                                 enable_thinking=True, return_dict=True)["input_ids"]
            limit = {"med_main":32768, "med_gemma":16384, "med_9b":65536}.get(cfg["job"],12288)
            require(0 < len(prompt) <= limit - cfg["max_tokens"], "Input exceeds model capacity")
            ids[key] = prompt
        if is_wb:
            request = dict(cfg["sampling"], prompt=ids[key], seed=seed(cfg, key, c["draw"]))
        elif cfg["job"] == "med_gemma":
            request = dict(prompt_token_ids=ids[key])
        else:
            request = dict(cfg["sampling"], messages=c["messages"])
        requests.append(request)
    if "prompt_ids_sha256" in cfg:
        require(digest([[k, digest(v)] for k,v in ids.items()]) == cfg["prompt_ids_sha256"], "Prompt ID mismatch")
    if "precheck" in cfg:
        require(canonical(requests) == cfg["precheck"]["requests"], "Request validation failed")
    selected = [(c,r,ids[c["id"]]) for c,r in zip(cases, requests, strict=True) if c["draw"] == cfg.get("draw",0)]
    if "payload_sha256" in cfg:
        require(canonical([x[1] for x in selected]) == cfg["payload_sha256"], "Payload mismatch")
    require(len(selected) == cfg["n"], "Incomplete generation plan")
    return selected


def receipt(c, tokens, generated, finish, answer, request):
    require(finish in ("stop","length") and isinstance(answer, str), "Invalid response")
    return dict(id=c["id"], draw=c["draw"], answer=answer, finish_reason=finish,
                request_sha256=canonical(request), answer_sha256=sha(answer.encode()),
                input_ids_sha256=digest(tokens), generation_ids_sha256=digest(generated),
                context_sha256=sha(c["context"].encode()), messages_sha256=digest(c["messages"]))


def parse_response(cfg, item, raw, tok):
    c, request, prompt = item
    choice, = raw["choices"]
    generated = choice["token_ids"]
    received = choice.get("prompt_token_ids") or raw.get("prompt_token_ids")
    require(received == prompt and raw["model"] == cfg["model"], "Wrong model or prompt token IDs")
    require(0 < len(generated) <= cfg["max_tokens"] and all(type(v) is int for v in generated),
            "Invalid completion tokens")
    op, cl = tok.convert_tokens_to_ids(["<think>", "</think>"])
    stop = set(cfg["sampling"].get("stop_token_ids", [248046,248044]))
    parts = partition(generated, op, cl, stop)
    answer = tok.decode(parts["answer_token_ids"], skip_special_tokens=True, clean_up_tokenization_spaces=False)
    if cfg["job"] == "med_9b":
        msg = choice["message"]
        content = msg.get("content") or ""
        thinking = msg.get("reasoning") or msg.get("reasoning_content") or ""
        tt = tok.decode(parts["thinking_token_ids"], skip_special_tokens=True)
        require(content.strip() == answer.strip() and thinking.strip() == tt.strip(), "Native token boundary mismatch")
        answer = content
    row = receipt(c, prompt, generated, choice["finish_reason"], answer, request)
    if "seed" in request:
        row["seed"] = request["seed"]
    row["thinking_complete"] = parts["thinking_complete"]
    return row


def remote(cfg, plan_rows, port, tok, folder):
    import httpx
    wb = cfg["dataset"].startswith("wb_")
    route = "completions" if wb else "chat/completions"
    with httpx.Client(base_url=f"http://127.0.0.1:{port}/v1/", trust_env=False, follow_redirects=False,
                      timeout=1800) as client:
        models = client.get("models").raise_for_status().json()["data"]
        require(cfg["model"] in {m["id"] for m in models}, "Incorrect served model")
        def one(pair):
            index, item = pair
            result = client.post(route, json=item[1]).raise_for_status().json()
            row = parse_response(cfg, item, result, tok)
            save(folder / f"{index:05}.json", row)
            return row
        width = cfg["concurrency"]
        with ThreadPoolExecutor(max_workers=width) as pool:
            size = width if wb else len(plan_rows)
            for start in range(0,len(plan_rows),size):
                yield from pool.map(one, enumerate(plan_rows[start:start+size], start))


def gemma_answer(tok, generated):
    op = tok.encode("<|channel>thought\n", add_special_tokens=False)
    end = tok.convert_tokens_to_ids("<channel|>")
    tokens = list(generated)
    while tokens and tokens[-1] in (1,106,50):
        tokens.pop()
    if tokens[:len(op)] == op:
        require(tokens.count(end) <= 1, "Ambiguous channel")
        tokens = tokens[tokens.index(end)+1:] if end in tokens else []
    else:
        require(end not in tokens and tok.convert_tokens_to_ids("<|channel>") not in tokens, "Unknown channel")
    return tok.decode(tokens, skip_special_tokens=True)


def gemma(cfg, planned, model, tok, folder):
    from intracue.generation import devices
    require(len(devices()) == cfg["tp"] == cfg["engine_settings"]["tensor_parallel_size"]
            and cfg["tp"] in (1, 2), "Check Gemma tensor-parallel layout")
    os.environ.setdefault("VLLM_NO_USAGE_STATS","1")
    os.environ.setdefault("VLLM_USE_FLASHINFER_SAMPLER","0")
    require(os.environ["VLLM_USE_FLASHINFER_SAMPLER"] == "0", "Unexpected sampler")
    from vllm import LLM, SamplingParams
    engine = LLM(model=str(model), tokenizer=str(model), **cfg["engine_settings"])
    params = SamplingParams(**cfg["sampling"])
    width = cfg["concurrency"]
    for start in range(0,len(planned),width):
        batch = planned[start:start+width]
        result = engine.generate([r for _,r,_ in batch], params, use_tqdm=False)
        for i, ((c, request, ids), res) in enumerate(zip(batch, result, strict=True),start):
            require(list(res.prompt_token_ids) == ids, "Incorrect prompt IDs")
            o, = res.outputs
            sequence = list(o.token_ids)
            row = receipt(c, ids, sequence, o.finish_reason, gemma_answer(tok,sequence), request)
            save(folder / f"{i:05}.json", row)
            yield row


def generate(cfg, cases, model, port, out):
    tok = tokenizer(cfg,model)
    planned = plan(cfg, cases, tok)
    folder = out / "receipts"
    folder.mkdir()
    iterator = gemma(cfg,planned,model,tok,folder) if cfg["job"] == "med_gemma" else remote(cfg,planned,port,tok,folder)
    for i, row in enumerate(iterator,1):
        if i % 25 == 0 or i == len(planned):
            emit(dict(done=i, total=len(planned)))
        yield row
