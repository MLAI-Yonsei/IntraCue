import argparse
import json
from pathlib import Path
import tempfile
import subprocess

from evaluate import verify_release
from .preview import check_inputs
from intracue.inputs import read
from intracue.memory import require, sha
from optimization.data import training_data
from optimization.luna.preflight import check_role, check_cli
from optimization.luna.transport import model_card, find_tool
from optimization.luna.workspace import write_train, prompt
from optimization.state import empty, sandbox


def check_retrieval():
    state = empty("python")
    require(sandbox(state, "check") == "", "Empty retrieval failed")
    state["documents"] = {"sample.md": "sample text"}
    state["retrieval"] = """
def retrieval_function(question):
    import errno
    import os
    from pathlib import Path
    if "OPENAI_API_KEY" in os.environ or "INTRACUE_SANDBOX" in os.environ:
        raise RuntimeError("Unexpected environment in retrieval")
    doc = Path("context/sample.md")
    value = doc.read_text(encoding="utf-8")
    try:
        doc.write_text("unexpected", encoding="utf-8")
    except OSError as err:
        if err.errno not in (errno.EROFS, errno.EACCES, errno.EPERM):
            raise
        return question + " " + value
    raise RuntimeError("Candidate mount is writable")
"""
    require(sandbox(state, "read") == "read sample text", "Unexpected retrieval result")


def check_sandboxes(binary=None, catalog=None):
    failed = []
    checks = [("retrieval", check_retrieval), ("meta", lambda: check_role("meta")),
              ("base", lambda: check_role("base"))]
    if catalog is not None:
        checks.extend([("meta CLI offline", lambda: check_cli("meta", binary, catalog)),
                       ("base CLI offline", lambda: check_cli("base", binary, catalog))])
    for label, fn in checks:
        try:
            fn()
        except Exception as exc:
            failed.append(label)
            print(f"{label} FAILED {type(exc).__name__} {str(exc)[-600:]}", flush=True)
        else:
            print(f"{label} PASS", flush=True)
    require(not failed, "Sandbox checks failed for " + ", ".join(failed))
    print("Isolated mounts, local relay and retrieval verified", flush=True)
    if catalog is None:
        print("CLI startup not checked. Include --luna-catalog with --sandbox.", flush=True)


def main():
    parser = argparse.ArgumentParser(description="Local checks only. No external API calls.")
    parser.add_argument("--paths",type=Path)
    parser.add_argument("--sandbox",action="store_true")
    parser.add_argument("--luna-catalog",type=Path)
    parser.add_argument("--codex-bin",type=Path)
    parser.add_argument("--device", choices=("auto", "single"),
                        help="Load the local generator and reader to inspect GPU placement")
    parser.add_argument("--model", type=Path)
    parser.add_argument("--adapter", type=Path)
    args = parser.parse_args()
    placement = (args.device, args.model, args.adapter)
    if any(placement) and not all(placement):
        parser.error("Use --device, --model and --adapter together for a local load check")
    verify_release()
    ref = read("s2d_preview.json")
    expected = read("luna_reference.json")
    first = ref["item"]+"-"+expected["rollout_prefix"]+".json"
    result = {"api_requests":0,"templates":{}}
    for role in ("meta","base"):
        value = sha(prompt(role,"iter1_sub0",first,{},[]).encode())
        require(value==expected["first_"+role],"Unexpected initial prompt")
        result["templates"][role] = "matched"
    if args.paths:
        check_inputs(args.paths,ref)
        train,valid = training_data("s2d",args.paths)
        rows = [dict(id=r["id"],input=r["question"],ground_truth=r["answer"]) for r in train]
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"train.jsonl"
            write_train(path,rows)
            require(sha(path.read_bytes())==expected["train_reference"],"Unexpected train reference bytes")
        result.update(train=len(train),validation=len(valid),reference="matched")
    catalog = None
    if args.luna_catalog:
        catalog = model_card(args.luna_catalog)
        result["catalog"]="entry found"
    if args.codex_bin or args.sandbox:
        tools = [("codex", args.codex_bin), ("uv", None)]
        if args.sandbox:
            tools.append(("bwrap", None))
        for name,path in tools:
            exe = find_tool(name,path)
            result[name]=subprocess.run([str(exe),"--version"],capture_output=True,text=True,
                                         check=True,timeout=15).stdout.strip()
    print(json.dumps(result,indent=2),flush=True)
    if args.sandbox:
        check_sandboxes(find_tool("codex", args.codex_bin), catalog)
    if args.device:
        from optimization.luna.devices import workspace_engine
        engine = workspace_engine(args.model, args.adapter, args.device)
        print(json.dumps(dict(engine=engine.info, api_requests=0, generated=0), indent=2))


if __name__=="__main__":
    main()
