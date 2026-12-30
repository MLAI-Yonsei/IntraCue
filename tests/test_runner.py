import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from intracue.memory import available, limit_context
from intracue.s2d import CFG, load_data, normalize, parse, prepare, score
from intracue.generation import partition, request_body, run_vllm, save_prediction
from intracue import run


class EvaluationTests(unittest.TestCase):
    def test_input_verification(self):
        from intracue.memory import ROOT
        from intracue.parallel import CHECKS
        data = ROOT / "data/s2d/test.jsonl"
        for variant in run.VARIANTS:
            job = "s2d_main" if variant == "intracue" else "s2d_" + variant
            with self.subTest(job=job):
                items, labels, info = run.get_inputs(data, variant)
                self.assertEqual(len(items), len(labels))
                self.assertEqual(info["messages_sha256"], CHECKS[job]["messages_sha256"])
                with patch.dict(CHECKS[job], messages_sha256="0" * 64):
                    with self.assertRaisesRegex(ValueError, "mismatch"):
                        run.get_inputs(data, variant)

    def test_count(self):
        self.assertEqual(len(available()), 16)
        self.assertEqual(set(run.VARIANTS), {"at", "at_lt", "at_tt", "intracue"})

    def test_limits(self):
        self.assertEqual(limit_context("abc\n\nxyz", 6, "paragraph"), "abc")
        self.assertEqual(limit_context("abc\nxyz", 6, "paragraph"), "abc")
        self.assertEqual(limit_context("ééé", 5, "paragraph"), "éé")
        with self.assertRaises(ValueError):
            limit_context("éé", 3, "reject")

    def test_s2d_context_budget(self):
        first = "é" * 9998
        exact = first + "\n\nab"
        for variant in run.VARIANTS:
            with self.subTest(variant=variant), patch("intracue.s2d.load_memory",
                    return_value={"a": exact, "b": exact + "c"}.__getitem__):
                items, _ = prepare(variant, {"one": "a", "two": "b"})
                self.assertEqual([item["after"] for item in items], [20000, 19996])
                self.assertIn(exact, items[0]["messages"][0]["content"])
                self.assertIn(first, items[1]["messages"][0]["content"])
                self.assertNotIn(exact, items[1]["messages"][0]["content"])

    def test_answer(self):
        self.assertEqual(parse("A [diagnosis]Allergy.[/DIAGNOSIS]"), "Allergy")
        self.assertEqual(parse("Diagnosis: migraine!"), "migraine")
        self.assertEqual(parse("A\nCold?"), "Cold")
        self.assertEqual(normalize("  Common   cold. "), "common cold")
        self.assertEqual(partition([6, 8, 9, 248046], 7, 8), ([6], [9], "stop"))
        self.assertEqual(partition([6], 7, 8), ([6], [], "length"))
        with self.assertRaises(ValueError):
            partition([8, 9, 8], 7, 8)

    def test_complete_unique_labels(self):
        labels = {str(i): f"disease {i}" for i in range(22)}
        rows = [{"id": k, "prediction": v} for k, v in labels.items()]
        self.assertEqual(score(labels, rows)["macro_f1_pct"], 100)
        rows[0]["prediction"] = "unknown"
        self.assertAlmostEqual(score(labels, rows)["macro_f1_pct"], 100 * 21 / 22)
        with self.assertRaises(ValueError):
            score(labels, rows[:-1])
        with self.assertRaises(ValueError):
            score(labels, rows[:-1] + rows[:1])

    def test_data_integrity(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "bad.jsonl"
            p.write_text('{"question":"q","answer":"a"}\n' * CFG["n"])
            with self.assertRaises(ValueError):
                load_data(p)

    def test_payload(self):
        messages = [{"role": "user", "content": "Question"}]
        self.assertEqual(request_body(messages), {"model": "qwen3.6-27b", "messages": messages,
            "temperature": 0, "top_p": 1, "seed": 42, "max_tokens": 8192, "n": 1,
            "chat_template_kwargs": {"enable_thinking": True}})

    def test_no_reuse(self):
        item = {"id": "one", "context_hash": "x"}
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            (p / "predictions").mkdir()
            save_prediction(p, item, "Diagnosis: example", "stop", {})
            with self.assertRaises(FileExistsError):
                save_prediction(p, item, "Diagnosis: other", "stop", {})

    def test_vllm_client(self):
        try:
            import httpx
        except ImportError:
            self.skipTest("httpx not installed")
        calls = []

        def endpoint(req):
            self.assertEqual(req.url.host, "127.0.0.1")
            if req.url.path == "/v1/models":
                return httpx.Response(200, json={"data": [{"id": CFG["model"]}]})
            self.assertEqual(req.url.path, "/v1/chat/completions")
            msg = json.loads(req.content)
            calls.append(msg["messages"][0]["content"])
            choice = {"message": {"content": "Diagnosis: synthetic", "reasoning": "ignored"}, "finish_reason": "stop"}
            return httpx.Response(200, json={"model": CFG["model"], "choices": [choice]})

        items = [{"id": str(i), "context_hash": "x", "messages": [{"role": "user", "content": str(i)}]}
                 for i in range(12)]
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            (p / "predictions").mkdir()
            client = httpx.Client(transport=httpx.MockTransport(endpoint))
            with patch("httpx.Client", return_value=client):
                run_vllm(items, p, "at", 9000)
            self.assertCountEqual(calls, [str(i) for i in range(12)])
            self.assertEqual(len(list((p / "predictions").glob("*.json"))), 12)
            self.assertEqual(json.loads((p / "predictions/0.json").read_bytes())["prediction"], "synthetic")


if __name__ == "__main__":
    unittest.main()
