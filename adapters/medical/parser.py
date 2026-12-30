import json

import re

from .scorer import score as bounded_score

ANSWER_CONTRACT = "End your response with a standalone final line in the form Answer: <answer>."

def task_prompt(dataset):
    tasks = {
        "s2d": "Read the symptom description and give the single most likely disease. Use one disease name, without listing alternatives.",
        "medcalc": ("Use the patient note and the question to compute the requested result. "
                    "Give the value in the requested units. For a date use MM/DD/YYYY. "
                    "For a date range write MM/DD/YYYY to MM/DD/YYYY."),
    }
    return f"{tasks[dataset]}\n{ANSWER_CONTRACT}"

def messages_for(dataset, row, *, context="", prompt=None):
    specification = task_prompt(dataset) if prompt is None else prompt
    if context:
        specification += "\n\n" + context
    return [{"role": "system", "content": specification}, {"role": "user", "content": row["input"]}]

FINAL_LINE = re.compile(
    r"^\s*(?:[-#]\s*)?(?:\*\*)?(?:(?:final\s+)?answer|diagnosis)"
    r"\s*(?:\*\*)?\s*:\s*(?:\*\*)?\s*(.*?)\s*$",
    re.IGNORECASE,
)

def _answer_text(value):
    if type(value) in (int, float):
        return str(value)
    if isinstance(value, str):
        result = value.strip().strip("`*").strip()
        return result or None
    return None

def extract_answer(dataset: str, output: str) -> str | None:
    if dataset not in {"s2d", "medcalc"}:
        raise ValueError(f"Unknown dataset {dataset!r}")
    if not isinstance(output, str) or len(output) > 500_000:
        return None
    body = output.rsplit("</think>", 1)[-1].strip()
    if "<think>" in body or not body:
        return None
    decoder = json.JSONDecoder()
    for opening in [m.start() for m in re.finditer(r"\{", body)][-100:][::-1]:
        try:
            record, _ = decoder.raw_decode(body, opening)
        except json.JSONDecodeError:
            continue
        if isinstance(record, dict) and any(key in record for key in ("answer", "Answer")):
            value = record.get("answer", record.get("Answer"))
            if dataset == "medcalc" and isinstance(value, list) and len(value) == 2:
                if all(type(part) is int for part in value):
                    return f"({value[0]}, {value[1]})"
            return _answer_text(value)
    lines = [line.strip() for line in body.splitlines() if line.strip() and not line.startswith("```")]
    for line in reversed(lines):
        match = FINAL_LINE.fullmatch(line)
        if match:
            return _answer_text(match.group(1))
    if len(lines) == 1 and len(lines[0]) <= 200:
        return _answer_text(lines[0])
    return None

def evaluate(row, text):
    parsed = extract_answer("medcalc", text)
    if parsed is None:
        return None, False
    label = dict(row, ground_truth_answer=row["answer"])
    response = json.dumps({"answer": parsed}, ensure_ascii=False)
    return parsed, bool(bounded_score(response, label)["correct"])
