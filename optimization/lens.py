import math
import re
from functools import lru_cache

from adapters.tokenization import partition
from intracue.memory import digest, require
from .data import CONFIG
from .alignment import compare, words

READER = CONFIG["reader"]


def split(tok, prompt, generated, gemma):
    if gemma:
        start = tok.encode("<|channel>thought\n", add_special_tokens=False)
        close = tok.convert_tokens_to_ids("<channel|>")
        tokens = list(generated)
        while tokens and tokens[-1] in (1, 106, 50):
            tokens.pop()
        if tokens[:len(start)] != start:
            require(close not in tokens and tok.convert_tokens_to_ids("<|channel>") not in tokens,
                    "Unrecognized native reasoning channel")
            return [], tokens, len(prompt), None
        require(tokens.count(close) <= 1, "Ambiguous reasoning channel")
        index = tokens.index(close) if close in tokens else len(tokens)
        return (tokens[len(start):index], tokens[index + 1:], len(prompt) + len(start),
                len(prompt) + index if index < len(tokens) else None)
    op, cl = tok.convert_tokens_to_ids(["<think>", "</think>"])
    require(prompt.count(op) == 1 and cl not in prompt, "Unexpected Qwen prompt framing")
    parts = partition(generated, op, cl, {248046, 248044})
    tt = parts["thinking_token_ids"]
    return tt, parts["answer_token_ids"], len(prompt), len(prompt) + len(tt) if cl in generated else None


def sites(profile, prompt_n, start, length, close):
    positions = profile["positions"]
    if positions == "thinking_tail_12":
        return [(f"TT_end_minus_{i-1:02d}", start + length - i) for i in range(min(length, 12), 0, -1)]
    if positions == "prompt_window_32":
        require(prompt_n >= 32, "Short activation window")
        return [(f"I-{i}", prompt_n - i) for i in range(32, 0, -1)]
    idx = [prompt_n - 1] + [start + math.ceil(length * i / 4) - 1 if length else None
                            for i in (1, 2, 3)] + [close]
    return [("P" + str(i), idx[i]) for i in positions if idx[i] is not None]


def valid(text):
    tokens = re.findall(r"[\w%]+", text.casefold())
    if not re.search(r"[A-Za-z0-9]", text):
        return False
    grams = list(zip(tokens, tokens[1:], tokens[2:]))
    return len(tokens) < 24 or len(set(grams)) / len(grams) >= .25


def gate(feedback):
    rows = [dict(input=r["input"], raw_output=r["AT"], correct=r["correct"]) for r in feedback]
    outputs = [r["LT"][0]["text"] if r["LT"] else "" for r in feedback]
    matches = compare(rows, outputs) if len(rows) > 2 else None
    for i, (row, out) in enumerate(zip(rows, outputs, strict=True)):
        match = bool(words(out) & (words(row["input"]) | words(row["raw_output"])))
        if not match or (matches and not (matches[i]["top1"] and matches[i]["margin"] > 0)):
            feedback[i]["LT"] = []


def seed_for(job, key, layer, selected):
    def seed(obj):
        return int(digest(obj)[:15], 16)
    if job.startswith("hp_"):
        seeds = [seed([CONFIG["seed"], "reader", key, layer, p]) for layer in CONFIG["profiles"][job]["layers"] for p, _ in selected]
        return seed(["matched-batch", seeds])
    return seed([CONFIG["seed"], "reader", key, layer])


def chat(tok, text):
    result = tok.apply_chat_template([{"role":"user", "content":text}], tokenize=True,
                                     add_generation_prompt=True, enable_thinking=False)
    return list(result["input_ids"] if hasattr(result, "keys") else result)


@lru_cache(maxsize=64)
def carrier(tok, layer, gemma):
    codes = [ord(READER["gemma_slot"])] if gemma else range(0x3200, 0x3400)
    for code in codes:
        char = chr(code)
        values = tok(char, add_special_tokens=False)["input_ids"]
        if len(values) != 1:
            continue
        if gemma:
            require(values[0] == READER["gemma_token"], "Wrong Gemma slot token")
        ids = chat(tok, READER["prompt"].format(layer=layer, char=char))
        if ids.count(values[0]) == 1:
            return ids, ids.index(values[0])
    raise ValueError("No unique activation slot")


def capture(net, sequence, layers, selected, prefix):
    import torch
    base = net.get_base_model()
    model = getattr(base.model, "language_model", base.model)
    device = base.get_input_embeddings().weight.device
    result = {}
    for group in ([[site] for site in selected] if prefix else [selected]):
        indices = [i for _, i in group]
        require(all(0 <= i < len(sequence) for i in indices), "Invalid capture index")
        ids = torch.tensor([sequence[:max(indices)+1]], device=device)
        def hook(layer):
            def collect(module, args, output):
                hidden = output[0] if isinstance(output, tuple) else output
                require(hidden.shape[1] == ids.shape[1], "Unexpected replay length")
                for name, index in group:
                    result[layer, name] = hidden[0, index].detach().clone().to(device)
            return collect
        handles = []
        try:
            for layer in layers:
                handles.append(model.layers[layer].register_forward_hook(hook(layer)))
            with net.disable_adapter():
                model(input_ids=ids, use_cache=False)
        finally:
            for h in handles:
                h.remove()
    require(len(result) == len(layers)*len(selected), "Incomplete activation capture")
    return result


