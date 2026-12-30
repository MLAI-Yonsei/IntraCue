import argparse
import csv
import fcntl
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from threading import Event, Lock
import hashlib
import io
import json
import os
from contextlib import contextmanager, ExitStack
from pathlib import Path
import signal
import socket
import subprocess as sp
import sys
import time
import urllib.request

from intracue import collect
import evaluate
from intracue.frozen_entry import CHANGED
from intracue.inputs import JOBS
from intracue.memory import ROOT, require
from intracue.service import SERVICES

STOP = Event()
PORTS = set()
PORT_LOCK = Lock()
VERIFY_LOCK = Lock()
VERIFIED = set()
ORDER = ("hp_main", "s2d_main", "med_main", "mu", "s2d_at", "s2d_at_tt", "s2d_at_lt",
         "hp_at", "hp_at_tt", "hp_at_lt", "s2d_9b", "med_9b", "s2d_gemma", "med_gemma",
         "wb_multi", "wb_wrong")
LOCAL = {"med_gemma"}
MODELS = {"qwen3.6-27b":"MODEL_27B", "qwen3.5-9b":"MODEL_9B", "google/gemma-4-31B-it":"MODEL_GEMMA"}
METRICS = ("correct","accuracy_pct","macro_f1_pct","category_macro_acc_pct","em_pct",
           "answer_f1_pct","support_f1_pct","pass_pct","length_stops")
PATHS = json.loads((ROOT/"data/paths.json").read_bytes())
require(set(ORDER) == set(JOBS) and len(ORDER) == 16 and sum(c["n"] for c in JOBS.values()) == 9638,
        "Unexpected evaluation roster")


def tag():
    return time.strftime("%Y%m%dT%H%M%S", time.gmtime()) + "_" + str(time.time_ns() % 1000000000)


def publish(path, data):
    tmp = path.with_name(path.name + "." + tag() + ".tmp")
    with tmp.open("x", encoding="utf-8") as f:
        f.write(data if isinstance(data,str) else json.dumps(data,indent=2,allow_nan=False) + "\n")
    tmp.replace(path)


def layout(job):
    cfg = JOBS[job]
    spec = cfg if job == "med_gemma" else SERVICES[job]
    tp, dp = spec["tp"], spec.get("dp", 1)
    backend = "vLLM in-process" if job == "med_gemma" else "vLLM"
    original = f"{backend} TP{tp} DP{dp}"
    width = 2 if job in CHANGED else tp
    actual, count = f"{backend} TP{width} DP{dp}", width*dp
    return dict(job=job, n=cfg["n"], context=cfg["context"], model=cfg["model"], revision=cfg["revision"],
                reference=original, actual=actual, changed=job in CHANGED, gpu_count=count,
                client="PY_VLLM", draw=cfg.get("draw"))


def arguments(job, out, model, port):
    cfg = JOBS[job]
    args = ["run","--job",job]
    for field,path in PATHS[cfg["dataset"]].items():
        args += ["--"+field,str(ROOT/"data"/path)]
    if job not in LOCAL:
        args += ["--port",str(port)]
    if cfg["runner"] == "local_adapter":
        args += ["--model",str(model)]
    return args + ["--out",str(out)]


def env_for(python, ids):
    env = {k:v for k,v in os.environ.items() if k not in
           {"OPENAI_API_KEY","OPENAI_BASE_URL","HF_TOKEN","PYTHONHOME","PYTHONPATH","VIRTUAL_ENV",
            "VLLM_API_KEY","CUDA_VISIBLE_DEVICES"}}
    env.update(PYTHONDONTWRITEBYTECODE="1", VLLM_NO_USAGE_STATS="1", HF_HUB_OFFLINE="1",
               HF_HUB_DISABLE_TELEMETRY="1", TRANSFORMERS_OFFLINE="1", CUDA_DEVICE_ORDER="PCI_BUS_ID",
               CUDA_VISIBLE_DEVICES=",".join(ids), TOKENIZERS_PARALLELISM="false", OMP_NUM_THREADS="1",
               PATH=str(python.parent)+os.pathsep+env["PATH"], NO_PROXY="127.0.0.1,localhost",
               no_proxy="127.0.0.1,localhost")
    return env


def setting(name, executable=False):
    value = os.environ.get(name)
    require(value, "Set " + name)
    p = Path(value).expanduser().absolute()
    require((p.is_file() and os.access(p,os.X_OK)) if executable else p.is_dir(),
            "Unavailable " + name)
    return p


