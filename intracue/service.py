import argparse
import os
from pathlib import Path
import shlex
from .generation import devices, check_model
from .inputs import JOBS, read
from .memory import require, sha

SERVICES = read("services.json")


def command(job, path, port):
    spec = SERVICES[job]
    cfg = JOBS[job]
    flags = [f.replace("{port}",str(port)).replace("{model}",str(path)) for f in spec["flags"]]
    def field(name):
        return flags[flags.index("--" + name)+1]
    require(field("host")=="127.0.0.1" and 0 < port < 65536, "Invalid local service")
    require(field("served-model-name")==cfg["model"], "Wrong model alias")
    require(int(field("tensor-parallel-size"))==spec["tp"]==cfg.get("tp",2), "Wrong TP")
    require(spec["dp"]==cfg.get("dp",1) and spec["gpus"]==spec["tp"]*spec["dp"], "Wrong service layout")
    return ["vllm","serve",str(path),*flags]


def main(argv):
    p=argparse.ArgumentParser()
    p.add_argument("--job",choices=sorted(SERVICES),required=True)
    p.add_argument("--model",type=Path,required=True)
    p.add_argument("--port",type=int,required=True)
    p.add_argument("--print-only",action="store_true")
    args=p.parse_args(argv)
    job=args.job
    model=args.model.resolve()
    cmd=command(job,model,args.port)
    spec=SERVICES[job]
    print(shlex.join(cmd),flush=True)
    if args.print_only:
        return
    require(len(devices())==spec["gpus"], "Check allocated GPU count")
    cfg=JOBS[job]
    require(model.is_dir(),"Expected a local model directory")
    if cfg["model"]=="qwen3.6-27b":
        check_model(model)
    else:
        meta=JOBS["med_9b" if cfg["model"]=="qwen3.5-9b" else "med_gemma"]["model_files"]
        for name,expected in meta.items():
            if len(expected)==64:
                require(sha((model/name).read_bytes())==expected,"Unexpected "+name)
    os.environ.update(spec["environment"])
    os.execvp(cmd[0],cmd)
