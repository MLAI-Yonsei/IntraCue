import argparse
import json
import math
from pathlib import Path

from intracue.collect import collect, read
from intracue.inputs import JOBS
from intracue.memory import digest, require
from intracue.s2d import load_data, score
from optimization.data import verify


def identify_overlap(questions, labels, validation):
    matches = [(row, key) for row in validation for key, question in questions.items()
               if row["question"] == question]
    require(len(matches) == 1, "Expected one exact validation/test text overlap")
    row, key = matches[0]
    require(row["answer"] == labels[key], "Overlapping examples have different labels")
    return row["id"], key


def rescore(labels, rows, metrics, excluded):
    require(excluded in labels, "Unknown excluded test ID")
    full = score(labels, rows)
    for name in ("n", "correct", "accuracy_pct", "macro_f1_pct"):
        require(math.isclose(full[name], metrics.get("full", metrics)[name], rel_tol=0, abs_tol=1e-9),
                f"Full-set score mismatch for {name}")
    kept = {key: label for key, label in labels.items() if key != excluded}
    filtered = score(kept, [r for r in rows if r["id"] != excluded])
    if "full" in metrics:
        require(metrics["excluded_id"] == excluded and metrics["n_generated"] == full["n"],
                "The reported cohort differs from the audited cohort")
        require(all(metrics[k] == v for k,v in filtered.items()), "Filtered metrics differ")
    return {"full": full, "filtered": filtered}


def main():
    parser = argparse.ArgumentParser(
        description="Report both S2D cohorts from one completed evaluation, without running a model.")
    parser.add_argument("--test", type=Path, required=True, help="S2D test.jsonl")
    parser.add_argument("--validation", type=Path, required=True, help="Original S2D val.jsonl")
    parser.add_argument("--run", type=Path, action="append", required=True,
                        help="One completed S2D job directory. Repeat for more jobs.")
    args = parser.parse_args()
    questions, labels, _ = load_data(args.test)
    validation = verify("s2d", "validation", {"data": args.validation.read_bytes()})
    val_id, excluded = identify_overlap(questions, labels, validation)
    kept = [key for key in labels if key != excluded]
    jobs = {}
    for path in args.run:
        entries = collect(path)
        require(len(entries) == 1, "Point --run at one completed job")
        entry = entries[0]
        job = entry["job"]
        require((job == "s2d_tp2" or (job in JOBS and JOBS[job]["dataset"] == "s2d")) and job not in jobs,
                "Expected distinct S2D evaluation jobs")
        rows = [read(p) for p in sorted((path / "predictions").glob("*.json"))]
        require([row["id"] for row in rows] == list(labels), "Unexpected prediction order")
        jobs[job] = rescore(labels, rows, entry["metrics"], excluded)
    print(json.dumps(dict(validation_id=val_id, removed_test_id=excluded,
                          kept_ids_sha256=digest(kept), jobs=jobs), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
