import json
from intracue.inputs import canonical, records
from intracue.memory import require, sha, limit_context
from intracue.run import save


def seed(cfg, key, draw):
    return cfg["seed_by_id"][key] + (draw - cfg["draw"]) * cfg["stride"]


def prepare(cfg, paths, get):
    prompts = records(paths["prompts"], cfg["dataset"], "prompts")
    items = records(paths["items"], cfg["dataset"], "items")
    ids = [p["id"] for p in prompts]
    require(ids == [x["id"] for x in items] and set(ids) == set(cfg["seed_by_id"]), "Different roster")
    if "seed_map_sha256" in cfg:
        require(canonical([{k: seed(cfg, k, d) for k in ids} for d in range(3)]) == cfg["seed_map_sha256"],
                "Wrong seed mapping")
    if "seed_sha256" in cfg:
        require(canonical([seed(cfg, k, cfg["draw"]) for k in ids]) == cfg["seed_sha256"], "Wrong seeds")
    for d in range(3):
        for row in prompts:
            text = row["reader_prompt"]
            context = limit_context(get(text), 20000, "reject")
            messages = [dict(role="system", content=context), dict(role="user", content=text)]
            yield dict(id=row["id"], context=context, draw=d, messages=messages)


def write_readouts(prompts, outputs, folder):
    answers = {x["id"]: x["answer"] for x in outputs}
    require(len(prompts) == len(outputs) == len(answers) and set(answers) == {x["id"] for x in prompts},
            "Readout coverage mismatch")
    source = folder / "readouts.jsonl"
    with source.open("x", encoding="utf-8") as stream:
        for p in sorted(prompts, key=lambda row: row["id"]):
            require(type(p["pos"]) is int and isinstance(p["site_token"], str), "Invalid site")
            row = dict(id=p["id"], layer=44, pos=p["pos"], token=p["site_token"], samples=[answers[p["id"]]])
            print(json.dumps(row, ensure_ascii=False), file=stream)
    save(folder / "readouts.jsonl.meta.json", dict(reads="full", sampling="prose1", layers=[44],
         reader="prompt_only:qwen3.6-27b", protocol="reply-free-v2"))
    return source


def score(cfg, paths, outputs, out):
    prompts = records(paths["prompts"], cfg["dataset"], "prompts")
    source = write_readouts(prompts, outputs, out)
    return dict(scoring_status="pending", n=len(outputs), judged=0, draw=cfg["draw"],
                readouts_sha256=sha(source.read_bytes()), unjudged=len(outputs),
                empty=sum(not x["answer"].strip() for x in outputs))
