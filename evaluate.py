import argparse
import os
from pathlib import Path
import sys

sys.dont_write_bytecode = True

from intracue import collect, native, parallel, run
from intracue.inputs import JOBS, SPLITS
from intracue.memory import ROOT, available, require, sha


def verify_release():
    manifest = ROOT / "CHECKSUMS.sha256"
    if not manifest.is_file():
        raise ValueError("Missing package manifest")
    files = set()
    for line in manifest.read_text(encoding="utf-8").splitlines():
        expected, name = line.split("  ", 1)
        path = ROOT / name
        require(path.resolve().is_relative_to(ROOT) and path.is_file() and not path.is_symlink()
                and name not in files and sha(path.read_bytes()) == expected, "Changed package file: " + name)
        files.add(name)
    require({"configs/jobs.json", "configs/files.json", "evaluate.py"} <= files, "Incomplete manifest")
    print(f"Verified {len(files)} release files")


def status(job):
    spec = JOBS[job]
    if spec["runner"] != "local_adapter":
        return "runner included"
    module = native.adapter(spec)
    require(callable(module.prepare) and callable(module.score), "Incomplete adapter")
    return "runner included"

def catalog():
    require(len(JOBS) == 16 and sorted(s["context"] for s in JOBS.values()) == available(), "Context catalog mismatch")
    for job, cfg in JOBS.items():
        require(cfg["n"] == SPLITS[cfg["dataset"]]["count"], "Wrong count for " + job)
        if cfg["runner"] == "run.py":
            require(run.VARIANTS[cfg["variant"]]["context"] == cfg["context"], "Wrong S2D memory")
        print(f'{job:15} {cfg["n"]:4}  {status(job):20} {cfg["context"]}')


def route(op, args, parser):
    job = args.job
    cfg = JOBS[job]
    flags = {key for key in ("data", "gold", "items", "prompts", "out", "model", "port")
             if getattr(args, key) is not None}
    replicas = getattr(args, "replica_ports", None)
    if replicas:
        if job != "s2d_main" or args.port is not None:
            parser.error("--replica-ports is exclusive to s2d_main and replaces --port")
        if len(set(replicas)) != 4 or not all(1 <= p <= 65535 for p in replicas):
            parser.error("Choose four distinct local ports")
        flags.add("replica_ports")
    required = {"data"}
    if cfg["dataset"] == "hotpotqa":
        required.add("gold")
    if cfg["dataset"].startswith("wb_"):
        required = {"items", "prompts"}
    if op == "run":
        required.add("out")
        if cfg["runner"] == "local_adapter":
            required.add("model")
            if job != "med_gemma":
                required.add("port")
        else:
            required.add("replica_ports" if replicas else "port")
    if flags != required:
        parser.error(f"{op} {job} requires exactly " + " ".join("--" + k for k in sorted(required)))
    if args.port is not None and not 1 <= args.port <= 65535:
        parser.error("Invalid port")
    if args.out is not None and args.out.exists():
        parser.error("Choose a fresh output directory")
    if cfg["runner"] == "run.py":
        args.variant = cfg["variant"]
        if op == "run":
            return run.run(args)
        report = run.get_inputs(args.data, args.variant)[2]
        return run.emit(report)
    cmd = [op, "--job", job]
    for k in sorted(required):
        flag = "split" if cfg["dataset"] == "medcalc" and k == "data" else k
        cmd += ["--" + flag, str(getattr(args, k))]
    if cfg["runner"] == "parallel.py":
        return parallel.main(cmd)
    return native.main(cmd)


def main(argv=None):
    os.umask(0o077)
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
                      TOKENIZERS_PARALLELISM="false", OMP_NUM_THREADS="1")
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "audit":
        from intracue.audit import main as audit
        return audit(argv[1:])
    if argv and argv[0] == "judge":
        from adapters.judge import main as judge
        return judge(argv[1:])
    if argv and argv[0] == "collect":
        return collect.main(argv[1:])
    if argv and argv[0] == "serve":
        from intracue.service import main as serve
        return serve(argv[1:])
    parser = argparse.ArgumentParser(description="IntraCue frozen-context evaluation")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("check", "catalog", "collect", "serve", "judge", "audit"):
        commands.add_parser(name)
    for cmd in ("prepare", "run"):
        p = commands.add_parser(cmd)
        p.add_argument("--job", choices=sorted(JOBS), required=True)
        for name in ("data", "gold", "items", "prompts", "out", "model"):
            p.add_argument("--" + name, type=Path)
        p.add_argument("--port", type=int)
        if cmd == "run":
            p.add_argument("--replica-ports", type=int, nargs=4,
                           help="Four local TP2 services in S2D Main shard order")
    a = parser.parse_args(argv)
    if a.command == "check":
        from tools.setup_data import verify
        verify_release()
        verify()
        run.check()
        return catalog()
    if a.command == "catalog":
        return catalog()
    return route(a.command, a, parser)


if __name__ == "__main__":
    main()