def check_environment():
    python = setting("PY_VLLM", True)
    query = """import json,sys,importlib.metadata as m
print(json.dumps(dict(python=sys.version.split()[0], **{k:m.version(k) for k in sys.argv[1:]})))"""
    names = ["torch","transformers","httpx","vllm"]
    env = env_for(python,[])
    v = json.loads(sp.check_output([str(python),"-B","-c",query,*names],env=env,timeout=45))
    require(v["python"].startswith("3.12."), "Use Python 3.12")
    require(v["transformers"] == "5.19.0", "Unexpected Transformers version")
    require(v["vllm"].split("+")[0] == "0.32.0" and os.access(python.parent/"vllm",os.X_OK),
            "Check the vLLM environment and executable")
    return python, v


def snapshot(job):
    cfg = JOBS[job]
    model = setting(MODELS[cfg["model"]]).resolve()
    idx = model/"model.safetensors.index.json"
    shards = (set(json.loads(idx.read_bytes())["weight_map"].values()) if idx.exists()
              else {"model.safetensors"})
    require(shards and all((model/s).is_file() for s in shards), "Incomplete model snapshot")
    if model.parent.name == "snapshots":
        require(model.name == cfg["revision"], "Different model revision")
        return model, "snapshot revision"
    metadata = [model/".cache/huggingface/download"/(s+".metadata") for s in sorted(shards)]
    for path in metadata:
        if path.is_file():
            require(path.read_text().splitlines()[0].strip()==cfg["revision"], "Conflicting snapshot metadata")
    if all(path.is_file() for path in metadata):
        return model, "shard metadata"
    field = MODELS[cfg["model"]] + "_EVIDENCE"
    require(os.environ.get(field), "No local revision metadata. Supply pre-existing weights evidence in "+field)
    original = Path(os.environ[field]).read_bytes()
    ref = json.loads(original)
    require(ref["revision"]==cfg["revision"] and set(ref["sha256"])==shards,"Wrong weights evidence")
    stamp = hashlib.sha256(original).hexdigest()
    with VERIFY_LOCK:
        for name in sorted(shards):
            path = model/name
            stat = path.stat()
            cache_key = path,stat.st_size,stat.st_mtime_ns,stat.st_ino,stamp
            if cache_key in VERIFIED:
                continue
            with path.open("rb") as f:
                require(hashlib.file_digest(f,"sha256").hexdigest()==ref["sha256"][name],
                        "Weights differ from existing record")
            VERIFIED.add(cache_key)
    return model, "shard SHA-256, record "+stamp


def smi(*args):
    return sp.check_output(["nvidia-smi",*args],timeout=20,text=True).strip()


def gpu_pool(wanted):
    rows = smi("--query-gpu=index,uuid,name,memory.total","--format=csv,noheader,nounits")
    found = [list(map(str.strip,row)) for row in csv.reader(rows.splitlines())]
    visible = os.environ.get("CUDA_VISIBLE_DEVICES")
    allowed = {x.strip() for x in visible.split(",")} if visible is not None else None
    pool = []
    for key in wanted.split(","):
        match = [row for row in found if key.strip() in row[:2]]
        require(len(match) == 1, "Unknown or ambiguous GPU")
        idx,uuid,name,total = match[0]
        require(allowed is None or idx in allowed or uuid in allowed, "Outside CUDA_VISIBLE_DEVICES")
        require(uuid not in [g["uuid"] for g in pool], "Duplicate GPU")
        pool.append(dict(index=idx,uuid=uuid,name=name,total_mib=int(total)))
    require(1 <= len(pool) <= 8,"Select one to eight GPUs")
    return pool


def idle(g):
    mem,util = smi("-i",g["uuid"],"--query-gpu=memory.used,utilization.gpu",
                   "--format=csv,noheader,nounits").split(",")
    return int(mem)<1024 and int(util)==0 and not smi("-i",g["uuid"],"--query-compute-apps=pid",
                                                    "--format=csv,noheader,nounits")


@contextmanager
def reserve(pool, count):
    lockdir = Path(os.environ.get("FROZEN_LOCK_DIR",str(Path.home()/".cache/intracue_gpu_locks")))
    lockdir.mkdir(mode=0o700,parents=True,exist_ok=True)
    with ExitStack() as stack:
        picked = []
        for g in pool:
            f = stack.enter_context((lockdir/(g["uuid"]+".lock")).open("a"))
            try:
                fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:
                continue
            if not idle(g):
                f.close()
                continue
            picked.append(g)
            if len(picked) == count:
                break
        yield picked if len(picked) == count and all(idle(g) for g in picked) else []


