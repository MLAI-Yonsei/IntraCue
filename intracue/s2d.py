import json
import re
from collections import Counter
from statistics import mean

from .memory import CONFIG, digest, limit_context, load_memory, require, sha, verified

CFG = json.loads((CONFIG / "s2d.json").read_bytes())
VARIANTS = CFG["variants"]


def load_data(path):
    raw = path.read_bytes()
    records = [json.loads(line) for line in raw.decode("utf-8-sig").splitlines() if line.strip()]
    require(len(records) == CFG["n"], "Expected 212 evaluation rows")
    questions, labels = {}, {}
    for index, row in enumerate(records):
        key = CFG["id_pattern"].format(index=index)
        require(row.get("id", key) == key, f"Unexpected ID at row {index}")
        field = next((f for f in ("question", "symptoms", "input") if f in row), None)
        require(field is not None and "answer" in row, "Expected question and answer fields")
        questions[key], labels[key] = row[field], row["answer"]
    require(digest(list(questions)) == CFG["ids_sha256"], "Unexpected evaluation ID order")
    require(digest([[k, q, labels[k]] for k, q in questions.items()]) == CFG["rows_sha256"],
            "Evaluation text, labels or row order differ from the frozen split")
    return questions, labels, sha(raw)


def bound_context(text):
    return limit_context(text, CFG["context_bytes"], CFG["context_policy"])


def prepare(variant, questions):
    spec = VARIANTS[variant]
    get = load_memory(spec["context"])
    template = verified("configs/s2d_prompt.txt").decode()
    items = []
    for key, question in questions.items():
        raw = get(question)
        value = bound_context(raw)
        content = template.format(question=question, context=value)
        items.append({"id": key, "messages": [{"role": "user", "content": content}],
                      "context_hash": sha(value.encode()), "before": len(raw.encode()),
                      "after": len(value.encode()), "bounded": raw != value})
    status = {"variant": variant, "backend": spec["engine"], "n": len(items),
              "bounded": sum(x["bounded"] for x in items),
              "max_before": max(x["before"] for x in items),
              "max_after": max(x["after"] for x in items),
              "context_sha256": digest([[x["id"], x["context_hash"]] for x in items]),
              "messages_sha256": digest([[x["id"], x["messages"]] for x in items])}
    return items, status


def parse(text):
    match = re.search(r"\[DIAGNOSIS\](.*?)\[/DIAGNOSIS\]", text, re.I | re.S)
    if not match:
        match = re.search(r"(?:diagnosis|final diagnosis|conclusion)[:：]\s*([^\n]+)", text, re.I)
    answer = match.group(1).strip() if match else text.strip().split("\n")[-1].strip()
    return re.sub(r"[.!?]+$", "", answer).strip()


def normalize(text):
    return re.sub(r"[.!?]+$", "", re.sub(r"\s+", " ", text.lower().strip()))


def score(labels, outputs):
    require(len(outputs) == len(labels) and {x["id"] for x in outputs} == set(labels),
            "Missing, extra or repeated prediction IDs")
    gold = Counter(normalize(v) for v in labels.values())
    require(len(gold) == CFG["classes"], "Unexpected number of disease classes")
    pred, hit = Counter(), Counter()
    for row in outputs:
        value = normalize(row["prediction"])
        pred[value] += 1
        if value == normalize(labels[row["id"]]):
            hit[value] += 1
    total = sum(hit.values())
    macro = mean(2 * hit[c] / (gold[c] + pred[c]) for c in gold)
    return {"n": len(outputs), "correct": total, "accuracy_pct": 100 * total / len(outputs),
            "macro_f1_pct": 100 * macro, "classes": len(gold)}


def score_test(labels, outputs):
    primary = CFG["primary"]
    ids = list(labels)
    require(digest(ids) == CFG["ids_sha256"] and [r["id"] for r in outputs] == ids,
            "Expected every S2D test prediction in the original order")
    excluded = primary["excluded_id"]
    kept = {k: v for k, v in labels.items() if k != excluded}
    require(excluded in labels and len(kept) == primary["n"]
            and digest(list(kept)) == primary["ordered_ids_sha256"], "Unexpected S2D reporting cohort")
    filtered = score(kept, [r for r in outputs if r["id"] != excluded])
    return dict(**filtered, n_generated=len(outputs), excluded_id=excluded,
                scored_ids_sha256=primary["ordered_ids_sha256"], full=score(labels, outputs))
