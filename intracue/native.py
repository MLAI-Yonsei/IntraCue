import argparse
from adapters import medical, workspace, engine
import json
import os
from pathlib import Path
import time
import sys

sys.dont_write_bytecode = True

from intracue.run import emit, environment, save
from intracue.inputs import JOBS, SPLITS
from intracue.memory import digest, load_memory, require, sha

LOCAL = [k for k, v in JOBS.items() if v["runner"] == "local_adapter"]


def adapter(cfg):
    return medical if cfg["dataset"] == "medcalc" else workspace


def verify_files(cfg, paths):
    refs = SPLITS[cfg["dataset"]]["recorded_file_sha256"]
    require(set(paths) == set(refs), "Expected inputs " + ", ".join(refs))
    for k, p in paths.items():
        require(sha(p.read_bytes()) == refs[k], "File differs from frozen input " + k)
    return refs


def check_cases(cfg, cases):
    ids = []
    seen = set()
    fingerprints = []
    for c in cases:
        key = c["id"]
        draw = c["draw"]
        require(isinstance(key, str) and type(draw) is int and draw >= 0, "Invalid case")
        require((key, draw) not in seen, "Duplicate case")
        seen.add((key, draw))
        if key not in ids:
            ids.append(key)
        require(isinstance(c["context"], str) and c["context"].strip(), "Empty context")
        require(c["messages"], "Missing model input")
        if cfg["dataset"] == "medcalc":
            require(len(c["context"].encode()) <= 20000, "Context exceeds the limit")
        fingerprints.append([key, draw, sha(c["context"].encode()), digest(c["messages"])])
    expected = SPLITS[cfg["dataset"]]
    require(len(ids) == cfg["n"] and digest(ids) == expected["ordered_ids_sha256"], "Wrong evaluation order")
    draws = sorted({d for _, d in seen})
    if cfg["dataset"] == "medcalc":
        require(draws == [0], "Expected one draw")
    else:
        require(draws == [0,1,2], "Check the three recorded draws before running")
    require(len(seen) == len(draws) * cfg["n"], "Incomplete draw coverage")
    return dict(unique_ids=len(ids), n_requests=len(cases), draws=draws,
                ids_sha256=digest(ids), inputs_sha256=digest(fingerprints))


def main(argv=None):
    os.umask(0o077)
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=["verify", "prepare", "run"])
    p.add_argument("--job", choices=LOCAL, required=True)
    p.add_argument("--split", type=Path)
    p.add_argument("--items", type=Path)
    p.add_argument("--prompts", type=Path)
    p.add_argument("--model", type=Path)
    p.add_argument("--port", type=int)
    p.add_argument("--out", type=Path)
    a = p.parse_args(argv)
    cfg = JOBS[a.job]
    paths = {k: getattr(a, k) for k in ("split", "items", "prompts") if getattr(a, k)}
    hashes = verify_files(cfg, paths)
    get = load_memory(cfg["context"])
    emit({"job": a.job, "verified_files": hashes, "memory": cfg["context"]})
    if a.command == "verify":
        return
    module = adapter(cfg)
    cases = list(module.prepare(cfg.copy(), paths.copy(), get))
    status = check_cases(cfg, cases)
    if "inputs_sha256" in cfg:
        require(status["inputs_sha256"] == cfg["inputs_sha256"], "Input differs from the recorded run")
    if "precheck" in cfg:
        from intracue.inputs import canonical
        require(canonical([sha(c["context"].encode()) for c in cases]) == cfg["precheck"]["contexts"]
                and canonical([c["id"] for c in cases]) == cfg["precheck"]["ids"], "Frozen roster or memory mismatch")
    selected = [c for c in cases if c["draw"] == cfg.get("draw", 0)]
    status["validated_inputs"] = len(cases)
    status["n_requests"] = len(selected)
    status["draws"] = sorted({x["draw"] for x in selected})
    status["selected_inputs_sha256"] = digest([[x["id"],x["draw"],x["messages"]] for x in selected])
    emit(status)
    if a.command == "prepare":
        return
    require(a.out and a.model and a.model.is_dir(), "Missing --out or --model")
    if a.job != "med_gemma":
        require(a.port and 0 < a.port < 65536, "Missing or invalid port")
    a.out.mkdir(parents=True, exist_ok=False)
    env = environment()
    start = time.time()
    save(a.out / "run.json", dict(profile=cfg, start_unix=start, environment=env, inputs=status,
                                  verified_files=hashes))
    public = [{k: c[k] for k in ("id", "draw", "messages", "context")} for c in cases]
    outputs = list(engine.generate(cfg, public, a.model, a.port, a.out))
    require([(x["id"], x["draw"]) for x in outputs] == [(x["id"], x["draw"]) for x in selected],
            "Returned IDs and draws must match the ordered inputs")
    require(all(isinstance(x["answer"], str) for x in outputs), "Missing outputs")
    save(a.out / "fresh_outputs.json", outputs)
    metrics = module.score(cfg.copy(), paths.copy(), outputs, a.out)
    require(isinstance(metrics, dict) and metrics.get("scoring_status") in ("pending", "scored"),
            "Expected explicit scoring_status")
    metrics.update(job=a.job, elapsed_seconds=round(time.time() - start, 2),
                   answers_sha256=digest([[x["id"], x["draw"], x["answer"]] for x in outputs]),
                   **status)
    save(a.out / "metrics.json", metrics)
    emit(metrics)


if __name__ == "__main__":
    main()
