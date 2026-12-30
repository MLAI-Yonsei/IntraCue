import json
from statistics import mean

from adapters import medical, workspace
from adapters.judge import score_readouts
from intracue import hotpotqa, s2d
from intracue.inputs import JOBS, MU, answer_scores, gemma_bound, parse
from intracue.memory import verified, digest, limit_context, require, sha
from intracue.parallel import parse_support, support
from .data import CONFIG
from .lens import gate
from .state import retrieve, save


def query_for(job, row, test=False):
    if job.startswith("s2d_"):
        return next(row[k] for k in ("question", "symptoms", "input") if k in row)
    if job.startswith("hp_"):
        return hotpotqa.render_prompt(row)
    if job.startswith("wb_"):
        return row["reader_prompt"]
    if test and job == "mu":
        return row["input"].partition("\n\nPassages\n")[0].removeprefix("Question\n").strip()
    return row["input"]


def render(job, row, text, context, test=False):
    if job.startswith("med_"):
        return medical.messages_for("medcalc", {"input": text}, context=context)
    if job.startswith("wb_"):
        prefix = [dict(role="system", content=context)] if context else []
        return prefix + [dict(role="user", content=text)]
    if job.startswith("s2d_"):
        template = verified("configs/s2d_prompt.txt").decode()
        if not context.strip():
            section = "\n\n## Instructional Context\n{context}\n"
            require(template.count(section) == 1, "Unexpected S2D context section")
            template = template.replace(section, "")
        prompt = template.format(question=text, context=context)
    elif job == "mu":
        prompt = "\n\n".join(filter(None, (row["input"], context, MU["instruction"])))
    else:
        prompt = hotpotqa.render_prompt(row, context)
    return [dict(role="user", content=prompt)]


def bound(job, text, epoch, batch, stage):
    if not text:
        return ""
    if job == "s2d_gemma":
        return gemma_bound(text)
    if job.startswith("s2d_") and JOBS[job]["model"] == s2d.CFG["model"]:
        return s2d.bound_context(text)
    if job == "med_gemma":
        policy = "paragraph" if stage == "test" or (epoch, batch) >= (3, 1) else "reject"
    else:
        policy = "reject"
    return limit_context(text, CONFIG["context_bytes"], policy)


def prepare_input(job, row, get, epoch, batch, stage):
    test = stage == "test"
    query = query_for(job, row, test)
    raw = get(query)
    context = bound(job, raw, epoch, batch, stage)
    return dict(query=query, context=context, before_bytes=len(raw.encode()),
                messages=render(job, row, query, context, test))


def score(job, row, answer):
    if job.startswith("med_"):
        prediction, correct = medical.evaluate(row, answer)
        return dict(prediction=prediction, correct=correct)
    prediction = parse(job, answer)
    if job.startswith("s2d_"):
        return dict(prediction=prediction, correct=s2d.normalize(prediction) == s2d.normalize(row["answer"]))
    pairs = [answer_scores(prediction, label, job == "mu")
             for label in [row["answer"], *row.get("aliases", [])]]
    metrics = dict(prediction=prediction, correct=bool(max(x for x, y in pairs)),
                   answer_f1=max(y for x, y in pairs))
    if job == "mu":
        metrics["support_f1"] = support(parse_support(answer), row["support_idxs"])
    elif "supporting_facts" in row:
        predicted = set(map(tuple, hotpotqa.parse_output(answer)[1]))
        gold = set(map(tuple, row["supporting_facts"]))
        metrics["support_f1"] = 2 * len(predicted & gold) / max(1, len(predicted) + len(gold))
    return metrics


def summary(job, rows, scored, official=False):
    require(len(rows) == len(scored) > 0, "Incomplete scoring")
    n = len(scored)
    correct = sum(int(x["correct"]) for x in scored)
    result = dict(n=n, correct=correct)
    if job.startswith("hp_") or job == "mu":
        result.update(em_pct=100*correct/n, answer_f1_pct=100*mean(r["answer_f1"] for r in scored))
        if all("support_f1" in r for r in scored):
            result.update(support_f1_pct=100*mean(r["support_f1"] for r in scored))
    elif job.startswith("wb_"):
        result.update(pass_pct=100*correct/n)
    else:
        result.update(accuracy_pct=100*correct/n)
        if official and job.startswith("s2d_"):
            result.update(s2d.score_test({r["id"]: r["answer"] for r in rows}, scored))
        if official and job.startswith("med_"):
            result.update(medical.groups([dict(r, correct=m["correct"])
                                          for r, m in zip(rows, scored, strict=True)]))
    return result


