import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import sys
import time

sys.dont_write_bytecode = True

from intracue.run import emit, environment, save
from intracue.inputs import CHECKS, JOBS, MU, aggregate, canonical, grade, parse, payload, prepare
from intracue.memory import available, digest, require, sha


ACTIVE = [k for k, v in JOBS.items() if v["runner"] == "parallel.py"]


def check(job, data, gold=None):
    items, labels, status = prepare(job, data, gold)
    if "precheck" in JOBS[job]:
        target = JOBS[job]["precheck"]
        require(canonical([i["id"] for i in items]) == target["ids"], "Roster mismatch")
        require(canonical([i["context_hash"] for i in items]) == target["contexts"], "Context mismatch")
        require(canonical([payload(job,i) for i in items]) == target["requests"], "Service payload mismatch")
    for k, v in CHECKS.get(job, {}).items():
        require(status[k] == v, "CPU reference mismatch in " + k)
    return items, labels, status


def parse_support(text):
    lines = [s.strip() for s in text.splitlines() if s.strip()]
    predicted = []
    if len(lines) >= 2 and lines[-2].startswith("Supporting Passages:"):
        try:
            values = json.loads(lines[-2].removeprefix("Supporting Passages:"))
            if isinstance(values, list) and all(type(i) is int for i in values):
                predicted = values
        except json.JSONDecodeError:
            pass
    return predicted


def support(predicted, gold):
    a, b = set(predicted), set(map(int,gold))
    return 2 * len(a & b) / (len(a) + len(b)) if a or b else 1.0


def unpack(job, item, body, result):
    require(result["model"] == body["model"], "Response model mismatch")
    choice, = result["choices"]
    msg = choice["message"]
    text = msg.get("content") or ""
    thinking = msg.get("reasoning") or msg.get("reasoning_content") or ""
    reason = choice["finish_reason"]
    require(reason in ("stop", "length"), "Invalid stop reason")
    require("<think>" not in text and "</think>" not in text, "Server reasoning parser mismatch")
    require(text.strip() or reason == "length", "Empty answer")
    row = dict(id=item["id"], prediction=parse(job, text), context_hash=item["context_hash"],
               answer_sha256=sha(text.encode()), reasoning_sha256=sha(thinking.encode()),
               thinking_seen=bool(thinking), finish_reason=reason, request_sha256=canonical(body))
    if job == "mu":
        row["predicted_support_idxs"] = parse_support(text)
    if body.get("return_token_ids"):
        ids, generated = result.get("prompt_token_ids"), choice.get("token_ids")
        require(isinstance(ids, list) and ids and isinstance(generated, list) and generated,
                "Missing token IDs in vLLM response")
        row.update(input_ids_sha256=digest(ids), generation_ids_sha256=digest(generated))
    return row


def generate(job, items, port, out):
    import httpx
    require(1 <= port <= 65535, "Invalid port")
    cfg = JOBS[job]
    start = time.monotonic()
    with httpx.Client(base_url=f"http://127.0.0.1:{port}/v1/", trust_env=False,
                      timeout=1800, follow_redirects=False) as client:
        listing = client.get("models").raise_for_status().json()["data"]
        require(cfg["model"] in {m["id"] for m in listing}, "Unexpected model name")

        def one(pair):
            pos, item = pair
            body = payload(job, item)
            result = client.post("chat/completions", json=body).raise_for_status().json()
            row = unpack(job, item, body, result)
            save(out / "predictions" / f"{pos:05d}.json", row)
            return row

        pool = ThreadPoolExecutor(max_workers=cfg["concurrency"])
        rows = []
        try:
            for row in pool.map(one, enumerate(items)):
                rows.append(row)
                if len(rows) % 25 == 0 or len(rows) == len(items):
                    t = time.monotonic() - start
                    emit(dict(job=job, done=len(rows), n=len(items), seconds=round(t),
                              remaining_estimate_seconds=round(t * (len(items) / len(rows) - 1))))
        finally:
            pool.shutdown(wait=True, cancel_futures=True)
    return rows


def finish(job, labels, rows):
    metrics = grade(job, labels, rows)
    metrics.update(job=job, length_stops=sum(r["finish_reason"] == "length" for r in rows),
                   thinking_seen=sum(r["thinking_seen"] for r in rows))
    for field in ("prediction", "answer_sha256", "input_ids_sha256", "generation_ids_sha256"):
        if field in rows[0]:
            metrics[field + "_digest"] = digest([[r["id"], r[field]] for r in rows])
    if job == "mu":
        metrics["support_f1_pct"] = 100 * sum(row["support_f1"] for row in rows) / len(rows)
        metrics["r3_input_ids_match"] = aggregate(r["input_ids_sha256"] for r in rows) == MU["R3_token_ids_sha"]
    return metrics


def main(argv=None):
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    cmds = parser.add_subparsers(dest="command", required=True)
    cmds.add_parser("catalog")
    for op in ("prepare", "run"):
        p = cmds.add_parser(op)
        p.add_argument("--job", choices=ACTIVE, required=True)
        p.add_argument("--data", type=Path, required=True)
        p.add_argument("--gold", type=Path)
        if op == "run":
            p.add_argument("--out", type=Path, required=True)
            p.add_argument("--port", type=int, required=True)
    a = parser.parse_args(argv)
    if a.command == "catalog":
        require(len(JOBS) == 16 and sorted(x["context"] for x in JOBS.values()) == available(), "Invalid job catalog")
        for job, spec in JOBS.items():
            print(job, spec["runner"], spec["n"], spec["context"])
        return
    items, labels, status = check(a.job, a.data, a.gold)
    emit(status)
    if a.command == "prepare":
        return
    a.out.mkdir(parents=True, exist_ok=False)
    (a.out / "predictions").mkdir()
    env = environment()
    start = time.time()
    save(a.out / "run.json", dict(profile=JOBS[a.job], start_unix=start, environment=env, inputs=status))
    rows = generate(a.job, items, a.port, a.out)
    if a.job == "mu":
        from intracue.inputs import records
        for row, gold in zip(rows, records(a.data,"musique","split"), strict=True):
            require(row["id"] == gold["id"], "Support order mismatch")
            row["support_f1"] = support(row["predicted_support_idxs"],gold["support_idxs"])
    result = finish(a.job, labels, rows)
    result["elapsed_seconds"] = round(time.time() - start, 2)
    save(a.out / "metrics.json", result)
    emit(result)


if __name__ == "__main__":
    main()