def decode_batch(net, tok, layer, vectors, seed, gemma):
    import torch
    layers = layer if isinstance(layer, list) else [layer] * len(vectors)
    prompts = [carrier(tok, l, gemma) for l in layers]
    width = max(len(p[0]) for p in prompts)
    pad = tok.pad_token_id or tok.eos_token_id
    packed = [[pad]*(width-len(v)) + v for v, _ in prompts]
    slots = [i+width-len(v) for v,i in prompts]
    slot = slots[0]
    vectors = vectors.float()
    norms = vectors.norm(dim=-1, keepdim=True)
    require(torch.isfinite(norms).all() and (norms > 0).all(), "Invalid latent vectors")
    vector = READER["alpha"] * vectors / norms.clamp_min(1e-9)
    ids = torch.tensor(packed, device=vectors.device)
    mask = torch.tensor([[0]*(width-len(v))+[1]*len(v) for v, _ in prompts], device=vectors.device)
    opts = {k: READER[k] for k in ("temperature", "top_p", "top_k", "max_new_tokens")}
    opts.update(attention_mask=mask, do_sample=True, use_cache=True)
    torch.manual_seed(seed)
    if gemma:
        hits = []
        def inject(module, args, output):
            if args[0].shape == ids.shape:
                require(not hits and torch.equal(args[0], ids), "Unexpected activation slot")
                result = output.clone()
                result[:, slot] = vector.to(output)
                hits.append(True)
                return result
            return output
        handle = net.get_base_model().model.language_model.embed_tokens.register_forward_hook(inject)
        try:
            sampled = net.generate(input_ids=ids, pad_token_id=0, eos_token_id=[1, 106, 50], **opts)
        finally:
            handle.remove()
        require(hits == [True], "Activation was not injected")
        gen = sampled[:, ids.shape[1]:]
    else:
        embed = net.get_input_embeddings()(ids)
        embed[list(range(len(vectors))), slots] = vector.to(embed)
        first = getattr(net.get_base_model().model, "language_model", net.get_base_model().model).layers[0]
        confirmed = []
        def verify(module, args, kwargs):
            value = args[0] if args else kwargs.get("hidden_states")
            if not confirmed and value is not None and value.shape[1] == ids.shape[1]:
                confirmed.append(bool(torch.equal(value, embed.to(value))))
        with first.register_forward_pre_hook(verify, with_kwargs=True):
            gen = net.generate(inputs_embeds=embed, pad_token_id=tok.pad_token_id or tok.eos_token_id, **opts)
        require(confirmed == [True], "Reader input injection mismatch")
    return tok.batch_decode(gen, skip_special_tokens=True)


def ao(net, tok, layer, vectors):
    import torch
    question = ("What specific problem is the model considering? Identify the relevant facts or "
                "constraints and the reasoning it seems to be using. Be concise.")
    carrier_ids = chat(tok, f"Layer: {layer}\n" + " ?" * 32 + " \n" + question)
    ids = torch.tensor([carrier_ids], device=vectors.device)
    pos = (ids[0] == 2360).nonzero().flatten()
    require(len(pos) == len(vectors) == 32, "Observer slot mismatch")
    hits = []
    def inject(module, args, output):
        h = output[0] if isinstance(output, tuple) else output
        if h.shape[1] > 1:
            require(h.shape[1] == ids.shape[1] and not hits, "Unexpected observer prefix")
            before = h[:, pos, :].clone()
            h[:, pos, :] = before + torch.nn.functional.normalize(vectors.to(h)[None], dim=-1) * before.norm(
                dim=-1, keepdim=True)
            hits.append(float((h[:, pos, :] - before).float().norm()))
        return output
    handle = net.get_base_model().model.language_model.layers[1].register_forward_hook(inject)
    try:
        seq = net.generate(input_ids=ids, attention_mask=torch.ones_like(ids), do_sample=False,
                           max_new_tokens=56, use_cache=True)
    finally:
        handle.remove()
    require(len(hits) == 1 and hits[0] > 0, "No observer injection")
    return tok.decode(seq[0, ids.shape[1]:], skip_special_tokens=True).strip()


def extract(job, key, net, tok, sequence, selected, rollout_id):
    import torch
    if not selected:
        return []
    profile = CONFIG["profiles"][job]
    layers = profile["layers"]
    records = []
    with torch.inference_mode():
        captured = capture(net, sequence, layers, selected, job == "mu")
        require(all(not m.disable_adapters for m in net.modules() if hasattr(m,"lora_A")
                    and len(m.lora_A)), "Adapter is disabled during readout")
        if job.startswith("hp_"):
            distinct = {}
            for name, index in selected:
                distinct.setdefault(index, name)
            selected = [(name, i) for i,name in distinct.items()]
            keys = [(l, name, index) for l in layers for name, index in selected]
            vectors = torch.stack([captured[l, name] for l, name, _ in keys])
            seed = seed_for(job, key, None, selected)
            texts = decode_batch(net, tok, [l for l, _, _ in keys], vectors, seed, False)
            for (l, name, index), text in zip(keys, texts, strict=True):
                records.append(dict(layer=l, position=name, index=index, seed=seed,
                                    source=rollout_id, text=text, valid=valid(text)))
            return records
        for layer in layers:
            vectors = torch.stack([captured[layer, name] for name, _ in selected])
            if job == "s2d_gemma":
                text = ao(net, tok, layer, vectors)
                records.append(dict(layer=layer, position="last_32", text=text, source=rollout_id,
                                    indices=[i for _, i in selected], valid=bool(text)))
                continue
            seed = seed_for(job, key, layer, selected)
            texts = decode_batch(net, tok, layer, vectors, seed, job == "med_gemma")
            for (position, index), text in zip(selected, texts, strict=True):
                records.append(dict(layer=layer, position=position, index=index, seed=seed,
                                    source=rollout_id, text=text, valid=valid(text)))
    return records
