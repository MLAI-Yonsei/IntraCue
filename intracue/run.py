import argparse
from concurrent.futures import ThreadPoolExecutor
from importlib.metadata import PackageNotFoundError, version
import json
import os
from pathlib import Path
import platform
import sys
import time

sys.dont_write_bytecode = True

from intracue.generation import run_vllm, serve
from intracue.inputs import CHECKS
from intracue.memory import CONFIG, FILES, ROOT, available, digest, load_memory, require, sha
from intracue.s2d import CFG, VARIANTS, load_data, prepare, score_test


def environment():
    versions = {}
    for name in ("torch", "transformers", "peft", "accelerate", "tokenizers", "httpx", "vllm"):
        try:
            versions[name] = version(name)
        except PackageNotFoundError:
            pass
    sources = [*sorted(ROOT.glob("*.py")), *sorted((ROOT / "intracue").glob("*.py")), *sorted(CONFIG.glob("*"))]
    sources.extend(sorted((ROOT / "adapters").rglob("*.py")))
    sources.extend(sorted((ROOT / "vendor").rglob("*.py")))
    return {"python": platform.python_version(), "packages": versions,
            "sha256": {p.relative_to(ROOT).as_posix(): sha(p.read_bytes()) for p in sources if p.is_file()}}


def emit(data):
    print(json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False), flush=True)


def save(path, obj):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(obj, stream, ensure_ascii=False, allow_nan=False, indent=2)


def check():
    names = available()
    count = sum(p.endswith(".md") for p in FILES)
    require(len(names) == 16 and count == 77, "Incomplete context collection")
    for name in names:
        fn = load_memory(name)
        value = fn("Which response follows from the provided information?")
        require(isinstance(value, str) and value.strip() and value == fn("Which response follows from the provided information?"),
                f"Unexpected retrieval result: {name}")
    emit({"retrieval_functions": len(names), "markdown": count, "status": "OK",
          "evaluation_profiles": list(VARIANTS)})


def get_inputs(data, variant):
    questions, labels, raw_hash = load_data(data)
    items, status = prepare(variant, questions)
    job = "s2d_main" if variant == "intracue" else "s2d_" + variant
    for key, expected in CHECKS[job].items():
        require(status[key] == expected, f"Input digest mismatch for {job}: {key}")
    status["exact_source_bytes"] = raw_hash == CFG["file_sha256"]
    status["data_sha256"] = raw_hash
    return items, labels, status


def finish(out, variant, items, labels):
    folder = out / "predictions"
    ids = [x["id"] for x in items]
    require(set(p.name for p in folder.iterdir()) == {k + ".json" for k in ids}, "Incomplete output")
    records = []
    for item in items:
        r = json.loads((folder / (item["id"] + ".json")).read_bytes())
        require(r["id"] == item["id"] and r["context_hash"] == item["context_hash"], "Output mismatch")
        records.append(r)
    result = score_test(labels, records)
    result.update(variant=variant, engine="vllm")
    result["length_stops"] = sum(r["finish_reason"] == "length" for r in records)
    result["prediction_digest"] = digest([[r["id"], r["prediction"]] for r in records])
    save(out / "metrics.json", result)
    emit(result)


def run(args):
    spec = VARIANTS[args.variant]
    ports = getattr(args, "replica_ports", None) or [args.port]
    require(spec["engine"] == "vllm" and all(p and 1 <= p <= 65535 for p in ports),
            "Use local vLLM service ports")
    items, labels, status = get_inputs(args.data, args.variant)
    sizes = CFG["main_replica_sizes"] if len(ports) > 1 else [len(items)]
    require(len(sizes) == len(set(ports)) == len(ports) and sum(sizes) == len(items)
            and (len(ports) == 1 or args.variant == "intracue"), "Invalid replica plan")
    emit(status)
    out = args.out
    out.mkdir(parents=True, exist_ok=False)
    (out / "predictions").mkdir()
    save(out / "run.json", {"start_unix": time.time(), "inputs": status, "profile": spec,
                            "environment": environment(), "config": CFG, "replica_sizes": sizes})
    if len(ports) == 1:
        run_vllm(items, out, args.variant, ports[0], concurrency=spec["concurrency"])
    else:
        with ThreadPoolExecutor(max_workers=len(ports)) as pool:
            start, tasks = 0, []
            for port, size in zip(ports, sizes):
                tasks.append(pool.submit(run_vllm, items[start:start+size], out, args.variant,
                                         port, concurrency=spec["concurrency"]))
                start += size
            for task in tasks:
                task.result()
    finish(out, args.variant, items, labels)


def main(argv=None):
    os.umask(0o077)
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
                      TOKENIZERS_PARALLELISM="false", OMP_NUM_THREADS="1")
    parser = argparse.ArgumentParser(description="IntraCue S2D evaluation")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="Validate the 16 bundled memories")
    prep = commands.add_parser("prepare", help="Validate all S2D inputs on CPU")
    prep.add_argument("--data", type=Path, required=True)
    prep.add_argument("--variant", choices=["all", *VARIANTS], default="all")
    server = commands.add_parser("serve", help="Start a loopback vLLM server on two assigned devices")
    server.add_argument("--model", type=Path, required=True)
    server.add_argument("--port", type=int, required=True)
    test = commands.add_parser("run", help="Generate and score one S2D variant")
    test.add_argument("--variant", choices=VARIANTS, required=True)
    test.add_argument("--data", type=Path, required=True)
    test.add_argument("--out", type=Path, required=True)
    test.add_argument("--port", type=int, required=True)
    args = parser.parse_args(argv)
    if args.command == "check":
        check()
    elif args.command == "prepare":
        for v in VARIANTS if args.variant == "all" else [args.variant]:
            emit(get_inputs(args.data, v)[2])
    elif args.command == "serve":
        serve(args.model, args.port)
    else:
        run(args)


if __name__ == "__main__":
    main()
