import asyncio
from contextlib import redirect_stdout, redirect_stderr
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import httpx

from intracue.memory import digest
from optimization import loop
from optimization.data import synthetic, ROSTERS
from optimization.luna.evidence import access_proof
from optimization.luna.transport import Budget, Gateway, payload, MODEL, URL, verify_model
from optimization.luna.workspace import WorkspaceEditor, SKILL, read_patch, prompt
from optimization.state import empty
from train import arguments

SPAN = "A sufficiently long latent readout used to check the training evidence path."


def completion(text):
    return [dict(type="item.completed",item=dict(type="command_execution", exit_code=0,aggregated_output=text)),
            dict(type="turn.completed")]


class Fixture:
    job = "s2d_main"
    info = dict(backend="test-only")

    def generate(self,messages,item,stage):
        ids = [1,2]
        gen = [3,4,5,6,7,8]
        h = digest([item,ids,gen])
        output = dict(AT="[DIAGNOSIS]allergy[/DIAGNOSIS]" if "New instruction" in messages[0]["content"]
                      else "[DIAGNOSIS]unknown[/DIAGNOSIS]", TT="Thinking", sha256=h,seed=42,
                      length_stop=False,thinking_n=4, sites=[(f"P{i}",v) for i,v in enumerate([1,2,3,4,6])])
        if stage in ("train","preview"):
            output["_sequence"] = ids,gen
            output["LT"] = [dict(layer=l,position=k,index=i,valid=True,text=SPAN,source=h)
                            for l in (44,52,60) for k,i in output["sites"]]
        return output


class FileEdits:
    identity = dict(transport="test-only")

    def __init__(self, fail=0):
        self.calls = []
        self.fail = fail

    def run(self,role,step,work,text,target):
        active=work/step
        is_meta=role=="meta"
        ev=work/"meta_agent/latent_evidence"/step if is_meta else active/"data/latent_evidence"
        records=sorted(ev.glob("*.json"))
        assert records and records[0].name in text
        assert not any("validation_" in f.read_text() for f in records)
        self.calls.append((role,step,len(records)))
        if self.fail>0:
            self.fail-=1
            (active/"stale").write_text("never commit")
            return completion("No evidence")
        assert not (active/"stale").exists()
        if is_meta:
            assert len((work/"meta_agent/train.jsonl").read_text().splitlines())==4
            if step=="iter2_sub0":
                assert "### Iteration 1" in text and "4 (2 sub-iterations)" in text
                assert (work/"meta_agent/skills/iter1/SKILL.md").is_file()
            (active/SKILL).write_text("## Skill Overview\n\nCheck feedback.\n")
        else:
            assert not (work/"meta_agent").exists()
            assert (active/SKILL).is_file()
            assert len(json.loads((active/"data/train.json").read_bytes())["detailed_results"])==2
            (active/"context/core.md").write_text("New instruction")
            (active/"retrieve_context.py").write_text('def retrieval_function(question):\n    return "New instruction"\n')
        return completion(json.loads(records[0].read_bytes())["latent_readouts"][0]["text"])


