import csv
import json

from intracue.inputs import JOBS, read, records
from intracue.memory import require, sha
from intracue.s2d import load_data
from prepare_data import SOURCES, encode, select, hotpotqa, medcalc, musique, load_bank

CONFIG = read("optimization.json")
ROSTERS = read("optimization_splits.json")


def check():
    require(set(CONFIG["profiles"]) == set(JOBS), "Incomplete profile registry")
    counts = {}
    for name, splits in ROSTERS.items():
        seen = set(SOURCES[name]["ids"])
        counts[name] = {}
        for split, spec in splits.items():
            ids = spec["ids"]
            require(ids and len(set(ids)) == len(ids) and not seen.intersection(ids), "Split overlap")
            seen.update(ids)
            counts[name][split] = len(ids)
            require(all(len(s) == 64 for s in spec["files"].values()), "Missing file checksum")
        counts[name]["test"] = len(SOURCES[name]["ids"])
    for job, p in CONFIG["profiles"].items():
        require(p["parent"] == "validation_best", f"Invalid checkpoint policy for {job}")
        require(("LT" in p["channels"]) == bool(p["layers"]) == bool(p["adapter"]), job)
        require(counts[JOBS[job]["dataset"]]["test"] == JOBS[job]["n"], job)
    return counts


def paired(dataset, fields, ids):
    for name, rows in fields.items():
        if dataset == "s2d":
            fields[name] = [dict(r, id=r.get("id", i)) for r, i in zip(rows, ids, strict=True)]
        require([r["id"] for r in fields[name]] == ids, "Unexpected split IDs in " + name)
    if dataset.startswith("wb_"):
        return [dict(p, item=i) for p, i in zip(fields["prompts"], fields["items"], strict=True)]
    if dataset == "hotpotqa":
        return [dict(q, **g) for q, g in zip(fields["data"], fields["gold"], strict=True)]
    return fields["data"]


def verify(dataset, part, files):
    spec = ROSTERS[dataset][part]
    require(set(files) == set(spec["files"]), "Incorrect input file set")
    rows = {}
    for k, raw in files.items():
        require(sha(raw) == spec["files"][k], f"Unexpected {dataset} {part} {k} bytes")
        rows[k] = [json.loads(line) for line in raw.decode("utf-8-sig").splitlines() if line.strip()]
    return paired(dataset, rows, spec["ids"])


def training_data(dataset, manifest):
    check()
    paths = json.loads(manifest.read_bytes())[dataset]
    out = []
    require(set(paths) == {"train", "validation"}, "Expected Train and Validation only")
    for part in ("train", "validation"):
        files = {key: (manifest.parent / p).read_bytes() for key, p in paths[part].items()}
        out.append(verify(dataset, part, files))
    return tuple(out)


def evaluation_data(dataset, manifest):
    paths = {key: manifest.parent / p for key, p in json.loads(manifest.read_bytes())[dataset].items()}
    if dataset == "s2d":
        questions, labels, _ = load_data(paths["data"])
        return [dict(id=k, question=v, answer=labels[k]) for k, v in questions.items()]
    mapping = {"hotpotqa": {"data": "inference", "gold": "gold"},
               "medcalc": {"data": "split"}, "musique": {"data": "split"}}
    roles = mapping.get(dataset, {"items": "items", "prompts": "prompts"})
    return paired(dataset, {k: records(paths[k], dataset, role) for k, role in roles.items()},
                  SOURCES[dataset]["ids"])


def project(dataset, part, source, prompts):
    ids = ROSTERS[dataset][part]["ids"]
    if dataset == "s2d":
        return {"data": source.read_bytes()}
    if dataset == "hotpotqa":
        return hotpotqa(select(json.loads(source.read_bytes()), ids, "_id"))
    if dataset == "musique":
        with source.open(encoding="utf-8-sig") as f:
            rows = select((json.loads(s) for s in f if s.strip()), ids)
        return {"data": encode(map(musique, rows))}
    if dataset == "medcalc":
        def convert(row):
            result = medcalc(row)
            result["id"] = result["id"].replace("-test-", "-train-")
            return result
        with source.open(encoding="utf-8-sig", newline="") as f:
            return {"data": encode(select(map(convert, csv.DictReader(f)), ids))}
    require(prompts is not None, "Provide the frozen WorkspaceBench prompt bank")
    bank = (load_bank(source)[1] if dataset == "wb_wrong_intermediate"
            else json.loads(source.read_bytes())["items"])
    family = dataset.removeprefix("wb_")
    questions = json.loads(prompts.read_bytes())["items"]
    return {"items": encode(select(bank, ids)),
            "prompts": encode(select((r for r in questions if r["family"] == family), ids))}


def prepare(dataset, source, validation, prompts, out):
    check()
    require(dataset != "s2d" or validation, "S2D requires separate Train and Validation files")
    manifest = {}
    exports = {}
    for part in ("train", "validation"):
        path = validation if part == "validation" and validation else source
        files = project(dataset, part, path, prompts)
        verify(dataset, part, files)
        manifest[part] = {}
        for key, raw in files.items():
            name = part + "_" + key + ".jsonl"
            manifest[part][key] = name
            exports[name] = raw
    out.mkdir(parents=True, exist_ok=False)
    for name, raw in exports.items():
        (out / name).write_bytes(raw)
    (out / "training.json").write_text(json.dumps({dataset: manifest}, indent=2) + "\n")
    return {"dataset": dataset, "counts": [len(x) for x in training_data(dataset, out / "training.json")]}


def synthetic(dataset, split, n):
    rows = []
    for i in range(n):
        key = f"{split}_{i}"
        question = "Fictional case " + key + ": read the example carefully."
        row = dict(id=key, question=question, answer="violet")
        if dataset == "s2d":
            row.update(question="Fictional example " + key + ". Sneezing, itching and watery eyes after pollen exposure.",
                       answer="allergy")
        if dataset == "medcalc":
            row.update(input=question + " Compute two plus two.", answer="4", calculator_id=4,
                       category="toy", lower_limit="4", upper_limit="4")
        elif dataset == "hotpotqa":
            row.update(passages=[dict(title="Example", text="[0] The badge is violet.")],
                       supporting_facts=[["Example", 0]])
        elif dataset == "musique":
            row.update(input="Question\n" + question + "\n\nPassages\n[0] Example\nThe badge is violet.",
                       aliases=[], support_idxs=[0])
        elif dataset.startswith("wb_"):
            row.update(reader_prompt=question, item={"id": key, "mc":{"gold":"violet"}}, pos=0, site_token="x")
        rows.append(row)
    return rows
