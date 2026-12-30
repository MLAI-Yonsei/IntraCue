from contextlib import redirect_stdout
import copy
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import MagicMock, patch

from adapters import engine
import evaluate
import frozen as f
from intracue.frozen_entry import configure, main
from intracue import generation as g
from intracue.service import command


class FrozenTests(unittest.TestCase):
    def test_profiles(self):
        self.assertEqual(set(f.CHANGED),{"med_main","med_gemma","wb_wrong"})
        self.assertEqual(sum(f.layout(j)["n"] for j in f.ORDER),9638)
        self.assertEqual([f.layout(j)["gpu_count"] for j in f.ORDER[:3]],[2,2,2])
        self.assertEqual(f.JOBS["wb_multi"]["draw"],2)
        self.assertEqual(f.JOBS["wb_wrong"]["draw"],1)
        self.assertNotIn("s2d_tp2",f.ORDER)

    def test_config(self):
        with patch.dict(f.JOBS,copy.deepcopy(f.JOBS)), patch.dict(f.SERVICES,copy.deepcopy(f.SERVICES)), \
             patch.dict(g.VARIANTS,copy.deepcopy(g.VARIANTS)):
            for job in f.ORDER:
                orig = copy.deepcopy(f.JOBS[job])
                flags = command(job,Path("m"),9012) if job not in f.LOCAL else []
                configure(job)
                if job in {"med_main","wb_wrong","med_gemma"}:
                    orig["tp"]=2
                    if job=="med_gemma":
                        orig["engine_settings"]["tensor_parallel_size"]=2
                    else:
                        flags[flags.index("--tensor-parallel-size")+1]="2"
                self.assertEqual(f.JOBS[job],orig)
                if flags:
                    self.assertEqual(command(job,Path("m"),9012),flags)
            self.assertEqual(g.VARIANTS["intracue"]["engine"],"vllm")

    def test_commands(self):
        with tempfile.TemporaryDirectory() as tmp, patch("intracue.run.run") as r, patch("intracue.native.main") as n, \
             patch("intracue.parallel.main") as p:
            for job in f.ORDER:
                args = f.arguments(job,Path(tmp)/job,"weights",8921)
                self.assertEqual("--port" in args, job not in f.LOCAL)
                self.assertEqual("--gold" in args, job.startswith("hp_"))
                self.assertNotIn("--adapter", args)
                evaluate.main(args)
            self.assertEqual([r.call_count,n.call_count,p.call_count],[4,5,7])

    def test_gpu_pool(self):
        rows = "\n".join(f"{i}, GPU-{i}, GPU, 49000" for i in range(10))
        with patch.dict(os.environ,{"CUDA_VISIBLE_DEVICES":"0,1,2,3,4,5,6,7,8,9"}),patch("frozen.smi",return_value=rows):
            self.assertEqual(len(f.gpu_pool("0,1,2,3,4,5,6,7")),8)
            self.assertRaises(ValueError,f.gpu_pool,"0,1,2,3,4,5,6,7,8")
            self.assertRaises(ValueError,f.gpu_pool,"1,GPU-1")
            os.environ["CUDA_VISIBLE_DEVICES"]="3,7"
            self.assertRaises(ValueError,f.gpu_pool,"0,3")

    def test_eight_gpu_schedule(self):
        active = set()
        seen = []
        gate = threading.Barrier(4,timeout=10)
        lock = threading.Lock()
        errors = []
        def run(job,out,logs,cards):
            with lock:
                selected = {c["index"] for c in cards}
                if active & selected or len(cards)!=f.layout(job)["gpu_count"]:
                    errors.append(job)
                active.update(selected)
                seen.append(job)
            if job in f.ORDER[:4]:
                gate.wait()
            time.sleep(0.01)
            with lock:
                active.difference_update(selected)
            if job=="med_main":
                raise ValueError("injected failure")
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{"FROZEN_LOCK_DIR":tmp}), \
             patch("frozen.idle",return_value=True),patch("frozen.run_job",side_effect=run),redirect_stdout(io.StringIO()):
            pool=[{"uuid":"GPU-"+str(i),"index":str(i)} for i in range(8)]
            states = {}
            f.schedule(Path(tmp),Path(tmp),pool,f.ORDER,states,0)
            self.assertEqual(errors,[])
            self.assertCountEqual(seen,f.ORDER)
            self.assertEqual(set(seen[:4]),set(f.ORDER[:4]))
            self.assertIn("injected failure", states["med_main"])
            self.assertEqual(sum(x=="finished" for x in states.values()),15)
            self.assertEqual(len((Path(tmp)/"scores.csv").read_text().splitlines()),17)
            self.assertEqual(json.loads((Path(tmp)/"status.json").read_bytes())["active"],{})

    def test_locked_gpus(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{"FROZEN_LOCK_DIR":tmp}), \
             patch("frozen.idle",side_effect=lambda g:g["uuid"]!="GPU-1"):
            cards = [{"uuid":"GPU-"+str(i)} for i in range(4)]
            with f.reserve(cards,2) as first:
                self.assertEqual(first,[cards[0],cards[2]])
                with f.reserve(cards,2) as second:
                    self.assertEqual(second,[])
                with f.reserve(cards,1) as last:
                    self.assertEqual(last,[cards[3]])

    def test_vllm_main_uses_same_service_as_ablations(self):
        for job in f.ORDER:
            self.assertEqual(f.layout(job)["client"], "PY_VLLM")
        self.assertNotIn("s2d_main", f.LOCAL)
        profile = g.VARIANTS["intracue"]
        self.assertEqual((profile["engine"], profile["tp"], profile["concurrency"]), ("vllm", 2, 8))
        self.assertEqual(profile["selected"], "iter5_sub3")
        for job in ("s2d_at", "s2d_at_tt", "s2d_at_lt"):
            self.assertEqual(f.SERVICES[job], f.SERVICES["s2d_main"])

    def test_gemma_devices(self):
        with patch.dict(f.JOBS,copy.deepcopy(f.JOBS)),patch.dict(os.environ,{"CUDA_VISIBLE_DEVICES":"1,4"}), \
             patch.dict("sys.modules",{"vllm":MagicMock()}) as mod:
            cfg=f.JOBS["med_gemma"]
            self.assertRaises(ValueError,list,engine.gemma(cfg,[],"model",None,None))
            configure("med_gemma")
            list(engine.gemma(cfg,[],"model",None,None))
            self.assertEqual(mod["vllm"].LLM.call_args.kwargs["tensor_parallel_size"],2)

    def test_offline(self):
        with patch.dict(os.environ,{"OPENAI_API_KEY": self.id()}):
            self.assertNotIn("OPENAI_API_KEY",f.env_for(Path("python"),[]))
        self.assertRaises(ValueError,main,["wb_multi","judge","--online"])
        self.assertRaises(ValueError,main,["wb_multi","judge","--receipts","x","--on"])
        self.assertRaises(ValueError,main,["med_main","run","--job","hp_main"])

    def test_binding(self):
        with patch("subprocess.check_output",return_value='["abcd","efgh"]'):
            f.check_binding("python",{},[{"uuid":"GPU-ab-cd"},{"uuid":"GPU-ef-gh"}])
            self.assertRaises(ValueError,f.check_binding,"python",{},[{"uuid":"GPU-efgh"},{"uuid":"GPU-abcd"}])

    def test_weights_evidence(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{"MODEL_27B":tmp,"MODEL_27B_EVIDENCE":""}):
            ref=Path(tmp)/"reference.json"
            name="model.safetensors"
            shard=Path(tmp)/name
            shard.write_bytes(b"source")
            self.assertRaises(ValueError,f.snapshot,"s2d_main")
            record = dict(revision=f.JOBS["s2d_main"]["revision"],sha256={name:f.hashlib.sha256(b"source").hexdigest()})
            ref.write_text(json.dumps(record))
            os.environ["MODEL_27B_EVIDENCE"]=str(ref)
            self.assertEqual(f.snapshot("s2d_main")[0],Path(tmp).resolve())
            shard.write_bytes(b"changed snapshot")
            self.assertRaises(ValueError,f.snapshot,"s2d_main")

    def test_missing_capacity(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{"FROZEN_LOCK_DIR":tmp}), \
             patch("frozen.idle",return_value=True),patch("frozen.run_job") as run,redirect_stdout(io.StringIO()):
            states = {}
            pool=[{"uuid":"GPU-A","index":"0"}]
            f.schedule(Path(tmp),Path(tmp),pool,["hp_main","med_9b"],states,0)
            self.assertEqual(run.call_count,1)
            self.assertEqual(run.call_args.args[0],"med_9b")
            self.assertIn("blocked",states["hp_main"])