class LunaTests(TestCase):
    def test_train_path(self):
        with TemporaryDirectory() as t,redirect_stdout(io.StringIO()):
            root = Path(t)/"run"
            runner = FileEdits(fail=1)
            editor = WorkspaceEditor(root,runner,attempts=2)
            def retrieval(state,q):
                return state["documents"].get("core.md","")
            def rows(part,n):
                return [dict(r,id=k) for r,k in zip(synthetic("s2d",part,n),ROSTERS["s2d"][part]["ids"][:n],strict=True)]
            with patch("optimization.loop.sandbox",return_value=""),patch("optimization.loop.retrieve",retrieval), \
                 patch("optimization.tasks.retrieve",retrieval):
                loop.train("s2d_main",rows("train",4),rows("validation",2),
                           Fixture(),editor,root,retrieval="python",epochs=2,batch_size=2,kind="smoke")
            self.assertEqual([n for _,_,n in runner.calls],[1,1,2,2,4,2,2])
            self.assertEqual(len(list(root.rglob("LT_ACCESS.json"))),6)
            self.assertEqual(loop.selected(root,"smoke")[1]["name"],"iter1_sub1")
            self.assertEqual(len(editor.history),2)
            self.assertEqual(editor.history["iter1"]["train_accuracy"],0.5)
            self.assertEqual(editor.history["iter2"]["train_accuracy"],1)
            self.assertEqual(editor.history["iter2"]["val_accuracy"],1)
            with self.assertRaises(ValueError):
                loop.selected(root)

    def test_evidence_required(self):
        ev=[dict(latent_readouts=[dict(text=SPAN,valid=True)])]
        self.assertTrue(access_proof(completion(SPAN),ev))
        for change in ({"exit_code":1},{"type":"other"},{"aggregated_output":"short"}):
            events=completion(SPAN)
            events[0]["item"].update(change)
            with self.assertRaises(ValueError):
                access_proof(events,ev)
        ev[0]["latent_readouts"][0]["valid"]=False
        with self.assertRaises(ValueError):
            access_proof(completion(SPAN),ev)

    def test_bad_output(self):
        with TemporaryDirectory() as t:
            root=Path(t)
            (root/SKILL).parent.mkdir(parents=True)
            (root/SKILL).write_text("no overview")
            with self.assertRaises(ValueError):
                read_patch("meta",root,empty("python"))
            (root/"other").symlink_to(root/SKILL)
            with self.assertRaises(ValueError):
                read_patch("base",root,empty("python"))

    def test_cli_opt_in(self):
        opts=["smoke","--synthetic","--job","s2d_main","--model","m","--out","o","--luna",
              "--adapter","a","--luna-catalog","c","--luna-requests","80"]
        with redirect_stderr(io.StringIO()):
            for extra in ([],["--allow-paid-editor","--luna-requests","121"],
                          ["--allow-paid-editor","--job","hp_main"],["--allow-paid-editor","--editor-port","80"]):
                with self.assertRaises(SystemExit):
                    arguments(opts+extra)
        self.assertEqual(arguments(opts+["--allow-paid-editor"]).device,"single")

    def test_limits(self):
        budget=Budget(61)
        for i in range(60):
            budget.take("iter1_sub0","meta")
        with self.assertRaises(ValueError):
            budget.take("iter1_sub0","meta")
        budget.take("iter1_sub0","base")
        with self.assertRaises(ValueError):
            budget.take("iter1_sub1","base")

    def test_model(self):
        with self.assertRaises(ValueError):
            payload({"model":"other"})
        with self.assertRaises(ValueError):
            verify_model({"model":"other"})
        obj=payload(dict(model=MODEL,store=True,tools=[{"type":"web_search"},{"type":"function"}]))
        self.assertEqual(obj["tools"],[{"type":"function"}])
        self.assertFalse(obj["store"])
        self.assertEqual(obj["reasoning"]["effort"],"high")
        self.assertNotIn("max_output_tokens",obj)
        self.assertEqual(payload(dict(model=MODEL,max_output_tokens=16384))["max_output_tokens"],16384)

    def test_local_relay(self):
        async def check(dest):
            def handler(req):
                self.assertEqual(str(req.url),URL)
                self.assertEqual(json.loads(req.content)["reasoning"]["effort"],"high")
                return httpx.Response(200,headers={"content-type":"text/event-stream"},
                    content=b'data: {"type":"response.completed","response":{"model":"gpt-6-luna","usage":{"input_tokens":1}}}\n\n')
            b=Budget(1)
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                relay=Gateway(client,"test",b,"base","iter1_sub0",dest)
                for _ in range(2):
                    chunks=[]
                    async def drain():
                        pass
                    writer=SimpleNamespace(write=chunks.append,drain=drain,close=lambda:None)
                    reader=asyncio.StreamReader()
                    body=json.dumps(dict(model=MODEL)).encode()
                    reader.feed_data(f"POST /v1/responses HTTP/1.1\r\nContent-Length: {len(body)}\r\n\r\n".encode()+body)
                    reader.feed_eof()
                    await relay.accept(reader,writer)
                    self.assertTrue(chunks)
                self.assertEqual(relay.completed,1)
                self.assertTrue(relay.failed)
                self.assertEqual(b.total,1)
                self.assertNotIn("Bearer", (dest/"requests.jsonl").read_text())
        with TemporaryDirectory() as t:
            asyncio.run(check(Path(t)))
