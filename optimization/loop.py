from copy import deepcopy

from intracue.inputs import canonical, JOBS
from intracue.memory import require, digest
from .data import CONFIG, ROSTERS, check
from .editors import apply
from .state import save, read, empty, load, commit, retrieve, sandbox
from .tasks import reference, run_batch


def pick(job, history):
    fields = CONFIG["profiles"][job]["selection"]
    return max(history, key=lambda row: (*[row["validation"][f] for f in fields], -row["epoch"]))


def update(job, role, state, evidence, refs, skills, epoch, batch, editor, folder):
    folder.mkdir(parents=True, exist_ok=False)
    profile = CONFIG["profiles"][job]
    goals = {"s2d": "Identify the most likely disease and finish with [DIAGNOSIS]name[/DIAGNOSIS].",
             "hotpotqa": "Answer from the supplied passages with Supporting Facts and Answer lines.",
             "musique": "Resolve the bridge and use Supporting Passages and Answer lines.",
             "medcalc": "Apply the appropriate clinical calculation and end with Answer: and its value.",
             "wb_model_multihop": "Recover the original source model's recorded intermediate bridge.",
             "wb_wrong_intermediate": "Recover the historical incorrect bridge used by the source model."}
    dataset = JOBS[job]["dataset"]
    overview = dict(job=job, dataset=dataset, task=goals[dataset], epoch=epoch, batch=batch,
                    feedback_channels=profile["channels"], evidence_n=len(evidence))
    payload = dict(overview=overview, state=deepcopy(state), feedback=deepcopy(evidence))
    if role == "meta":
        payload.update(training_reference=refs, skills=deepcopy(skills))
    save(folder / "request.json", payload)
    reply = editor.call(role, deepcopy(payload), folder)
    save(folder / "reply.json", reply)
    result = apply(state, role, reply)
    if role == "base":
        probe = evidence[0]["input"]
        first = retrieve(result, probe)
        require(isinstance(first, str) and retrieve(result, probe) == first, "Unstable retrieval")
    return result


