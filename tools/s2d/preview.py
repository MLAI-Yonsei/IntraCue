import argparse
import json
import os
from pathlib import Path

from adapters.engine import tokenizer
from evaluate import verify_release
from intracue.generation import tokenize
from intracue.inputs import JOBS, read
from intracue.memory import digest, require
from optimization.data import CONFIG, training_data
from optimization.engine import Engine
from optimization.lens import seed_for, sites
from optimization.tasks import prepare_input

JOB = "s2d_main"


def check_inputs(paths, ref):
    train, _ = training_data("s2d", paths)
    row = train[0]
    require(row["id"] == ref["item"], "First training ID differs")
    for stage in ("preview", "train"):
        case = prepare_input(JOB, row, lambda q: "", 1, 0, stage)
        require(not case["context"] and digest(case["messages"]) == ref["messages"],
                "Initial message differs at " + stage)
    profile = CONFIG["profiles"][JOB]
    require(profile["meta"] == "first_example_then_history", "Initial Meta schedule differs")
    require(CONFIG["seed"] == ref["seed"] and JOBS[JOB]["revision"] == ref["model_revision"]
            and CONFIG["reader"]["adapters"][profile["adapter"]]["weight_sha256"] == ref["adapter_sha256"],
            "Generator or reader configuration differs")
    return case["messages"]


def coordinates(ref, count):
    profile = CONFIG["profiles"][JOB]
    n = ref["prompt_n"]
    points = sites(profile, n, n, count, n + count)
    return [(layer, name, idx, seed_for(JOB, ref["item"], layer, points))
            for layer in profile["layers"] for name, idx in points]


def observed_coordinates(cells):
    return [(c["layer"], c["position"], c["index"], c["seed"]) for c in cells]


def check_output(output, ref):
    cells = output["LT"]
    count = output["thinking_n"]
    expected = coordinates(ref, count)
    checks = {key: output[key] == ref[key] for key in ("prompt_sha256", "prompt_n", "seed")}
    checks["generation"] = 0 < count < output["generated_n"] and all(output[k].strip() for k in ("AT", "TT"))
    checks["coordinates"] = len(expected) == 15 and observed_coordinates(cells) == expected
    checks["source"] = all(c["source"] == output["sha256"] for c in cells)
    checks["readouts"] = all(c["text"].strip() and c["valid"] for c in cells)
    return dict(status="PASS" if all(checks.values()) else "FAIL", checks=checks,
                observed_cells=len(cells), generated_tokens=output["generated_n"])


def compare(output, ref):
    cells = output["LT"]
    target = {(c["layer"], c["position"]): c for c in ref["cells"]}
    observed = {(c["layer"], c["position"]): c for c in cells}
    common = target.keys() & observed.keys()
    checks = {key: output[key] == ref[key] for key in
              ("prompt_sha256", "generated_sha256", "seed", "prompt_n", "generated_n")}
    checks.update({k: digest(output[k]) == ref[k] for k in ("TT", "AT")})
    checks["coordinates"] = len(cells) == len(observed) == len(target) == len(common)
    checks["source"] = all(c["source"] == output["sha256"] for c in cells)
    counts = {field: sum(observed[k][field] == target[k][field] for k in common)
              for field in ("index", "seed", "valid")}
    counts["text"] = sum(digest(observed[k]["text"].strip()) == target[k]["text_sha256"] for k in common)
    match = all(checks.values()) and all(v == len(target) for v in counts.values())
    return dict(status="MATCH" if match else "DIFFERENT", checks=checks, lt_matches=counts,
                expected_cells=len(target), observed_cells=len(cells), generated_tokens=output["generated_n"])


def main():
    p = argparse.ArgumentParser(description="Check the initial S2D training preview without an editor.")
    p.add_argument("--paths", type=Path, required=True)
    p.add_argument("--model", type=Path)
    p.add_argument("--adapter", type=Path)
    p.add_argument("--live", action="store_true")
    p.add_argument("--reference", type=Path, help="Optional local preview fingerprints for exact comparison")
    args = p.parse_args()
    if args.live != bool(args.adapter) or (args.live and not args.model):
        p.error("--live requires --model and --adapter. Omit --adapter for CPU checks.")
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    verify_release()
    ref = read("s2d_preview.json")
    messages = check_inputs(args.paths, ref)
    print("Initial messages and model configuration verified.", flush=True)
    if args.reference:
        reference = json.loads(args.reference.read_bytes())
        require(all(reference[k] == v for k, v in ref.items()), "Preview inputs differ")
        require(observed_coordinates(reference["cells"]) == coordinates(ref, reference["tt_n"]),
                "Site or seed formula differs for the reference lengths")
        print("Reference coordinates and seeds verified.", flush=True)
    if args.model:
        tok = tokenizer(JOBS["med_main"], args.model)
        ids = tokenize(tok, messages)
        require(len(ids) == ref["prompt_n"] and digest(ids) == ref["prompt_sha256"],
                "Initial prompt token IDs differ. Stopped before generation.")
        print(f"Matched all {len(ids)} input tokens.", flush=True)
        del tok
    if not args.live:
        print("No generation or latent readout requested.")
        return 0
    engine = Engine(JOB, args.model, args.adapter)
    output = engine.generate(messages, ref["item"], "preview")
    result = compare(output, reference) if args.reference else check_output(output, ref)
    result["environment"] = engine.info
    print(json.dumps(result, indent=2))
    return 0 if result["status"] in ("PASS", "MATCH") else 1


if __name__ == "__main__":
    raise SystemExit(main())
