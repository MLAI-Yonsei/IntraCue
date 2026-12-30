from contextlib import redirect_stdout
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from intracue.inputs import JOBS
from optimization.data import check, CONFIG, ROSTERS, verify, synthetic, paired
from optimization.editors import apply, Editor
from optimization.engine import DemoEngine, seed
from optimization.lens import sites, split, valid, seed_for
from optimization.loop import selected, pick
from optimization.state import read, empty, commit, load, retrieve
from optimization.tasks import prepare_input, bound, feedback, score
from train import demo


class Tokenizer:
    def encode(self, text, add_special_tokens=False):
        return [6, 7]

    def convert_tokens_to_ids(self, tokens):
        if isinstance(tokens, list):
            return [8, 9]
        return 3 if tokens == "<channel|>" else 6


class OptimizationTests(TestCase):
    def test_preview_readouts(self):
        from tools.s2d import preview
        ref = dict(item="case", prompt_n=10, prompt_sha256="prompt", seed=42)
        points = [("P0", 9), ("P1", 10), ("P2", 11), ("P3", 12), ("P4", 14)]
        cells = [dict(layer=layer, position=name, index=index, source="sample", valid=True,
                      text="clue", seed=seed_for("s2d_main", "case", layer, points))
                 for layer in (44, 52, 60) for name, index in points]
        output = dict(prompt_n=10, prompt_sha256="prompt", seed=42, thinking_n=4,
                      generated_n=8, AT="answer", TT="trace", sha256="sample", LT=cells)
        self.assertEqual(preview.check_output(output, ref)["status"], "PASS")
        for change in (dict(source="other"), dict(index=1), dict(seed=-1), dict(text="")):
            changed = [dict(cells[0], **change), *cells[1:]]
            self.assertEqual(preview.check_output(dict(output, LT=changed), ref)["status"], "FAIL")

    def test_s2d_initial_messages(self):
        row = synthetic("s2d", "train", 1)[0]
        for job in JOBS:
            if JOBS[job]["dataset"] != "s2d":
                continue
            for stage in ("preview", "train", "validation"):
                msg, = prepare_input(job, row, lambda q: "", 1, 0, stage)["messages"]
                self.assertNotIn("## Instructional Context", msg["content"])
                self.assertIn("[/DIAGNOSIS]\n\n\n## Patient Symptoms\n" + row["question"], msg["content"])

    def test_s2d_memory_messages(self):
        from optimization.tasks import render
        from intracue.memory import verified
        template = verified("configs/s2d_prompt.txt").decode()
        for stage in (True, False):
            for ctx in ("", " \n "):
                msg, = render("s2d_main", {}, "Case", ctx, stage)
                self.assertNotIn("## Instructional Context", msg["content"])
            ctx = "One\n\nTwo {context}"
            msg, = render("s2d_main", {}, "Case", ctx, stage)
            self.assertEqual(msg["content"], template.format(question="Case", context=ctx))

    def test_all_profiles(self):
        self.assertEqual(len(CONFIG["profiles"]), 16)
        self.assertEqual(len(check()), 6)
        self.assertEqual(sum(len(d["train"]["ids"]) for d in ROSTERS.values()), 1644)
        self.assertEqual(sum(len(d["validation"]["ids"]) for d in ROSTERS.values()), 384)

    def test_signed_split(self):
        with self.assertRaises(ValueError):
            verify("s2d","validation", {"data":b"{}\n"})
        with self.assertRaises(ValueError):
            paired("hotpotqa", {"data":[dict(id="a")], "gold":[dict(id="b")]}, ["a"])

    def test_positions(self):
        profile = CONFIG["profiles"]
        self.assertEqual(sites(profile["s2d_main"], 20, 20, 7, 27),
                         [("P0",19),("P1",21),("P2",23),("P3",25),("P4",27)])
        self.assertEqual(sites(profile["med_main"], 20, 20, 7, None), [("P2",23)])
        self.assertEqual(sites(profile["mu"], 20, 20, 0, None), [])
        self.assertEqual(len(sites(profile["s2d_gemma"], 40, 40, 4, 44)), 32)
        self.assertEqual([i for _, i in sites(profile["wb_multi"], 50, 50, 20, 70)], list(range(58,70)))
        self.assertEqual(sites(profile["wb_multi"], 50, 50, 0, None), [])

    def test_thinking_boundary(self):
        tok = Tokenizer()
        self.assertEqual(split(tok, [1,8], [2,3,9,5,248044], False), ([2,3],[5],2,4))
        self.assertEqual(split(tok, [1,8], [2,3], False), ([2,3],[],2,None))
        self.assertEqual(split(tok, [4,5], [6,7,8,3,9,106], True), ([8],[9],4,5))
        self.assertEqual(split(tok, [4,5], [8,9,106], True), ([],[8,9],2,None))
        with self.assertRaises(ValueError):
            split(tok,[8],[9,9],False)

    def test_seeds(self):
        self.assertEqual(seed("wb_multi", "x", "train"), 42)
        key = next(iter(JOBS["wb_wrong"]["seed_by_id"]))
        self.assertEqual(seed("wb_wrong", key, "test"), JOBS["wb_wrong"]["seed_by_id"][key])
        self.assertEqual(seed_for("s2d_at_lt","sample",52,[]),seed_for("s2d_main","sample",52,[]))

    def test_quality(self):
        self.assertFalse(valid("!!!"))
        self.assertFalse(valid("example " * 60))
        self.assertTrue(valid("- an alternative interpretation"))

    def test_no_label_in_prompt(self):
        for job, spec in JOBS.items():
            row = synthetic(spec["dataset"], "train", 1)[0]
            sentinel = "held_out_label"
            row.update(answer=sentinel, item={"mc":{"gold":sentinel}})
            for stage in ("train", "validation", "test"):
                case = prepare_input(job, row, lambda q: "", 1, 0, stage)
                self.assertNotIn(sentinel, json.dumps(case))

    def test_qa_query(self):
        row = synthetic("hotpotqa","x",1)[0]
        f = lambda q: "rule"
        train = prepare_input("hp_main",row,f,1,0,"train")
        self.assertIn("Passages", train["query"])
        self.assertEqual(train["context"],"rule")
        for job in ("hp_main", "hp_at", "hp_at_tt", "hp_at_lt"):
            for stage in ("train", "validation", "test"):
                with self.subTest(job=job, stage=stage):
                    self.assertEqual(prepare_input(job, row, f, 1, 0, stage), train)
        mu = synthetic("musique","x",1)[0]
        self.assertEqual(prepare_input("mu",mu,f,1,0,"test")["query"],mu["question"])
        self.assertEqual(prepare_input("mu",mu,f,1,0,"train")["query"],mu["input"])

    def test_s2d_context_budget(self):
        exact = "é" * 10000
        row = synthetic("s2d", "train", 1)[0]
        for job in ("s2d_main", "s2d_at", "s2d_at_tt", "s2d_at_lt"):
            for stage in ("preview", "train", "validation", "test"):
                for epoch, batch in ((1, 0), (5, 3)):
                    with self.subTest(job=job, stage=stage, epoch=epoch, batch=batch):
                        self.assertEqual(bound(job, exact, epoch, batch, stage), exact)
                        self.assertEqual(bound(job, exact + "é", epoch, batch, stage), exact)
                        case = prepare_input(job, row, lambda _: "guide\n\n" + exact,
                                             epoch, batch, stage)
                        self.assertEqual(case["context"], "guide")
                        self.assertIn("guide", case["messages"][0]["content"])
                        self.assertNotIn("é", case["messages"][0]["content"])

    def test_ablation_profiles(self):
        channels = {"at": ["AT"], "at_tt": ["AT", "TT"], "at_lt": ["AT", "LT"],
                    "main": ["AT", "TT", "LT"]}
        for prefix in ("s2d", "hp"):
            main = prefix + "_main"
            for suffix, expected in channels.items():
                job = prefix + "_" + suffix
                with self.subTest(job=job):
                    profile = CONFIG["profiles"][job]
                    self.assertEqual(profile["channels"], expected)
                    for key in ("dataset", "model", "revision", "n"):
                        self.assertEqual(JOBS[job][key], JOBS[main][key])
                    for key in ("meta", "parent", "selection", "train_max_tokens",
                                "test_max_tokens", "sampling_during_optimization"):
                        self.assertEqual(profile[key], CONFIG["profiles"][main][key])
                    for key in ("layers", "positions", "adapter"):
                        if "LT" in expected:
                            self.assertEqual(profile[key], CONFIG["profiles"][main][key])
                        else:
                            self.assertFalse(profile[key])

    def test_projection(self):
        for job, j in JOBS.items():
            row = synthetic(j["dataset"],"train",1)[0]
            p = DemoEngine(job).generate([{"content": "q"}], row["id"], "train")
            f = feedback(job,row,p,{"context":""},{"correct":False})
            self.assertEqual(set(f).intersection({"AT","TT","LT"}),set(CONFIG["profiles"][job]["channels"]))
            if "LT" in f:
                p["LT"][0]["source"] = "other"
                with self.assertRaises(ValueError):
                    feedback(job,row,p,{"context":""},{"correct":False})

    def test_selection(self):
        history = [dict(epoch=i, validation=dict(accuracy_pct=s)) for i,s in enumerate([68,76,84,86,84,88])]
        self.assertEqual(pick("s2d_main", history)["epoch"],5)
        self.assertEqual(pick("s2d_main", history[:5])["epoch"],3)
        qa = [dict(epoch=i, validation=dict(answer_f1_pct=a,em_pct=b))
              for i,(a,b) in enumerate([(70,65),(71,64),(71,65),(71,65)])]
        self.assertEqual(pick("mu",qa)["epoch"],2)

    def test_validation_policy(self):
        for job, profile in CONFIG["profiles"].items():
            with self.subTest(job=job):
                self.assertEqual(profile["parent"], "validation_best")
                scores = dict.fromkeys(profile["selection"], 0.0)
                history = [dict(epoch=i, validation=scores) for i in (0, 1)]
                self.assertEqual(pick(job, history)["epoch"], 0)
        with patch.dict(next(iter(CONFIG["profiles"].values())), parent="invalid"):
            with self.assertRaises(ValueError):
                check()

    def test_commit_and_reload(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp) / "selection"
            state = apply(empty(), "base", {"write":{"core.md":"a","extra.md":"b"},"delete":[],
                          "retrieval":{"core.md":{"terms":[],"priority":0},
                                       "extra.md":{"terms":["badge"],"priority":1}}})
            fingerprint = commit(p,state)
            self.assertEqual(retrieve(load(p,fingerprint),"badge"),"b\n\na")
            self.assertEqual(retrieve(state,"other"),"a")
            (p/"context/core.md").write_text("tampered")
            with self.assertRaises(ValueError):
                load(p,fingerprint)

    def test_editor_path_boundary(self):
        with self.assertRaises(ValueError):
            apply(empty(),"base",dict(write={"../x.md":"bad"},delete=[],retrieval={}))
        with self.assertRaises(ValueError):
            apply(empty("python"), "base", dict(write={"x.md":"x"},delete=[],retrieval="pass"))

    def test_editor_paging(self):
        def response(obj):
            return {"choices":[{"finish_reason":"stop","message":{"content":json.dumps(obj)}}]}
        with TemporaryDirectory() as tmp:
            with patch("optimization.editors.local", side_effect=[
                    response(dict(read="feedback", offset=0)),response(dict(skill="Read cases."))]) as model:
                result = Editor(10001, "local", None).call("meta", dict(overview={}, state=empty(),
                              feedback=[dict(AT="alpha",LT=[{"text":"cue"}])]),Path(tmp))
                self.assertEqual(result["skill"],"Read cases.")
                self.assertEqual(model.call_count,2)
                self.assertIn("cue",str(model.call_args.args[2]))

    def test_all_demo(self):
        with TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            out = Path(tmp)/"demo"
            report = demo(out, "all")
            self.assertEqual(report["passed"],16)
            for job in JOBS:
                home = out/job
                _, best, _ = selected(home,"demo")
                self.assertEqual(best["epoch"],1)
                with self.assertRaises(ValueError):
                    selected(home)
                requests = sorted(home.glob("training/*/*/base/request.json"))
                self.assertEqual(len(requests),4)
                for req in requests:
                    data = read(req)
                    self.assertNotIn("validation_",str(data))
                    self.assertNotIn("test_",str(data))
                    self.assertTrue(all(x["id"].startswith("train_") for x in data["feedback"]))
                self.assertEqual(read(home/"history.json")[2]["parent"],"iter1_sub1")
                self.assertFalse("LT" in json.loads((home/"evaluation/test/rollouts.jsonl").read_text().splitlines()[0]))
            with self.assertRaises(FileExistsError):
                demo(out,"mu")

    def test_new_smoke_route(self):
        from train import arguments, execute
        from optimization.editors import DemoEditor
        import os
        class MockModel(DemoEngine):
            info = {"backend":"stub"}
        with TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            out = Path(tmp)/"check"
            args = arguments(["smoke", "--job","s2d_main", "--synthetic", "--retrieval","rules",
                              "--model",tmp,"--adapter",tmp,"--editor-port","9000",
                              "--editor-model","test","--out",str(out)])
            prior = os.umask(0o077)
            try:
                with patch("train.verify_release"), patch("train.Engine", return_value=MockModel("s2d_main")), \
                     patch("train.Editor", return_value=DemoEditor()):
                    result = execute(args)
            finally:
                os.umask(prior)
            self.assertEqual(result["mode"],"synthetic_smoke")
            self.assertEqual(result["metrics"]["n"],2)
            self.assertEqual(read(out/"run.json")["kind"],"synthetic_smoke")
            with self.assertRaises(ValueError):
                selected(out)
