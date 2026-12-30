import json
import math
import re

from intracue.inputs import JOBS, canonical
from intracue.memory import require, digest
from ..data import CONFIG


def project(row, case, packet, score, ids, generated):
    job = "s2d_main"
    profile = CONFIG["profiles"][job]
    require(packet["sha256"] == digest([row["id"], ids, generated]), "Mismatched training sequence")
    draws = dict(do_sample=False, temperature=None, top_p=None, top_k=None, num_beams=1,
                 num_return_sequences=1, max_new_tokens=profile["train_max_tokens"],
                 eos_token_id=[248046, 248044], pad_token_id=248044, use_cache=True,
                 cache_implementation="dynamic", disable_compile=True, return_dict_in_generate=True)
    adapter = CONFIG["reader"]["adapters"][profile["adapter"]]["weight_sha256"]
    signature = canonical([row["id"], case["query"], row["answer"], case["messages"], case["context"],
                           True, JOBS[job]["revision"], adapter, profile["layers"], packet["seed"],
                           draws, "s2d-medcalc-lt-v1"])
    rollout_id = canonical([signature, ids, generated])
    cells = {}
    sites = dict(packet["sites"])
    seq = ids + generated
    for cell in packet["LT"]:
        pair = (cell["layer"], cell["position"])
        require(cell["source"] == packet["sha256"] and pair not in cells and
                cell["layer"] in profile["layers"] and sites[cell["position"]] == cell["index"],
                "Unverified latent readout")
        cells[pair] = cell
    records = []
    for layer in profile["layers"]:
        for i in profile["positions"]:
            pos = "P" + str(i)
            coord, text, valid = None, "", False
            if pos in sites:
                loc = sites[pos]
                cell = cells[layer, pos]
                coord = dict(absolute_index=loc, token_id=seq[loc], relative_thinking_fraction=i/4 if i%4 else i//4,
                             thinking_prefix_tokens=math.ceil(packet["thinking_n"]*i/4),
                             thinking_fraction_censored=i != 0 and "P4" not in sites,
                             role={0:"prompt_end",4:"native_thinking_closer"}.get(i,"thinking_token"))
                text, valid = cell["text"].strip(), cell["valid"]
            records.append(dict(layer=layer, position=pos, coordinate=coord, text=text, valid=valid))
    return dict(item_id=row["id"], rollout_id=rollout_id, question=case["query"], context=case["context"],
                thinking=packet["TT"], answer=packet["AT"], ground_truth=row["answer"],
                reward=int(score["correct"]), latent_readouts=records)


def train_view(item):
    return dict(id=item["id"], patient_symptoms=item["input"], llm_response=item["AT"],
                llm_diagnosis=item["prediction"], ground_truth_diagnosis=item["ground_truth"],
                is_correct=item["correct"])


def overview(text):
    start = re.search(r"^##\s*Skill\s+Overview\s*$", text, re.M | re.I)
    require(start, "Missing Skill Overview")
    body = re.split(r"\n##\s+[^#]", text[start.end():], maxsplit=1)[0].strip()
    require(body, "Empty Skill Overview")
    return "\n".join("  "+s if s.strip() else "" for s in body.splitlines())


def history_string(evaluations, skills, empty):
    sections = []
    for skill in skills:
        n = skill["epoch"]
        v = evaluations[f"iter{n}"]
        count, folder = v["num_sub_iters"], v["last_sub_folder"]
        suffix = "s" if count>1 else ""
        sections.append(f"""### Iteration {n}
- **Train Accuracy**: {v['train_accuracy']:.2%} | **Val Accuracy**: {v['val_accuracy']:.2%}
- **Rollouts**: {v['total_rollouts']} ({count} sub-iteration{suffix})
- **Skill Overview**:
{overview(skill['skill'])}
- **Files**: `meta_agent/skills/iter{n}/SKILL.md`, `{folder}/context/`, `{folder}/retrieve_context.py`""")
    return "\n\n".join(sections) or empty


def access_proof(events, evidence):
    spans = {line.strip()[:96] for r in evidence for c in r["latent_readouts"] if c["valid"]
             for line in c["text"].splitlines() if len(line.strip())>=40}
    matches = []
    for number, event in enumerate(events, 1):
        item = event.get("item") or {}
        if event.get("type") != "item.completed" or item.get("type") != "command_execution" or item.get("exit_code") != 0:
            continue
        output = item.get("aggregated_output") or ""
        found = sorted(digest(s) for s in spans if s in output or json.dumps(s, ensure_ascii=False)[1:-1] in output)
        if found:
            matches.append(dict(event_line=number, matched_LT_spans_sha256=found))
    require(matches, "No verified access to a valid LT span")
    return matches