def train(job, train_rows, validation, engine, editor, root, mode="offline", retrieval="rules",
          epochs=5, batch_size=50, kind="optimization"):
    require(kind in ("demo", "smoke", "synthetic_smoke", "optimization") and (kind == "demo") == (mode == "demo"),
            "Mismatched run type")
    require((kind == "demo") == (engine.info["backend"] == "synthetic"), "Wrong generation backend")
    require(0 < epochs <= CONFIG["epochs"] and batch_size > 0, "Invalid schedule")
    require(train_rows and validation, "Empty data")
    check()
    train_ids, val_ids = [[r["id"] for r in rows] for rows in (train_rows, validation)]
    require(len(set(train_ids + val_ids)) == len(train_ids + val_ids), "Duplicate or overlapping IDs")
    if kind not in ("demo", "synthetic_smoke"):
        ds = ROSTERS[JOBS[job]["dataset"]]
        for part, keys in zip(("train","validation"), (train_ids,val_ids), strict=True):
            expected = ds[part]["ids"]
            require(keys == (expected if kind == "optimization" else expected[:len(keys)]), "Wrong roster")
    if kind == "synthetic_smoke":
        require(job == "s2d_main" and len(train_rows) == len(validation) == 2, "Invalid synthetic smoke job")
    if retrieval == "python":
        require(sandbox(empty("python"), "probe") == "", "Isolated retrieval unavailable")
    root.mkdir(parents=True, exist_ok=False)
    profile = CONFIG["profiles"][job]
    info = dict(job=job, kind=kind, engine=engine.info, editor=type(editor).__name__,
                editor_config=getattr(editor, "identity", None), config_sha256=canonical(CONFIG),
                profile=profile, epochs=epochs, batch_size=batch_size, retrieval=retrieval,
                train_ids_sha256=digest(train_ids), validation_ids_sha256=digest(val_ids))
    save(root / "run.json", info)
    refs = [reference(job,r) for r in train_rows]
    history, skills, previous = [], [], []
    state = empty(retrieval)
    def validate_epoch(epoch, batch, parent, state):
        label = f"iter{epoch}_sub{batch}" if epoch else "iter0"
        checkpoint = commit(root / "checkpoints" / label, state)
        result, _ = run_batch(job, validation, state, engine, "validation", epoch, batch,
                              root / "validation" / label, mode)
        record = dict(epoch=epoch, name=label, parent=parent, checkpoint_sha256=checkpoint,
                      validation=result)
        if hasattr(editor, "on_validation"):
            editor.on_validation(epoch, batch, result)
        history.append(record)
        save(root / "validation" / label / "selection.json", record)
        print(f"{job} {label} validation {result}", flush=True)
    validate_epoch(0, 0, None, state)
    for epoch in range(1, epochs+1):
        parent = pick(job, history)
        state = load(root / "checkpoints" / parent["name"], parent["checkpoint_sha256"])
        home = root / "training" / f"iter{epoch}"
        schedule = profile["meta"]
        snapshot = previous
        if schedule == "preview_each_epoch" or (epoch == 1 and schedule == "first_example_then_history"):
            _, snapshot = run_batch(job, train_rows[:1], state, engine, "preview", epoch, 0,
                                    home / "preview", mode)
        def meta(state, evidence):
            edited = update(job, "meta", state, evidence, refs, skills, epoch, 0, editor, home / "meta")
            skills.append(dict(epoch=epoch, skill=edited["skill"]))
            return edited
        if schedule != "first_batch":
            state = meta(state, snapshot)
        previous = []
        for batch, start in enumerate(range(0, len(train_rows), batch_size)):
            rows = train_rows[start:start + batch_size]
            folder = home / f"sub{batch}"
            _, evidence = run_batch(job, rows, state, engine, "train", epoch, batch,
                                    folder / "generation", mode)
            if batch == 0 and schedule == "first_batch":
                state = meta(state, evidence)
            state = update(job, "base", state, evidence, refs, skills, epoch, batch, editor, folder / "base")
            commit(folder / "output", state)
            previous.extend(evidence)
        validate_epoch(epoch, batch, parent["name"], state)
    best = pick(job, history)
    winner = load(root / "checkpoints" / best["name"], best["checkpoint_sha256"])
    require(commit(root / "selected", winner) == best["checkpoint_sha256"], "Checkpoint copy mismatch")
    save(root / "history.json", history)
    receipt = dict(job=job, kind=kind, selected=best, history_sha256=canonical(history),
                   run_sha256=canonical(info))
    save(root / "selection.json", receipt)
    return receipt


def selected(root, expected_kind="optimization"):
    receipt, info, history = [read(root / name) for name in ("selection.json", "run.json", "history.json")]
    job = info["job"]
    require(receipt["kind"] == info["kind"] == expected_kind and receipt["job"] == job,
            "Unexpected optimization run type")
    require(receipt["run_sha256"] == canonical(info) and receipt["history_sha256"] == canonical(history)
            and info["config_sha256"] == canonical(CONFIG), "Run configuration or history changed")
    require([x["epoch"] for x in history] == list(range(info["epochs"]+1)), "Incomplete history")
    require(pick(job, history) == receipt["selected"], "Selected checkpoint is not the validation winner")
    best = receipt["selected"]
    return job, best, load(root / "selected", best["checkpoint_sha256"])


def evaluate(root, rows, engine, out, mode="offline"):
    expected = {"demo":"demo", "synthetic_smoke":"synthetic_smoke"}.get(mode, "optimization")
    job, best, state = selected(root, expected)
    require(engine.job == job, "Evaluation job differs")
    if mode not in ("demo", "synthetic_smoke"):
        require(len(rows) == JOBS[job]["n"], "Wrong held-out sample count")
    out.mkdir(parents=True, exist_ok=False)
    metrics, _ = run_batch(job, rows, state, engine, "test", best["epoch"], 0,
                           out / "test", mode)
    result = dict(job=job, mode=mode, checkpoint_sha256=best["checkpoint_sha256"],
                  selected=best["name"], engine=engine.info, metrics=metrics)
    save(out / "result.json", result)
    return result
