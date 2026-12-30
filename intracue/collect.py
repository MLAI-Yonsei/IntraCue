import argparse
import json
import os
from pathlib import Path
from intracue.inputs import JOBS
from intracue.memory import CONFIG, ROOT, digest, require, sha
from intracue.s2d import CFG, load_data, score_test
from intracue.run import emit, save

EXTRA = {"s2d_tp2": "s2d_main"}


def read(p):
    return json.loads(p.read_bytes())


def identify(m):
    if "job" in m:
        return m["job"]
    v = m["variant"]
    return "s2d_" + ("main" if v == "intracue" else v)


def check_inputs(job, inputs):
    if JOBS[EXTRA.get(job, job)]["dataset"] == "hotpotqa":
        expected = read(CONFIG / "cpu_checks.json")[job]
        for field in ("ids_sha256", "gold_sha256", "context_sha256", "messages_sha256"):
            require(inputs.get(field) == expected[field], f"HotpotQA input mismatch for {job}: {field}")


def collect(root):
    rows = []
    require(root.is_dir(), "Choose an existing output directory")
    for p in sorted(root.rglob("metrics.json")):
        run = p.with_name("run.json")
        if not run.is_file():
            continue
        m, r = read(p), read(run)
        if p.with_name("judged.json").is_file():
            original = m
            p = p.with_name("judged.json")
            m = read(p)
            require(original.get("scoring_status") == "pending" and m["scoring_status"] == "scored" and
                    all(original[k] == m[k] for k in ("job","answers_sha256","inputs_sha256","draw")),
                    "Wrong judge record")
            ev = m["evidence"]
            require(ev.startswith("judge_") and Path(ev).name == ev, "Unknown evidence")
            results = p.parent / ev / "results.json"
            require(sha(results.read_bytes()) == m["results_sha256"], "Wrong judge result")
            rows_j = read(results)["rows"]
            require(len(rows_j) == m["judged"] == m["n"] and all(type(x["pass"]) is bool for x in rows_j)
                    and sum(x["pass"] for x in rows_j) == m["correct"], "Incomplete score")
        job = identify(m)
        cfg = JOBS[EXTRA.get(job, job)]
        check_inputs(job, r.get("inputs", {}))
        if job in EXTRA:
            require(m.get("engine") == r["profile"].get("engine") == "vllm"
                    and r["profile"].get("tp") == 2 and m.get("comparison_of") == EXTRA[job],
                    "Invalid backend comparison")
        if job == "s2d_main":
            profile = r["profile"]
            require(m.get("engine") == profile.get("engine") == "vllm"
                    and profile.get("tp") == 2 and profile.get("concurrency") == 8
                    and r["inputs"].get("backend") == "vllm", "Expected vLLM TP2/C8 for s2d_main")
        require(r["profile"]["context"] == cfg["context"], "Wrong context for " + job)
        hashes = r["environment"]["sha256"]
        require(hashes["configs/files.json"] == sha((CONFIG / "files.json").read_bytes()), "Unknown memory set")
        native = cfg["runner"] == "local_adapter"
        if native:
            require(m["unique_ids"] == cfg["n"], "Unexpected item count")
            require(m["n_requests"] == cfg["n"], "Wrong draw count")
            outputs = read(p.with_name("fresh_outputs.json"))
            require(len(outputs) == m["n_requests"] and m.get("scoring_status") in {"pending", "scored"},
                    "Missing outputs or scoring status")
            require(len({(x["id"], x["draw"]) for x in outputs}) == len(outputs), "Repeated draw")
            require(all(x["draw"] == cfg.get("draw",0) for x in outputs), "Unexpected draw")
            require(digest([[x["id"], x["draw"], x["answer"]] for x in outputs]) == m["answers_sha256"],
                    "Native output digest mismatch")
        else:
            generated = m.get("n_generated", m["n"]) if cfg["dataset"] == "s2d" else m["n"]
            require(generated == cfg["n"], "Unexpected item count")
            pred = [read(f) for f in sorted(p.with_name("predictions").glob("*.json"))]
            require(len(pred) == len({x["id"] for x in pred}) == generated, "Missing or repeated IDs")
            require(digest([[r["id"],r["prediction"]] for r in pred]) == m["prediction_digest"],
                    "Prediction digest differs from supplied metrics")
            if cfg["dataset"] == "s2d":
                _, labels, _ = load_data(ROOT/"data/s2d/test.jsonl")
                checked = score_test(labels, pred)
                if "n_generated" in m:
                    require(all(m.get(k) == v for k,v in checked.items()), "S2D cohort or score mismatch")
                else:
                    require(all(m.get(k) == v for k,v in checked["full"].items()),
                            "Archived S2D full-set score mismatch")
                    m = dict(m, **checked, rescored_from_full=True)
        rows.append(dict(job=job, metrics=m, inputs=r["inputs"], code=hashes,
                         python=r["environment"]["python"], packages=r["environment"]["packages"],
                         metrics_sha256=sha(p.read_bytes())))
    return rows


def summarize(rows):
    keys = [r["job"] for r in rows]
    require(set(keys) <= set(JOBS) | set(EXTRA), "Unknown job")
    for r in rows:
        m, job = r["metrics"], r["job"]
        require(identify(m) == job, "Record name mismatch")
        check_inputs(job, r.get("inputs", {}))
        if JOBS[EXTRA.get(job, job)]["dataset"] == "s2d":
            spec = CFG["primary"]
            require(m.get("n") == spec["n"] and m.get("n_generated") == CFG["n"]
                    and m.get("excluded_id") == spec["excluded_id"]
                    and m.get("scored_ids_sha256") == spec["ordered_ids_sha256"],
                    "Recollect S2D predictions for the current reporting cohort before merging")
        if job in EXTRA:
            require(m.get("comparison_of") == EXTRA[job] and m.get("engine") == "vllm", "Bad comparison")
        if job == "s2d_main":
            require(m.get("engine") == "vllm", "Wrong engine for s2d_main")
    pending = {r["job"] for r in rows if r["metrics"].get("scoring_status") == "pending"}
    repeated = {k for k in keys if keys.count(k) > 1}
    received = set(keys) & set(JOBS)
    return dict(received=sorted(received), comparisons=sorted(set(keys) & set(EXTRA)),
                repeated=sorted(repeated), scoring_pending=sorted(pending),
                scored_unique=sorted(received - repeated - pending), no_result=sorted(set(JOBS) - received))


def main(argv=None):
    os.umask(0o077)
    p = argparse.ArgumentParser()
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--root", action="append", type=Path)
    group.add_argument("--merge", type=Path, nargs="+")
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args(argv)
    rows = [r for root in a.root for r in collect(root)] if a.root else [
        r for path in a.merge for r in read(path)["records"]]
    summary = summarize(rows)
    save(a.out, dict(summary=summary, records=rows))
    emit(summary)


if __name__ == "__main__":
    main()
