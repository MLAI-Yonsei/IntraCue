from collections import Counter
import json
import re
import string

from . import hotpotqa, s2d
from .generation import request_body
from .memory import CONFIG, digest, limit_context, load_memory, require, sha, verified


def read(name):
    return json.loads((CONFIG / name).read_bytes())


JOBS = read("jobs.json")
CHECKS = read("cpu_checks.json")
SPLITS = read("splits.json")
MU = read("musique.json")


def canonical(obj):
    return sha(json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode())


def aggregate(values):
    return sha("".join(values).encode())


def records(path, dataset, role):
    require(path is not None, "Missing " + role + " file")
    raw = path.read_bytes()
    ref = SPLITS[dataset]
    require(sha(raw) == ref["recorded_file_sha256"][role], "Wrong split or bytes for " + role)
    rows = [json.loads(line) for line in raw.decode("utf-8-sig").splitlines() if line.strip()]
    ids = [r["id"] for r in rows]
    require(len(ids) == len(set(ids)) == ref["count"], "Duplicate or missing IDs")
    require(digest(ids) == ref["ordered_ids_sha256"], "ID order mismatch")
    return rows


def gemma_bound(raw):
    prefix = raw.encode()[:20000].decode(errors="ignore")
    if raw != prefix:
        part, sep, _ = prefix.rpartition("\n\n")
        if sep and len(part.encode()) >= 16000:
            return part
    return prefix


def make_input(job, get, row):
    key = row["id"]
    if job.startswith("hp_"):
        query = hotpotqa.render_prompt(row)
        raw = context = get(query)
        text = hotpotqa.render_prompt(row, context)
    elif job == "mu":
        question, sep, passages = row["input"].partition("\n\nPassages\n")
        require(sep and passages.startswith("["), "Invalid MuSiQue question")
        query = question.removeprefix("Question\n").strip()
        raw = context = get(query)
        text = "\n\n".join(filter(None, (row["input"], context, MU["instruction"])))
    else:
        require(job in ("s2d_9b", "s2d_gemma"), "Missing input adapter")
        query = row["question"]
        raw = get(query)
        context = gemma_bound(raw) if job == "s2d_gemma" else raw
        text = verified("configs/s2d_prompt.txt").decode().format(question=query, context=context)
    limit_context(context, 20000, "reject")
    return {"id": key, "messages": [{"role": "user", "content": text}],
            "context_hash": sha(context.encode()), "query_hash": sha(query.encode()),
            "retrieved_bytes": len(raw.encode()), "context_bytes": len(context.encode()),
            "truncated": job == "s2d_gemma" and raw != context}


def payload(job, item):
    cfg = JOBS[job]
    body = request_body(item["messages"])
    body.update(model=cfg["model"], max_tokens=cfg["max_tokens"])
    if cfg["return_token_ids"]:
        body["return_token_ids"] = True
    if job == "s2d_gemma":
        body["top_k"] = 0
    return body


def prepare(job, data, gold=None):
    cfg = JOBS[job]
    require(cfg["runner"] == "parallel.py", "Use " + cfg["runner"])
    dataset = cfg["dataset"]
    get = load_memory(cfg["context"])
    if dataset == "s2d":
        questions, labels, _ = s2d.load_data(data)
        rows = [{"id": k, "question": v} for k, v in questions.items()]
    elif dataset == "hotpotqa":
        rows = records(data, dataset, "inference")
        labels = {r["id"]: [r["answer"]] for r in records(gold, dataset, "gold")}
    else:
        source = records(data, dataset, "split")
        labels = {r["id"]: [r["answer"], *r["aliases"]] for r in source}
        rows = [{"id": r["id"], "input": r["input"]} for r in source]
    items = [make_input(job, get, r) for r in rows]
    require([x["id"] for x in items] == list(labels) and len(items) == cfg["n"], "Split mismatch")
    if job == "mu":
        evidence = {"raw_sha": aggregate(sha(r["input"].encode()) for r in rows),
                    "arg_R3_R1": aggregate(x["query_hash"] for x in items),
                    "R3_request_sha": aggregate(canonical(payload(job, x)) for x in items),
                    "R3_message_sha": aggregate(canonical(x["messages"]) for x in items),
                    "R3_memory_sha": aggregate(x["context_hash"] for x in items)}
        for field, actual in evidence.items():
            require(actual == MU[field], "Frozen R3 data mismatch in " + field)
    status = {"job": job, "n": len(items), "data_sha256": sha(data.read_bytes()),
              "ids_sha256": digest(list(labels)), "max_bytes": max(i["context_bytes"] for i in items),
              "truncated": sum(i["truncated"] for i in items),
              "context_sha256": digest([[x["id"], x["context_hash"]] for x in items]),
              "messages_sha256": digest([[x["id"], x["messages"]] for x in items]),
              "requests_sha256": aggregate(canonical(payload(job, x)) for x in items)}
    if dataset == "hotpotqa":
        status["gold_sha256"] = sha(gold.read_bytes())
    return items, labels, status


def parse(job, answer):
    if job.startswith("s2d_"):
        return s2d.parse(answer)
    if job == "mu":
        lines = [line.strip() for line in answer.splitlines() if line.strip()]
        return lines[-1][7:].strip() if lines and lines[-1].startswith("Answer:") else ""
    return hotpotqa.parse_output(answer)[0]


def normalized(s):
    letters = s.lower().translate(str.maketrans("", "", string.punctuation))
    return " ".join(re.sub(r"\b(a|an|the)\b", " ", letters).split())


def answer_scores(pred, label, musique=False):
    a, b = map(normalized, (pred, label))
    em = int(a == b)
    if not musique and not em and {a, b}.intersection({"yes", "no", "noanswer"}):
        return em, 0.0
    x, y = a.split(), b.split()
    if not x or not y:
        return em, float(musique and em)
    hits = sum((Counter(x) & Counter(y)).values())
    return em, 2 * hits / (len(x) + len(y))


def grade(job, labels, outputs):
    require([x["id"] for x in outputs] == list(labels) and labels, "Prediction order or IDs differ")
    if job.startswith("s2d_"):
        return s2d.score_test(labels, outputs)
    em = f1 = 0
    for row in outputs:
        pairs = [answer_scores(row["prediction"], gold, job == "mu") for gold in labels[row["id"]]]
        em += max(x for x, y in pairs)
        f1 += max(y for x, y in pairs)
    return {"n": len(outputs), "correct": em, "em_pct": 100 * em / len(outputs),
            "answer_f1_pct": 100 * f1 / len(outputs)}
