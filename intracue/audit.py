import argparse
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path

from .inputs import JOBS
from intracue.run import emit, save


def main(argv):
    import evaluate
    parser = argparse.ArgumentParser(description="Check prepared inputs with local files")
    parser.add_argument("--paths", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    mapping = json.loads(args.paths.read_bytes())
    datasets = {cfg["dataset"] for cfg in JOBS.values()}
    if not mapping or not set(mapping) <= datasets:
        parser.error("Expected dataset names from configs/paths.example.json")
    if args.out and args.out.exists():
        parser.error("Choose a new report path")
    report = dict(passed={}, failed={}, omitted=[])
    for job, cfg in JOBS.items():
        paths = mapping.get(cfg["dataset"])
        if not paths:
            report["omitted"].append(job)
            continue
        try:
            permitted = {"items", "prompts"} if job.startswith("wb_") else {"data","gold"} if job.startswith("hp_") else {"data"}
            if set(paths) != permitted:
                raise ValueError("Expected " + ", ".join(sorted(permitted)))
            command = ["prepare","--job",job]
            for field,value in paths.items():
                command.extend(["--"+field, str(args.paths.parent / value)])
            with redirect_stdout(StringIO()) as buf:
                evaluate.main(command)
            info = buf.getvalue().strip()
            decoder = json.JSONDecoder()
            blocks = []
            while info:
                item, end = decoder.raw_decode(info)
                blocks.append(item)
                info = info[end:].strip()
            report["passed"][job] = blocks[-1]
            print(job,"OK",flush=True)
        except Exception as exc:
            report["failed"][job] = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
            print(job,"FAILED",report["failed"][job],flush=True)
    if args.out:
        save(args.out, report)
    emit({k:len(v) for k,v in report.items()})
    if report["failed"] or not report["passed"]:
        raise SystemExit(1)
