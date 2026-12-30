import sys

from intracue.inputs import JOBS
from intracue.memory import require
from intracue.service import SERVICES

CHANGED = ("med_main", "wb_wrong", "med_gemma")


def configure(job):
    if job not in CHANGED:
        return
    cfg = JOBS[job]
    require(cfg["tp"] == 1, "Expected a single-GPU source profile")
    cfg["tp"] = 2
    if job == "med_gemma":
        require(cfg["engine_settings"]["tensor_parallel_size"] == 1, "Unexpected Gemma profile")
        cfg["engine_settings"]["tensor_parallel_size"] = 2
    else:
        spec = SERVICES[job]
        ix = spec["flags"].index("--tensor-parallel-size") + 1
        require(spec["flags"][ix] == "1" and spec["gpus"] == spec["tp"] == spec["dp"] == 1,
                "Unexpected original service layout")
        spec.update(gpus=2, tp=2)
        spec["flags"][ix] = "2"


def main(args):
    import evaluate
    require(len(args) > 1 and args[0] in JOBS, "Use a frozen evaluation job")
    job, cmd = args[0], args[1:]
    if cmd[0] == "judge":
        require(job in ("wb_multi", "wb_wrong") and "--receipts" in cmd
                and not any("--online".startswith(s) for s in cmd if s.startswith("--") and s != "--"),
                "Only offline receipts are supported")
    else:
        require(cmd[0] in ("run","serve","prepare") and cmd[1:3] == ["--job",job], "Job mismatch")
    configure(job)
    return evaluate.main(cmd)


if __name__ == "__main__":
    main(sys.argv[1:])
