import json
import unittest
from unittest.mock import patch

from intracue.memory import ROOT
from intracue.s2d import score


class PublicCheckout(unittest.TestCase):
    def test_input_fingerprints(self):
        from intracue.inputs import read
        checks = read("cpu_checks.json")
        allowed = {"ids_sha256", "context_sha256", "messages_sha256", "requests_sha256", "gold_sha256"}
        for job, fields in checks.items():
            with self.subTest(job=job):
                self.assertLessEqual({"context_sha256", "messages_sha256"}, set(fields))
                self.assertLessEqual(set(fields), allowed)
        self.assertLessEqual(set(read("s2d_preview.json")), {
            "item", "messages", "prompt_n", "prompt_sha256", "seed", "model_revision", "adapter_sha256"
        })

    def test_data_files_and_order(self):
        from intracue.memory import digest, sha
        from optimization.data import check, training_data
        data = ROOT / "data"
        files = json.loads((data / "manifest.json").read_bytes())["files"]
        evaluation = json.loads((data / "paths.json").read_bytes())
        training = json.loads((data / "training.json").read_bytes())
        counts = check()
        self.assertEqual(set(counts), set(training))
        self.assertEqual(set(counts), set(evaluation))
        used = set()
        for name, splits in counts.items():
            training_data(name, data / "training.json")
            for split, n in splits.items():
                roles = evaluation[name] if split == "test" else training[name][split]
                for role, path in roles.items():
                    file = data / path
                    self.assertTrue(file.resolve().is_relative_to(data))
                    self.assertFalse(file.is_symlink())
                    raw = file.read_bytes()
                    spec = files[path]
                    self.assertEqual((name, split, role), (spec["dataset"], spec["split"], spec["role"]))
                    self.assertEqual(sha(raw), spec["sha256"], path)
                    rows = [json.loads(line) for line in raw.decode("utf-8-sig").splitlines()]
                    self.assertEqual(len(rows), n)
                    self.assertEqual(spec["n"], n)
                    ids = [row.get("id", f"paper-s2d-{split}-{i:03d}") for i, row in enumerate(rows)]
                    if name == "s2d" and split == "test":
                        ids = [f"paper-s2d-evaluation-{i:03d}" for i in range(n)]
                    self.assertEqual(digest(ids), spec["ids_sha256"], path)
                    used.add(path)
        self.assertEqual(used, set(files))
        self.assertEqual(len(used), 27)

    def test_split_overlap_requires_exact_text_and_label(self):
        from tools.s2d.overlap import identify_overlap
        questions = {"a": "one", "b": "two"}
        labels = {"a": "x", "b": "y"}
        row = dict(id="val", question="two", answer="y")
        self.assertEqual(identify_overlap(questions, labels, [row]), ("val", "b"))
        for rows in ([], [row, row], [dict(row, answer="x")], [dict(row, question="Two")]):
            with self.assertRaises(ValueError):
                identify_overlap(questions, labels, rows)

    def test_recompute_from_predictions_without_changing_inputs(self):
        from tools.s2d.overlap import rescore
        labels = dict(a="x", b="x", c="y")
        rows = [dict(id=k, prediction=p) for k, p in zip(labels, ["x", "y", "y"])]
        with patch.dict("intracue.s2d.CFG", {"classes": 2}):
            metrics = score(labels, rows)
            result = rescore(labels, rows, metrics, "b")
            self.assertEqual(result["full"]["correct"], 2)
            self.assertEqual(result["filtered"]["n"], 2)
            self.assertEqual(result["filtered"]["macro_f1_pct"], 100)
            self.assertEqual(len(labels), 3)
            self.assertEqual(len(rows), 3)
            with self.assertRaises(ValueError):
                rescore(labels, rows, dict(metrics, correct=3), "b")
            with self.assertRaises(ValueError):
                rescore(labels, rows[:-1], metrics, "b")
            with self.assertRaises(ValueError):
                rescore(labels, rows, metrics, "absent")

    def test_s2d_default_denominator_and_overlap(self):
        from intracue.s2d import CFG, load_data, score_test
        from intracue.inputs import grade
        from optimization.data import verify
        from tools.s2d.overlap import identify_overlap
        from optimization.tasks import summary
        data = ROOT / "data/s2d"
        questions, labels, _ = load_data(data / "test.jsonl")
        valid = verify("s2d", "validation", {"data": (data / "validation.jsonl").read_bytes()})
        val_id, excluded = identify_overlap(questions, labels, valid)
        self.assertEqual((val_id, excluded), (CFG["primary"]["validation_id"], CFG["primary"]["excluded_id"]))
        rows = [dict(id=k, prediction=v, correct=True) for k,v in labels.items()]
        results = score_test(labels, rows)
        self.assertEqual((results["n_generated"], results["n"], results["correct"]), (212, 211, 211))
        self.assertEqual(results["full"]["n"], 212)
        self.assertEqual(results["excluded_id"], excluded)
        for row in rows:
            if row["id"] == excluded:
                row.update(prediction="unknown", correct=False)
        for metric in [score_test(labels, rows), grade("s2d_9b", labels, rows),
                       grade("s2d_gemma", labels, rows),
                       summary("s2d_main", [dict(id=k,answer=v) for k,v in labels.items()], rows, official=True)]:
            self.assertEqual((metric["n"], metric["correct"], metric["macro_f1_pct"]), (211, 211, 100))
            self.assertEqual(metric["full"]["correct"], 211)
        self.assertEqual(summary("s2d_main", [{}], rows[:1])["n"], 1)
        for bad in (rows[:-1], rows[::-1], rows[:-1]+rows[:1]):
            with self.assertRaises(ValueError):
                score_test(labels, bad)

    def test_main_http_to_collector(self):
        import httpx
        import io
        import tempfile
        from contextlib import redirect_stdout
        from pathlib import Path
        import evaluate
        from intracue import collect
        import frozen
        from intracue.s2d import CFG
        calls = []
        def http(request):
            if request.url.path == "/v1/models":
                return httpx.Response(200, json={"data": [{"id": CFG["model"]}]})
            calls.append(json.loads(request.content))
            choice = dict(message={"content":"[DIAGNOSIS]unknown[/DIAGNOSIS]"}, finish_reason="stop")
            return httpx.Response(200, json=dict(model=CFG["model"], choices=[choice]))
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            root = Path(tmp)
            dest = root / "runs/s2d_main"
            client = httpx.Client(transport=httpx.MockTransport(http))
            with patch("httpx.Client", return_value=client):
                evaluate.main(["run", "--job", "s2d_main", "--out", str(dest), "--port", "8999",
                               "--data", str(ROOT / "data/s2d/test.jsonl")])
            self.assertEqual(len(calls), 212)
            self.assertTrue(all(r["seed"] == 42 and r["max_tokens"] == 8192 and
                                r["chat_template_kwargs"]["enable_thinking"] for r in calls))
            entry, = collect.collect(dest)
            m = entry["metrics"]
            self.assertEqual((m["n"], m["n_generated"], m["engine"]), (211, 212, "vllm"))
            self.assertEqual(collect.summarize([entry])["scored_unique"], ["s2d_main"])
            frozen.report(root, {})
            import csv
            with (root/"scores.csv").open() as file:
                line = next(r for r in csv.DictReader(file) if r["job"] == "s2d_main")
            self.assertEqual((line["n_generated"], line["n_scored"], line["status"]), ("212", "211", "scored"))
            path = dest / "metrics.json"
            path.write_text(json.dumps(dict(m, correct=m["correct"] + 1)))
            with self.assertRaises(ValueError):
                collect.collect(dest)

    def test_main_replica_coverage(self):
        import io
        import tempfile
        from contextlib import redirect_stdout
        from pathlib import Path
        import evaluate
        from intracue import collect
        from intracue.generation import save_prediction
        seen = {}
        def record(items, out, variant, port, concurrency):
            self.assertEqual((variant, concurrency), ("intracue", 8))
            seen[port] = [r["id"] for r in items]
            for item in items:
                save_prediction(out, item, "unknown", "stop", {})
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            dest = Path(tmp) / "result"
            data = ROOT / "data/s2d/test.jsonl"
            ports = [8040, 8010, 8030, 8020]
            with patch("intracue.run.run_vllm", side_effect=record):
                evaluate.main(["run", "--job", "s2d_main", "--out", str(dest), "--data", str(data),
                               "--replica-ports", *map(str, ports)])
            self.assertEqual([len(seen[p]) for p in ports], [59, 51, 51, 51])
            self.assertEqual([v for p in ports for v in seen[p]],
                             [f"paper-s2d-evaluation-{i:03d}" for i in range(212)])
            entry, = collect.collect(dest)
            self.assertEqual(entry["metrics"]["n"], 211)
            self.assertEqual(json.loads((dest / "run.json").read_bytes())["replica_sizes"], [59, 51, 51, 51])