def free_port():
    with PORT_LOCK:
        for _ in range(100):
            with socket.socket() as s:
                s.bind(("127.0.0.1",0))
                port = s.getsockname()[1]
                if port not in PORTS:
                    PORTS.add(port)
                    return port
    raise RuntimeError("No free loopback port")


@contextmanager
def process(cmd, env, log):
    require(not STOP.is_set(),"Stopped")
    print("START",cmd[3:6],flush=True)
    with log.open("xb") as f:
        p = sp.Popen(cmd,stdin=sp.DEVNULL,stdout=f,stderr=sp.STDOUT,env=env,cwd=ROOT,start_new_session=True)
        try:
            yield p
        finally:
            try:
                os.killpg(p.pid,signal.SIGTERM)
                until = time.monotonic()+45
                while time.monotonic()<until:
                    p.poll()
                    os.killpg(p.pid,0)
                    time.sleep(.5)
                os.killpg(p.pid,signal.SIGKILL)
            except ProcessLookupError:
                pass
            p.wait(timeout=30)


def wait_ready(p, port, alias):
    getter = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    until = time.monotonic()+1200
    while time.monotonic()<until:
        require(not STOP.is_set(),"Stopped")
        require(p.poll() is None, "Service stopped during startup")
        try:
            with getter.open(f"http://127.0.0.1:{port}/v1/models",timeout=4) as r:
                ids = [x["id"] for x in json.load(r)["data"]]
            require(alias in ids, "Service returned a different model")
            return
        except OSError:
            time.sleep(3)
    raise TimeoutError("Service startup exceeded 20 minutes")


def command(py, job, args):
    return [str(py),"-B","-m","intracue.frozen_entry",job,*args]


def run_job(job, out, logs, cards):
    info = layout(job)
    folder = out/"runs"/job
    require(not folder.exists(), "Existing partial output preserved")
    py, versions = check_environment()
    model,evidence = snapshot(job)
    with ExitStack() as stack:
        require(len(cards)==info["gpu_count"], "GPU count changed")
        ids = [g["index"] for g in cards]
        gpu_env = env_for(py,ids)
        require(all(idle(g) for g in cards), "GPU status changed before binding")
        check_binding(py,gpu_env,cards)
        port = free_port() if job not in LOCAL else None
        args = arguments(job,folder,model,port)
        env = env_for(py,ids if job in LOCAL else [])
        record = dict(**info, cards=cards, revision_evidence=evidence, versions=versions, command=command(py,job,args), start=time.time())
        if job not in LOCAL:
            flags = ["serve","--job",job,"--model",str(model),"--port",str(port)]
            record.update(service=command(py,job,flags), service_environment=versions)
        publish(logs/(job+".json"),record)
        if job not in LOCAL:
            service = stack.enter_context(process(record["service"],gpu_env,logs/(job+".service.log")))
            wait_ready(service,port,info["model"])
        with process(record["command"],env,logs/(job+".client.log")) as client:
            while client.poll() is None:
                require(not STOP.is_set(),"Stopped")
                if job not in LOCAL:
                    require(service.poll() is None or client.poll() == 0, "Service stopped during generation")
                time.sleep(2)
            require(client.returncode == 0, "Client failed, see client log")
        rows = collect.collect(folder)
        require(len(rows)==1 and rows[0]["job"]==job, "Missing or wrong result")


def check_binding(py, env, cards):
    query = """import json,torch
result=[]
for i in range(torch.cuda.device_count()):
    with torch.cuda.device(i):
        if not torch.cuda.is_bf16_supported():
            raise RuntimeError("Expected BF16")
        result.append(str(torch.cuda.get_device_properties(i).uuid))
print(json.dumps(result))"""
    values = sp.check_output([str(py),"-B","-c",query],env=env,timeout=120,text=True)
    actual = json.loads(values.strip().splitlines()[-1])
    clean = lambda x:x.lower().removeprefix("gpu-").replace("-","")
    require([clean(x) for x in actual]==[clean(g["uuid"]) for g in cards], "CUDA and allocated UUIDs differ")


def read_result(out,job):
    folder = out/"runs"/job
    rows = collect.collect(folder)
    require(len(rows)==1 and rows[0]["job"]==job,"Missing or mismatched job")
    record = json.loads((folder/"run.json").read_bytes())
    info = layout(job)
    profile = record["profile"]
    if job == "s2d_main" or job in CHANGED:
        require(profile.get("tp")==2,"Unknown TP layout")
    require(rows[0]["code"].get("frozen.py")==hashlib.sha256((ROOT/"frozen.py").read_bytes()).hexdigest(),
            "Results produced by a different runner")
    return dict(**rows[0],layout=info)


