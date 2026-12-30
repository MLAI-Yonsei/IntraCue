import argparse
import json
import os
from pathlib import Path

from evaluate import verify_release
from intracue.inputs import JOBS
from intracue.memory import require
from optimization.data import CONFIG, ROSTERS, check, training_data, evaluation_data, prepare, synthetic
from optimization.editors import Editor, DemoEditor
from optimization.engine import Engine, DemoEngine
from optimization.loop import train, evaluate, selected
from optimization.state import save, sandbox, empty


def common(p):
    p.add_argument("--model", type=Path, required=True)
    p.add_argument("--port", type=int)
    p.add_argument("--device", choices=("auto", "single"),
                   help="GPU placement. Defaults to single for --luna and auto otherwise.")
    p.add_argument("--online-judge", action="store_true")
    p.add_argument("--out", type=Path, required=True)


def arguments(argv):
    parser = argparse.ArgumentParser(description="Context optimization and evaluation of selected checkpoints")
    sub = parser.add_subparsers(dest="action", required=True)
    p = sub.add_parser("check")
    p.add_argument("--python-retrieval", action="store_true")
    p = sub.add_parser("prepare")
    p.add_argument("--dataset", choices=ROSTERS, required=True)
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--validation", type=Path)
    p.add_argument("--prompts", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p = sub.add_parser("demo")
    p.add_argument("--job", choices=sorted(JOBS)+["all"], default="all")
    p.add_argument("--out", type=Path, required=True)
    p = sub.add_parser("evaluate")
    p.add_argument("--run", type=Path, required=True)
    p.add_argument("--paths", type=Path, required=True)
    common(p)
    for name in ("run", "smoke", "audit"):
        p = sub.add_parser(name)
        p.add_argument("--job", choices=JOBS, required=True)
        if name == "smoke":
            group = p.add_mutually_exclusive_group(required=True)
            group.add_argument("--paths", type=Path)
            group.add_argument("--synthetic", action="store_true")
        else:
            p.add_argument("--paths", type=Path, required=True)
        if name == "audit":
            continue
        common(p)
        p.add_argument("--adapter", type=Path)
        p.add_argument("--retrieval", choices=("python","rules"), default="python")
        p.add_argument("--luna", action="store_true")
        p.add_argument("--allow-paid-editor", action="store_true")
        p.add_argument("--luna-requests", type=int)
        p.add_argument("--luna-attempts", type=int)
        p.add_argument("--luna-catalog", type=Path)
        p.add_argument("--codex-bin", type=Path)
        p.add_argument("--editor-port", type=int)
        p.add_argument("--editor-model")
        p.add_argument("--editor-command", type=Path)
    args = parser.parse_args(argv)
    if hasattr(args, "device") and args.device is None:
        args.device = "single" if getattr(args, "luna", False) else "auto"
    if args.action in ("smoke","run"):
        if args.luna:
            if args.job!="s2d_main" or args.retrieval!="python":
                parser.error("The archived editor requires s2d_main with Python retrieval")
            if args.port is not None or any(v is not None for v in (args.editor_port,args.editor_model,args.editor_command)):
                parser.error("Use local Transformers and the archived editor without other endpoints")
            if not args.allow_paid_editor or not args.luna_catalog or not args.adapter:
                parser.error("Supply --allow-paid-editor, --luna-catalog and --adapter explicitly")
            limit = 120 if args.action=="smoke" else 1500
            if args.luna_requests is None or not 1<=args.luna_requests<=limit:
                parser.error(f"Choose --luna-requests from 1 to {limit}")
            if args.luna_attempts is not None and not 1<=args.luna_attempts<=3:
                parser.error("Choose one to three attempts per role")
        elif args.allow_paid_editor or any(x is not None for x in (args.codex_bin,args.luna_catalog,
                                                           args.luna_requests,args.luna_attempts)):
            parser.error("Luna options require --luna")
    return args


def demo(out, requested):
    out.mkdir(parents=True, exist_ok=False)
    report = {}
    for job in (sorted(JOBS) if requested == "all" else [requested]):
        dataset, engine = JOBS[job]["dataset"], DemoEngine(job)
        home = out / job
        train(job, synthetic(dataset, "train", 4), synthetic(dataset, "validation", 2),
              engine, DemoEditor(), home, "demo", epochs=2, batch_size=2, kind="demo")
        result = evaluate(home, synthetic(dataset, "test", 2), engine, home / "evaluation", "demo")
        require(result["selected"] == "iter1_sub1" and result["metrics"]["correct"] == 2,
                "Fixture did not exercise the expected selection")
        require(len(list(home.glob("training/*/meta/reply.json"))) == 2 and
                len(list(home.glob("training/*/sub*/base/reply.json"))) == 4, "Incomplete updates")
        report[job] = dict(selected=result["selected"], meta=2, base=4, status="PASS")
    summary = dict(mode="synthetic", jobs=report, passed=len(report))
    save(out / "demo_summary.json", summary)
    return summary


def execute(args):
    os.umask(0o077)
    if args.action == "check":
        verify_release()
        if args.python_retrieval:
            require(sandbox(empty("python"), "check") == "", "Isolated retrieval failed")
        return dict(profiles=len(JOBS), datasets=check())
    if args.action == "prepare":
        return prepare(args.dataset, args.source, args.validation, args.prompts, args.out)
    if args.action == "demo":
        return demo(args.out, args.job)
    if args.action == "audit":
        rows, val = training_data(JOBS[args.job]["dataset"], args.paths)
        return dict(job=args.job, train=len(rows), validation=len(val), status="verified")
    require(not args.out.exists(), "Choose a new output directory")
    verify_release()
    job = selected(args.run)[0] if args.action == "evaluate" else args.job
    dataset = JOBS[job]["dataset"]
    require(job.startswith("wb_") == args.online_judge,
            "Only WorkspaceBench needs explicit --online-judge for live scoring")
    mode = "online" if args.online_judge else "offline"
    if args.action == "evaluate":
        test = evaluation_data(dataset, args.paths)
        engine = Engine(job, args.model, port=args.port, train=False, device=args.device)
        return evaluate(args.run, test, engine, args.out, mode)
    synthetic_smoke = args.action == "smoke" and args.synthetic
    if synthetic_smoke:
        require(job == "s2d_main", "The synthetic GPU smoke uses s2d_main")
        rows, val = synthetic(dataset, "train", 2), synthetic(dataset, "validation", 2)
    else:
        rows, val = training_data(dataset, args.paths)
    if args.retrieval == "python":
        require(sandbox(empty("python"), "check") == "", "Isolated retrieval failed")
    if args.luna:
        from optimization.luna.transport import CodexRunner
        from optimization.luna.workspace import WorkspaceEditor
        from optimization.luna.preflight import isolation_check
        from optimization.luna.devices import workspace_engine
        runner = CodexRunner(args.luna_catalog, args.luna_requests, args.codex_bin)
        isolation_check(runner.binary, runner.catalog)
        editor = WorkspaceEditor(args.out,runner,args.luna_attempts or 1)
        engine = workspace_engine(args.model, args.adapter, args.device)
    else:
        editor = Editor(args.editor_port, args.editor_model, args.editor_command)
        engine = Engine(job, args.model, args.adapter, args.port, device=args.device)
    if synthetic_smoke:
        train(job, rows, val, engine, editor, args.out, mode, args.retrieval,
              epochs=1, batch_size=2, kind="synthetic_smoke")
        return evaluate(args.out, synthetic(dataset, "test", 2), engine,
                        args.out / "evaluation", "synthetic_smoke")
    if args.action == "smoke":
        return train(job, rows[:2], val[:2], engine, editor, args.out, mode, args.retrieval,
                     epochs=1, batch_size=2, kind="smoke")
    return train(job, rows, val, engine, editor, args.out, mode, args.retrieval,
                 epochs=CONFIG["epochs"], batch_size=CONFIG["batch_size"])


if __name__ == "__main__":
    print(json.dumps(execute(arguments(None)), ensure_ascii=False, indent=2))
