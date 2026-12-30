import argparse
import csv
import json
import os
from pathlib import Path
import re
import unicodedata

from intracue.inputs import SPLITS, read
from intracue.memory import digest, require, sha
from intracue.s2d import load_data
from vendor.wsbench.banks import load_bank

SOURCES = read("sources.json")
PATHS = read("paths.example.json")


def roster(dataset):
    ids = SOURCES[dataset]["ids"]
    split = SPLITS[dataset]
    require(len(ids) == len(set(ids)) == split["count"], f"Invalid roster for {dataset}")
    require(digest(ids) == split["ordered_ids_sha256"], f"Wrong ID order for {dataset}")
    return ids


def select(rows, ids, key="id"):
    chosen = {}
    wanted = set(ids)
    for row in rows:
        ident = row[key]
        if ident in wanted:
            require(ident not in chosen, f"Duplicate source ID {ident}")
            chosen[ident] = row
    require(len(chosen) == len(ids), f"Missing {len(ids) - len(chosen)} evaluation rows")
    return [chosen[ident] for ident in ids]


def encode(rows, sort=False):
    return "".join(json.dumps(r, sort_keys=sort, ensure_ascii=False, allow_nan=False) + "\n"
                   for r in rows).encode("utf-8")


def hotpotqa(rows):
    questions, labels = [], []
    for row in rows:
        key, question = row["_id"], row["question"]
        passages = []
        for title, sentences in row["context"]:
            text = "\n".join(f"[{i}] {sentence}" for i, sentence in enumerate(sentences))
            passages.append(dict(title=title, text=text))
        normalized = unicodedata.normalize("NFKC", question).casefold()
        group = sha(" ".join(re.findall(r"\w+", normalized)).encode())
        questions.append(dict(id=key, question=question, passages=passages))
        labels.append(dict(id=key, answer=row["answer"], aliases=[], group=group,
                           stratum=row["type"], level=row["level"],
                           supporting_facts=row["supporting_facts"]))
    return {"data": encode(questions, sort=True), "gold": encode(labels, sort=True)}


def musique(row):
    require(row["answerable"], "Use the MuSiQue-Ans development split")
    blocks = row["paragraphs"]
    passages = "\n\n".join(f"[{p['idx']}] {p['title']}\n{p['paragraph_text']}" for p in blocks)
    return dict(id=row["id"], group_id=row["id"], hops=len(row["question_decomposition"]),
                input=f"Question\n{row['question']}\n\nPassages\n{passages}", answer=row["answer"],
                aliases=row["answer_aliases"], support_idxs=[p["idx"] for p in blocks if p["is_supporting"]])


def medcalc(row):
    number = int(row["Row Number"])
    note, question = row["Patient Note"], row["Question"]
    note_id = row["Note ID"].casefold()
    match = re.fullmatch(r"(pmc-\d+|trec-(?:ct|cds)-\d+)-\d+", note_id)
    return dict(id=f"medcalc-v108-test-{number:05d}", input=f"Patient Note:\n{note}\n\nQuestion:\n{question}",
                answer=row["Ground Truth Answer"], row_number=number, calculator_id=int(row["Calculator ID"]),
                calculator_name=row["Calculator Name"], category=row["Category"], question=question,
                patient_note=note, note_id=note_id, group_id=match[1] if match else note_id,
                lower_limit=row["Lower Limit"], upper_limit=row["Upper Limit"], output_type=row["Output Type"])


def prepare(dataset, source, prompts=None):
    ids = roster(dataset)
    if dataset == "s2d":
        questions, _, fingerprint = load_data(source)
        raw = source.read_bytes()
        require(sha(raw) == fingerprint and list(questions) == ids, "Symptom data changed")
        return {"data": raw}
    if dataset == "hotpotqa":
        return hotpotqa(select(json.loads(source.read_bytes()), ids, "_id"))
    if dataset == "musique":
        with source.open(encoding="utf-8-sig") as f:
            rows = select((json.loads(line) for line in f if line.strip()), ids)
        return {"data": encode(map(musique, rows))}
    if dataset == "medcalc":
        with source.open(encoding="utf-8-sig", newline="") as f:
            rows = select(map(medcalc, csv.DictReader(f)), ids)
        return {"data": encode(rows)}
    family = dataset.removeprefix("wb_")
    if family == "model_multihop":
        bank = json.loads(source.read_bytes())["items"]
    elif family == "wrong_intermediate":
        _, bank = load_bank(source)
    else:
        raise ValueError("Unknown dataset")
    records = json.loads(prompts.read_bytes())["items"]
    subset = select((r for r in records if r["family"] == family), ids)
    return {"items": encode(select(bank, ids)), "prompts": encode(subset)}


def verify(dataset, exports):
    require(set(exports) == set(PATHS[dataset]), "Missing export")
    if dataset == "s2d":
        return
    for role, content in exports.items():
        field = role if role != "data" else ("inference" if dataset == "hotpotqa" else "split")
        expected = SPLITS[dataset]["recorded_file_sha256"][field]
        require(sha(content) == expected, f"{dataset} {role} differs from the recorded export")
        ids = [json.loads(line)["id"] for line in content.splitlines() if line.strip()]
        require(ids == roster(dataset), f"Unexpected {dataset} order")


def main(argv=None):
    os.umask(0o077)
    p = argparse.ArgumentParser(description="Build and validate evaluation exports from local sources.")
    p.add_argument("--out", type=Path, required=True, help="New directory for the exports and paths.json")
    for dataset in SPLITS:
        p.add_argument("--" + dataset.replace("_", "-"), type=Path)
    p.add_argument("--wb-prompts", type=Path, help="WorkspaceBench reader prompt manifest")
    args = p.parse_args(argv)
    sources = {d: getattr(args, d) for d in SPLITS if getattr(args, d)}
    if not sources or args.out.exists():
        p.error("Provide at least one dataset and a new output directory")
    if any(d.startswith("wb_") for d in sources) != bool(args.wb_prompts):
        p.error("Supply --wb-prompts together with a WorkspaceBench bank")
    files, mapping = {}, {}
    for name, path in sources.items():
        exports = prepare(name, path, args.wb_prompts)
        verify(name, exports)
        mapping[name] = PATHS[name]
        for role, content in exports.items():
            files[mapping[name][role]] = content
        print(name, SPLITS[name]["count"], "verified")
    args.out.mkdir(parents=True, exist_ok=False)
    for name, content in files.items():
        destination = args.out / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("xb") as handle:
            handle.write(content)
    with (args.out / "paths.json").open("x", encoding="utf-8") as handle:
        json.dump(mapping, handle, indent=2)
        handle.write("\n")
    print(args.out / "paths.json")


if __name__ == "__main__":
    main()