def report(out, states):
    records = []
    table = io.StringIO()
    w = csv.writer(table)
    w.writerow(["job","n_expected","n_generated","n_scored","layout","changed","status",*METRICS])
    for job in ORDER:
        cfg = layout(job)
        folder = out/"runs"/job
        m = {}
        state = states.get(job,"not_started")
        if (folder/"metrics.json").is_file() and state!="running":
            try:
                row = read_result(out,job)
                records.append(row)
                m = row["metrics"]
                state = "judge_pending" if m.get("scoring_status")=="pending" else "scored"
            except Exception as exc:
                state = "invalid: " + str(exc)
        elif folder.exists() and job not in states:
            state = "partial"
        states[job] = state
        n = m.get("n_generated",m.get("n",m.get("n_requests",0)))
        scored = m.get("judged", m.get("n",m.get("n_requests"))) if state in ("scored","judge_pending") else None
        if not m and folder.is_dir():
            n = progress(folder)
        w.writerow([job,cfg["n"],n,scored,cfg["actual"],cfg["changed"],state,*(m.get(k,"") for k in METRICS)])
    totals = collect.summarize(records)
    publish(out/"summary.json",dict(summary=totals,states=states,records=records))
    publish(out/"scores.csv",table.getvalue())
    return totals


def progress(folder):
    return max(len(list((folder/d).glob("*.json"))) for d in ("receipts","predictions"))


def select(waiting, count):
    return next((j for j in waiting if layout(j)["gpu_count"]<=count),None)


def schedule(out, logs, pool, todo, states, wait_seconds):
    active = {}
    waiting = list(todo)
    empty_since = None
    with ExitStack() as held, ThreadPoolExecutor(max_workers=len(pool)) as workers:
        while waiting or active:
            refreshed = False
            for future in list(active):
                if not future.done():
                    continue
                job, cards, locks = active.pop(future)
                locks.close()
                refreshed = True
                try:
                    future.result()
                    states[job] = "finished"
                except Exception as exc:
                    states[job] = "blocked: "+str(exc)
                print(job,states[job],flush=True)
                empty_since = None
            if STOP.is_set():
                for job in waiting:
                    states[job]="stopped"
                waiting.clear()
            busy = {g["uuid"] for _,cards,_ in active.values() for g in cards}
            free = [g for g in pool if g["uuid"] not in busy]
            while waiting and free and not STOP.is_set():
                possible = len(free)
                while job := select(waiting,possible):
                    count = layout(job)["gpu_count"]
                    locks = ExitStack()
                    try:
                        cards = locks.enter_context(reserve(free,count))
                    except BaseException:
                        locks.close()
                        raise
                    if cards:
                        held.callback(locks.close)
                        break
                    locks.close()
                    possible = count - 1
                if not job:
                    break
                free = [g for g in free if g not in cards]
                waiting.remove(job)
                states[job] = "running"
                print("ALLOCATE", job, [g["index"] for g in cards], layout(job)["actual"],flush=True)
                active[workers.submit(run_job,job,out,logs,cards)] = job,cards,locks
                empty_since = None
            if refreshed:
                report(out,states)
            publish(out/"status.json",dict(states=states,active={j:dict(gpus=[g["index"] for g in cards],
                    generated=progress(out/"runs"/j),expected=JOBS[j]["n"])
                    for j,cards,_ in active.values()},waiting=waiting,updated_unix=time.time()))
            if active:
                wait(active,timeout=20,return_when=FIRST_COMPLETED)
            elif waiting:
                empty_since = empty_since or time.monotonic()
                if time.monotonic()-empty_since>=wait_seconds or not select(waiting,len(pool)):
                    for job in waiting:
                        states[job]="blocked: too few idle allocated GPUs"
                    waiting.clear()
                else:
                    STOP.wait(min(15,wait_seconds))
    totals = report(out,states)
    publish(out/"status.json",dict(states=states,active={},waiting=[],updated_unix=time.time()))
    return totals


def preflight(logs):
    path = logs/"audit.json"
    status = sp.run([sys.executable,"-B","evaluate.py","audit","--paths","data/paths.json","--out",str(path)],
                    cwd=ROOT,env=env_for(Path(sys.executable),[]))
    require(path.is_file(),"Audit did not finish")
    result = json.loads(path.read_bytes())
    require(not result["omitted"] and set(result["passed"]) | set(result["failed"]) == set(ORDER),
            "Missing audit records")
    require(status.returncode == 0 or result["failed"],"Unexpected audit failure")
    for job in CHANGED:
        if job not in result["passed"]:
            continue
        args = ["prepare","--job",job]
        for field,p in PATHS[JOBS[job]["dataset"]].items():
            args.extend(["--"+field,str(ROOT/"data"/p)])
        try:
            text = sp.check_output(command(sys.executable,job,args),cwd=ROOT,text=True,
                                   env=env_for(Path(sys.executable),[]))
            while text.strip():
                value, n = json.JSONDecoder().raw_decode(text.lstrip())
                text = text.lstrip()[n:]
            require(value==result["passed"][job], "Input fingerprints differ")
        except Exception as exc:
            result["failed"][job] = str(exc)
            del result["passed"][job]
    publish(logs/"checked_inputs.json",result)
    return result