def judge(job, rows, packets, folder, mode):
    if mode == "demo":
        return [p["AT"] == "violet" for p in packets]
    require(mode == "online", "Real WorkspaceBench scoring needs explicit judge permission")
    outputs = [dict(id=r["id"], answer=p["AT"]) for r,p in zip(rows, packets, strict=True)]
    source = workspace.write_readouts(rows, outputs, folder)
    result, status = score_readouts(dict(JOBS[job], n=len(rows)), [r["item"] for r in rows],
                                   source, folder, online=True)
    save(folder / "judge_result.json", result)
    save(folder / "judge_status.json", status)
    return [r["pass"] for r in result["rows"]]


def reference(job, row):
    value = {"id": row["id"], "input": query_for(job, row)}
    if job.startswith("wb_"):
        value["ground_truth"] = row["item"]["mc"]["gold"]
    else:
        value["ground_truth"] = row["answer"]
    for k in ("support_idxs", "supporting_facts", "aliases", "calculator_id", "category"):
        if k in row:
            value[k] = row[k]
    return value


def feedback(job, row, packet, applied, metrics):
    channels = CONFIG["profiles"][job]["channels"]
    evidence = dict(reference(job, row), context=applied["context"], **metrics)
    evidence["AT"] = packet["AT"]
    if "TT" in channels:
        evidence["TT"] = packet["TT"]
    if "LT" in channels:
        require(all(x["source"] == packet["sha256"] for x in packet["LT"]), "LT rollout mismatch")
        evidence["LT"] = [{k:r[k] for k in ("layer", "position", "text")} for r in packet["LT"] if r["valid"]]
    if "_evidence" in packet:
        evidence["workspace_record"] = packet["_evidence"]
    return evidence


def run_batch(job, rows, state, engine, stage, epoch, batch, folder, mode):
    require(stage in ("train", "validation", "preview", "test"), "Unknown stage")
    training = stage in ("train", "preview")
    folder.mkdir(parents=True, exist_ok=False)
    cases, packets = [], []
    with (folder / "rollouts.jsonl").open("x", encoding="utf-8") as log:
        for row in rows:
            case = prepare_input(job, row, lambda q: retrieve(state, q), epoch, batch, stage)
            p = engine.generate(case["messages"], row["id"], stage)
            require(training or "LT" not in p, "Reader invoked outside training")
            if "_sequence" in p:
                from .luna.evidence import project
                require(training and job == "s2d_main", "Unexpected editor source")
                p["_evidence"] = project(row, case, p, score(job, row, p["AT"]), *p.pop("_sequence"))
            cases.append(case)
            packets.append(p)
            record = dict(id=row["id"], query_sha256=sha(case["query"].encode()),
                          messages_sha256=digest(case["messages"]), context_sha256=sha(case["context"].encode()),
                          context_bytes=len(case["context"].encode()), before_bytes=case["before_bytes"],
                          **{k:v for k,v in p.items() if k not in ("TT","_evidence")})
            record["thinking_sha256"] = digest(p["TT"])
            if training and "TT" in CONFIG["profiles"][job]["channels"]:
                record["TT"] = p["TT"]
            print(json.dumps(record, ensure_ascii=False), file=log, flush=True)
    if job.startswith("wb_"):
        flags = judge(job, rows, packets, folder, mode)
        marks = [dict(id=r["id"], correct=flag) for r,flag in zip(rows, flags, strict=True)]
    else:
        marks = [dict(id=r["id"], **score(job, r, p["AT"])) for r,p in zip(rows, packets, strict=True)]
    metrics = summary(job, rows, marks, official=stage=="test" and mode not in ("demo", "synthetic_smoke"))
    metrics.update(length_stops=sum(p["length_stop"] for p in packets),
                   context_truncations=sum(c["before_bytes"] > len(c["context"].encode()) for c in cases))
    save(folder / "scores.json", marks)
    save(folder / "summary.json", metrics)
    evidence = []
    if training:
        evidence = [feedback(job, r, p, c, m)
                    for r,p,c,m in zip(rows, packets, cases, marks, strict=True)]
        if job == "s2d_gemma":
            gate(evidence)
        if job == "s2d_main":
            require(any(x.get("LT") for x in evidence), "No valid S2D latent evidence")
    return metrics, evidence
