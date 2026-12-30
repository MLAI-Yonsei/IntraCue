import argparse
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

from intracue.frozen_entry import CHANGED
from intracue.inputs import JOBS, canonical, records
from intracue.memory import ROOT, digest, require, sha
from intracue.run import emit, save
from .workspace import write_readouts


def read(path):
    return json.loads(path.read_bytes())


def jsonl(path):
    return [json.loads(line) for line in path.read_bytes().splitlines() if line.strip()]


def score_readouts(cfg, items, source, folder, receipts=None, online=False):
    require((receipts is not None) != online, "Choose saved receipts or explicitly enable online judging")
    sys.path.insert(0, str(ROOT / "vendor"))
    from wsbench import llm, digest as instrument
    from wsbench.judge_config import ResolvedJudge
    from wsbench.registry import JudgeArgs
    if cfg["job"] == "wb_wrong":
        from wsbench.evals.wrong_intermediate import judge
        pick, base = "wb_pick", judge.wp.PROMPT_VERSION
        bank = patch.object(judge, "load_items", return_value=items)
    else:
        from wsbench.evals.model_multihop import judge
        pick, base = "mmh_pick", judge.mp.PROMPT_VERSION
        bank = patch.object(judge, "bank_file", return_value=({}, items))
    spec = cfg["judge"]
    ids = [r["id"] for r in items]
    require(len(ids) == len(set(ids)) == cfg["n"], "Invalid items")
    require(all(len(x["samples"]) == 1 for x in jsonl(source)), "Invalid readout")
    def blocked(*args, **kwargs):
        raise RuntimeError("Unexpected judge transport")
    def preflight(model, reasoning):
        require(model == spec["model"], "Unexpected judge")
    seen = {}
    def stream(prompts, *, schema, model, on_result, max_tokens=None, **kw):
        name = schema["name"]
        require(name in ("digest",pick) and name not in seen and model == spec["model"], "Invalid judge stage")
        require(not kw.get("fallbacks") and not kw.get("refusal_model"), "Unexpected fallback")
        cap = spec["max_pick_tokens"] if name == pick else (max_tokens or spec["max_pick_tokens"])
        bodies = [dict(model=model, input=[dict(role="system",content=s),dict(role="user",content=u)],
                       reasoning=spec["reasoning"], text={"format":{"type":"json_schema",**schema}},
                       max_output_tokens=cap,store=False) for s,u in prompts]
        seen[name] = len(bodies)
        if online:
            from openai import OpenAI
            client = OpenAI(api_key=os.environ["OPENAI_API_KEY"],base_url="https://api.openai.com/v1",max_retries=0)
            with (folder / (name + ".jsonl")).open("x",encoding="utf-8") as f:
                for i,body in enumerate(bodies):
                    response = client.responses.create(**body)
                    require(response.status == "completed" and response.output_text, "Incomplete judge response")
                    text = response.output_text
                    print(json.dumps(dict(body=body,text=text),ensure_ascii=False),file=f,flush=True)
                    on_result(i,llm._parse_object(text))
        else:
            saved = jsonl(receipts / (name + ".jsonl"))
            for i,(body,row) in enumerate(zip(bodies,saved,strict=True)):
                require(body == row["body"], f"Saved request mismatch at {name} {i}")
                on_result(i,llm._parse_object(row["text"]))
    config = JudgeArgs(readouts=source, out=folder, judge=ResolvedJudge(spec["model"],spec["reasoning"],False,"flag"),
                       layers=None,items=ids,limit=0,allow_missing=False,concurrency=12,rpm=30000,dry_run=False,
                       extra=dict(aggregate="summary",summ_model=spec["model"],summ_effort="high",
                                  summ_fallback="none",summ_concurrency="12"))
    require(instrument.MAX_TOKENS == spec["max_digest_tokens"] and
            instrument.prompt_version(base, config, judge.NAME) == spec["prompt_version"], "Wrong judge configuration")
    with bank, patch.object(llm,"preflight",preflight), \
         patch.object(llm,"api_key",blocked), patch.object(llm,"_make_client",blocked), patch.object(llm,"stream_json",stream):
        result = judge.run(config).to_json()
    rows = result["rows"]
    require([x["id"] for x in rows] == ids and result["config"]["prompt_version"] == spec["prompt_version"],
            "Wrong judge roster or prompt version")
    require(all(type(x["pass"]) is bool for x in rows), "Unjudged items remain")
    passed = sum(x["pass"] for x in rows)
    return result, dict(judged=len(rows), unjudged=0, scoring_status="scored", correct=passed,
                        pass_pct=100*passed/len(rows), requests=seen)


def main(argv):
    p = argparse.ArgumentParser()
    p.add_argument("--run",type=Path,required=True)
    p.add_argument("--items",type=Path,required=True)
    p.add_argument("--prompts",type=Path,required=True)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--receipts",type=Path)
    mode.add_argument("--online", action="store_true",help="Send prompts to a paid external judge")
    a=p.parse_args(argv)
    root=a.run
    previous=read(root/"metrics.json")
    require(previous.get("scoring_status")=="pending" and previous["job"] in ("wb_multi","wb_wrong"),"Expected pending run")
    cfg=JOBS[previous["job"]]
    profile=read(root/"run.json")["profile"]
    if cfg["job"] in CHANGED and cfg["tp"] == 1 and isinstance(profile, dict) and profile.get("tp") == 2:
        cfg=dict(cfg, tp=2)
    require(canonical(profile) == canonical(cfg), "Configuration changed")
    outputs=read(root/"fresh_outputs.json")
    require(all(x["draw"]==cfg["draw"] for x in outputs) and
            digest([[x["id"],x["draw"],x["answer"]] for x in outputs]) == previous["answers_sha256"],"Output mismatch")
    items=records(a.items,cfg["dataset"],"items")
    prompts=records(a.prompts,cfg["dataset"],"prompts")
    require(not (root/"judged.json").exists(), "Already scored")
    require([x["id"] for x in outputs] == [x["id"] for x in prompts], "Output order mismatch")
    with tempfile.TemporaryDirectory() as copy:
        source=write_readouts(prompts,outputs,Path(copy))
        require(sha(source.read_bytes())==previous["readouts_sha256"],"Readout mismatch")
        folder=Path(tempfile.mkdtemp(dir=root,prefix="judge_"))
        result, stats=score_readouts(cfg,items,source,folder,a.receipts,a.online)
        save(folder/"results.json",result)
        stats["results_sha256"]=sha((folder/"results.json").read_bytes())
        stats["evidence"]=folder.name
        save(root/"judged.json",{**previous,**stats})
        emit(stats)