def judge_pending(out, job, receipts):
    require(job in ("wb_wrong","wb_multi") and receipts.is_dir(), "Expected local receipts directory")
    require(read_result(out,job)["metrics"].get("scoring_status")=="pending","Expected pending result")
    args = ["judge","--run",str(out/"runs"/job),"--receipts",str(receipts)]
    for field,path in PATHS[JOBS[job]["dataset"]].items():
        args += ["--"+field,str(ROOT/"data"/path)]
    py,_ = check_environment()
    sp.run(command(py,job,args),cwd=ROOT,env=env_for(py,[]),check=True)


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description="Evaluate fixed context memories using an allocated local GPU pool")
    commands = p.add_subparsers(dest="command", required=True)
    commands.add_parser("plan")
    for name in ("check","queue","collect","judge"):
        sub = commands.add_parser(name)
        sub.add_argument("--out",type=Path,required=True)
        if name=="queue":
            sub.add_argument("--gpus",required=True,help="Allocated physical NVIDIA indices or full GPU UUIDs")
            sub.add_argument("--jobs",nargs="+",choices=ORDER)
            sub.add_argument("--wait-seconds",type=int,default=180)
        if name=="judge":
            sub.add_argument("--job",choices=("wb_multi","wb_wrong"),required=True)
            sub.add_argument("--receipts",type=Path,required=True)
    a=p.parse_args()
    evaluate.verify_release()
    if a.command=="plan":
        for job in ORDER:
            info = layout(job)
            print(job,info["n"],info["actual"],"changed" if info["changed"] else "original")
        print("16 jobs, 9638 requests")
        return
    out = a.out.resolve()
    require(not out.is_relative_to(ROOT),"Use an output directory outside the code tree")
    if a.command in ("collect","judge"):
        require((out/"plan.json").is_file(),"Missing local run plan")
    out.mkdir(parents=True,exist_ok=True)
    fingerprint = hashlib.sha256((ROOT/"CHECKSUMS.sha256").read_bytes()).hexdigest()
    plan = dict(manifest=fingerprint,profiles=[layout(j) for j in ORDER])
    with (out/"queue.lock").open("a") as guard:
        fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if (out/"plan.json").exists():
            require(json.loads((out/"plan.json").read_bytes())==plan, "Different run plan or package")
        else:
            require(not (out/"runs").exists(), "Use an uncontaminated output directory")
            publish(out/"plan.json",plan)
        (out/"runs").mkdir(exist_ok=True)
        states = {}
        if (out/"summary.json").exists():
            states = json.loads((out/"summary.json").read_bytes()).get("states",{})
            states = {k:v for k,v in states.items() if v!="running"}
        if a.command=="judge":
            judge_pending(out,a.job,a.receipts.resolve())
        if a.command in ("judge","collect"):
            print(json.dumps(report(out,states),indent=2))
            return
        logs=out/"logs"/tag()
        logs.mkdir(parents=True)
        checks=preflight(logs)
        if a.command=="check":
            print("Full input preparation and three alternate layout checks",len(checks["passed"]),"/ 16")
            if checks["failed"]:
                raise SystemExit(1)
            return
        pool = gpu_pool(a.gpus)
        require(a.wait_seconds>=0,"Invalid wait time")
        requested = a.jobs or list(ORDER)
        require(len(set(requested))==len(requested),"Duplicate jobs")
        todo = []
        for job in requested:
            if job in checks["failed"]:
                states[job]="blocked: failed CPU preparation"
            elif (out/"runs"/job).exists():
                states[job]="preserved existing output" if (out/"runs"/job/"metrics.json").is_file() else "partial"
            else:
                todo.append(job)
                states[job]="waiting"
        for sig in (signal.SIGINT,signal.SIGTERM):
            signal.signal(sig,lambda *args:STOP.set())
        totals=schedule(out,logs,pool,todo,states,a.wait_seconds)
        print(json.dumps(totals,indent=2))
        if STOP.is_set() or not set(requested)<=set(totals["received"]):
            raise SystemExit(2)


if __name__=="__main__":
    main()
