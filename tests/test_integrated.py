import io
import json
from pathlib import Path
import tempfile
from contextlib import redirect_stdout
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import evaluate
from adapters import engine, workspace
from adapters.medical import evaluate as med_evaluate, groups
from adapters.medical.scorer import bounded_numeric
from adapters.tokenization import partition
from intracue.inputs import JOBS, canonical, records
from intracue.memory import ROOT, digest, load_memory
from intracue.run import save
from intracue.service import SERVICES, command
from intracue.parallel import support, parse_support


class Tokenizer:
    def convert_tokens_to_ids(self, names):
        return [8,9] if isinstance(names,list) else {"<channel|>":23, "<|channel>":21}[names]

    def encode(self, text, **kw):
        return [21,22]

    def decode(self, tokens, **kw):
        return "".join(map(str,tokens))


class Integrated(unittest.TestCase):
    def test_services(self):
        self.assertEqual(set(SERVICES),set(JOBS)-{"med_gemma"})
        for key in SERVICES:
            argv = command(key,Path("m"),8010)
            self.assertEqual(argv[argv.index("--port")+1],"8010")
        self.assertEqual(SERVICES["hp_main"]["gpus"],2)
        for job in ("hp_at", "hp_at_tt", "hp_at_lt"):
            self.assertEqual(SERVICES[job], SERVICES["hp_main"])
            self.assertEqual(JOBS[job]["concurrency"], JOBS["hp_main"]["concurrency"])
        self.assertEqual(SERVICES["wb_multi"]["tp"],2)
        self.assertEqual(SERVICES["wb_wrong"]["tp"],1)
        self.assertIn("--no-enable-prefix-caching",SERVICES["med_main"]["flags"])
        self.assertNotIn("--reasoning-parser",SERVICES["wb_multi"]["flags"])

    def test_launcher(self):
        with patch("os.execvp") as start, redirect_stdout(io.StringIO()):
            evaluate.main(["serve","--job","mu","--model","dummy","--port","8010","--print-only"])
            start.assert_not_called()

    def test_medical_jobs(self):
        for job in ("med_main","med_gemma","med_9b"):
            cfg=JOBS[job]
            self.assertTrue(load_memory(cfg["context"])("Compute a score."))
            self.assertEqual(cfg["sampling"]["seed"],42)
            self.assertEqual(cfg["tp"],1)
            args=["run","--job",job,"--data","data","--out","new_unique_output_dir","--model","model"]
            if job != "med_gemma":
                args+=["--port","8010"]
            with patch("intracue.native.main") as runner:
                evaluate.main(args)
                self.assertIn("--split",runner.call_args.args[0])

    def test_medical_score(self):
        r=dict(answer="4", calculator_id=2, lower_limit="3.9",upper_limit="4.1")
        self.assertEqual(med_evaluate(r,'Answer: 4'),("4",True))
        self.assertEqual(med_evaluate(r,'{"answer":7}'),("7",False))
        self.assertEqual(med_evaluate(r,'<think>4'),(None,False))
        self.assertEqual(bounded_numeric("2+3*4"),14)
        with self.assertRaises(ValueError):
            bounded_numeric("unknown(3)")

    def test_category_macro(self):
        rows=[dict(category=min(i,6),calculator_id=i,correct=i<6) for i in range(55)]
        stats=groups(rows)
        self.assertAlmostEqual(stats["category_macro_acc_pct"],600/7)
        self.assertAlmostEqual(stats["accuracy_pct"],600/55)

    def test_workspace_seeds(self):
        for job in ("wb_multi","wb_wrong"):
            cfg=JOBS[job]
            self.assertEqual(len(cfg["seed_by_id"]),33)
            ids=list(cfg["seed_by_id"])
            self.assertEqual(workspace.seed(cfg,ids[0],cfg["draw"]),cfg["seed_by_id"][ids[0]])
            if job=="wb_wrong":
                self.assertEqual(canonical([{i:workspace.seed(cfg,i,d) for i in ids} for d in range(3)]),
                                 cfg["seed_map_sha256"])

    def test_workspace_coverage(self):
        prompts=[dict(id=x,pos=4,site_token=" w") for x in ["b","a"]]
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)
            with self.assertRaises(ValueError):
                workspace.write_readouts(prompts,[],out)
            source=workspace.write_readouts(prompts,[dict(id=x,answer=x) for x in ["b","a"]],out)
            self.assertEqual(json.loads(source.read_text().splitlines()[0])["samples"],["a"])

    def test_token_boundaries(self):
        self.assertEqual(partition([5,9,6,1],8,9,{1})["answer_token_ids"],[6])
        self.assertEqual(partition([5],8,9,{1})["answer_token_ids"],[])
        self.assertEqual(engine.gemma_answer(Tokenizer(),[21,22,3,23,4,1]),"4")
        self.assertEqual(engine.gemma_answer(Tokenizer(),[21,22,4]),"")
        with self.assertRaises(ValueError):
            partition([5,9,9,1],8,9,{1})

    def test_generator_response(self):
        c=dict(id="k",draw=1,context="m",messages=[])
        item=(c,dict(seed=5),[1,2])
        cfg=JOBS["wb_wrong"]
        row=dict(model=cfg["model"],choices=[dict(token_ids=[5,9,4,248046],
                 prompt_token_ids=[1,2],finish_reason="stop")])
        self.assertEqual(engine.parse_response(cfg,item,row,Tokenizer())["answer"],"4")
        row["choices"][0]["prompt_token_ids"]=[3]
        with self.assertRaises(ValueError):
            engine.parse_response(cfg,item,row,Tokenizer())

    def test_support(self):
        self.assertEqual(support(parse_support("Supporting Passages: [2, 5]\nAnswer: yes"),[2,4]),.5)
        self.assertEqual(support(parse_support("Answer: yes"),[2,4]),0.)

    def test_judge_requires_explicit_transport(self):
        from adapters.judge import score_readouts
        with self.assertRaises(ValueError):
            score_readouts({},[],None,None)

    def test_workspace_judge_replays_with_bundled_items(self):
        from adapters.judge import score_readouts

        def respond(**request):
            name = request["text"]["format"]["name"]
            answer = {"digest": dict(items=[], rare=[]),
                      "mmh_pick": dict(choice=1, quote="example"),
                      "wb_pick": dict(choice=1, quote="example", rival_quote="sample")}[name]
            return SimpleNamespace(status="completed", output_text=json.dumps(answer))

        client = SimpleNamespace(responses=SimpleNamespace(create=respond))
        sdk = SimpleNamespace(OpenAI=lambda **kwargs: client)
        for job in ("wb_multi", "wb_wrong"):
            cfg = JOBS[job]
            data = ROOT / "data" / cfg["dataset"]
            prompts = records(data / "test_prompts.jsonl", cfg["dataset"], "prompts")
            items = records(data / "test_items.jsonl", cfg["dataset"], "items")
            outputs = [dict(id=p["id"], answer="sample response") for p in prompts]
            with self.subTest(job=job), tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
                root = Path(tmp)
                source = workspace.write_readouts(prompts, outputs, root)
                (root / "replay").mkdir()
                with patch.dict("sys.modules", openai=sdk), patch.dict("os.environ", OPENAI_API_KEY=""):
                    _, original = score_readouts(cfg, items, source, root, online=True)
                _, replay = score_readouts(cfg, items, source, root / "replay", receipts=root)
                self.assertEqual(replay["judged"], cfg["n"])
                self.assertEqual(replay, original)

    def test_judge_accepts_published_workspace_profiles(self):
        before = canonical([JOBS, SERVICES])
        for job, tp in (("wb_wrong", 1), ("wb_wrong", 2), ("wb_multi", 2)):
            cfg = dict(JOBS[job], tp=tp)
            data = ROOT / "data" / cfg["dataset"]
            prompts = data / "test_prompts.jsonl"
            rows = records(prompts, cfg["dataset"], "prompts")
            outputs = [dict(id=row["id"], draw=cfg["draw"], answer="sample") for row in rows]
            for mode in (["--receipts", "saved"], ["--online"]):
                with self.subTest(job=job, tp=tp, mode=mode), tempfile.TemporaryDirectory() as tmp:
                    out = Path(tmp)
                    metrics = workspace.score(cfg, {"prompts": prompts}, outputs, out)
                    metrics.update(job=job, answers_sha256=digest([[x["id"], x["draw"], x["answer"]] for x in outputs]))
                    save(out / "metrics.json", metrics)
                    save(out / "run.json", dict(profile=cfg))
                    save(out / "fresh_outputs.json", outputs)
                    with patch("adapters.judge.score_readouts", return_value=({}, dict(scoring_status="scored"))) as score, \
                         redirect_stdout(io.StringIO()):
                        evaluate.main(["judge", "--run", tmp, "--items", str(data / "test_items.jsonl"),
                                       "--prompts", str(prompts), *mode])
                    self.assertEqual(score.call_args.args[0], cfg)
                    self.assertTrue((out / "judged.json").is_file())
                    self.assertEqual(canonical([JOBS, SERVICES]), before)

    def test_judge_rejects_modified_workspace_profiles(self):
        wrong = JOBS["wb_wrong"]
        multi = JOBS["wb_multi"]
        for cfg, changes in ((wrong, dict(tp=3)), (wrong, dict(tp=True)), (wrong, dict(tp=2.0)),
                             (wrong, dict(tp=2, draw=2)), (wrong, dict(draw=True)),
                             (wrong, dict(tp=2, sampling=dict(wrong["sampling"], stream=0))),
                             (wrong, dict(tp=2, judge=dict(wrong["judge"], model="other"))),
                             (wrong, dict(tp=2, extra=True)), (multi, dict(tp=1)), (multi, dict(tp=2.0))):
            with self.subTest(job=cfg["job"], changes=changes), tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp)
                save(out / "metrics.json", dict(job=cfg["job"], scoring_status="pending"))
                save(out / "run.json", dict(profile={**cfg, **changes}))
                with self.assertRaisesRegex(ValueError, "Configuration changed"):
                    evaluate.main(["judge", "--run", tmp, "--items", "items", "--prompts", "prompts",
                                   "--receipts", "saved"])

    def test_selected_memory(self):
        from intracue.memory import FILES, verified
        self.assertEqual(sum(p.endswith("retrieve_context.py") for p in FILES),16)
        for name in FILES:
            self.assertTrue(verified(name))
