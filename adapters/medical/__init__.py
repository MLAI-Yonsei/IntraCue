from collections import defaultdict
from statistics import mean
from .parser import evaluate, messages_for
from intracue.inputs import records
from intracue.memory import require
from intracue.run import save


def prepare(cfg, paths, get):
    for row in records(paths["split"], "medcalc", "split"):
        question = row["input"]
        context = get(question)
        messages = messages_for("medcalc", {"input": question}, context=context)
        yield dict(id=row["id"], context=context, draw=0, messages=messages)


def groups(rows):
    def split(field):
        buckets = defaultdict(list)
        for row in rows:
            buckets[str(row[field])].append(int(row["correct"]))
        return {k: dict(n=len(v), correct=sum(v), accuracy=mean(v)) for k, v in sorted(buckets.items())}
    categories = split("category")
    calculators = split("calculator_id")
    require(len(categories) == 7 and len(calculators) == 55, "Unexpected category coverage")
    correct = sum(int(row["correct"]) for row in rows)
    return dict(n=len(rows), correct=correct, accuracy_pct=100 * correct / len(rows),
                categories=categories, calculators=calculators,
                category_macro_acc_pct=100 * mean(v["accuracy"] for v in categories.values()),
                calculator_macro_pct=100 * mean(v["accuracy"] for v in calculators.values()))


def score(cfg, paths, outputs, out):
    rows = records(paths["split"], "medcalc", "split")
    scored = []
    for row, output in zip(rows, outputs, strict=True):
        require(row["id"] == output["id"] and output["draw"] == 0, "Misaligned medical outputs")
        parsed, correct = evaluate(row, output["answer"])
        scored.append(dict(id=row["id"], parsed_final_answer=parsed, correct=correct,
                           category=row["category"], calculator_id=row["calculator_id"]))
    stats = groups(scored)
    save(out / "scored.json", scored)
    return dict(scoring_status="scored", n_unparsed=sum(x["parsed_final_answer"] is None for x in scored),
                length_stops=sum(x["finish_reason"] == "length" for x in outputs), **stats)
