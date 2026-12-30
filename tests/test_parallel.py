from pathlib import Path
import tempfile
import unittest

from intracue.inputs import JOBS, answer_scores, gemma_bound, grade, make_input, parse, payload, records
from intracue.memory import available, digest
from intracue.native import check_cases
from intracue.parallel import ACTIVE, unpack


class ParallelTests(unittest.TestCase):
    def test_catalog(self):
        self.assertEqual(sorted(j["context"] for j in JOBS.values()), available())
        self.assertEqual(len(ACTIVE), 7)

    def test_qa_inputs(self):
        row = dict(id="a", question="Who wrote this?", passages=[dict(title="R", text="[0] text")])
        seen = []
        def get(q):
            seen.append(q)
            return "Memory"
        jobs = ("hp_main", "hp_at", "hp_at_tt", "hp_at_lt")
        items = [make_input(job, get, row) for job in jobs]
        self.assertIn("Question\nWho wrote this?\n\nPassages\n[1] R\n[0] text", seen[0])
        self.assertEqual(seen, [seen[0]] * len(jobs))
        prefix, suffix = seen[0].split("\n\nSentence IDs")
        expected = prefix + "\n\nMemory\n\nSentence IDs" + suffix
        for job, item in zip(jobs, items, strict=True):
            self.assertEqual(item["messages"], [{"role": "user", "content": expected}])
            self.assertEqual(payload(job, item), payload("hp_main", items[0]))
        body = payload("hp_main", items[0])
        self.assertTrue(body["return_token_ids"])
        self.assertEqual(body["max_tokens"], 4096)

    def test_musique(self):
        q = "Question\nWho?\n\nPassages\n[1] evidence"
        item = make_input("mu", lambda s: "Rule" if s == "Who?" else "", dict(id="x", input=q))
        body = payload("mu", item)
        self.assertTrue(body["return_token_ids"])
        self.assertEqual(body["max_tokens"], 8192)
        self.assertTrue(body["messages"][0]["content"].startswith(q + "\n\nRule\n\n"))
        self.assertEqual(parse("mu", "Answer: x\nextra"), "")
        score = grade("mu", {"x": ["Mr B", "B"]}, [{"id": "x", "prediction": "B"}])
        self.assertEqual(score["em_pct"], 100)

    def test_grading(self):
        self.assertEqual(answer_scores("No", "no answer"), (0, 0))
        self.assertEqual(answer_scores("", ""), (1, 0))
        self.assertEqual(answer_scores("", "", True), (1, 1))
        self.assertAlmostEqual(answer_scores("blue cat", "the cat")[1], 2/3)
        self.assertEqual(parse("hp_main", "Answer: yes"), "yes")

    def test_gemma(self):
        self.assertEqual(gemma_bound("x"*17000 + "\n\n" + "y"*4000), "x"*17000)
        self.assertEqual(len(gemma_bound("x"*21000)), 20000)
        b = payload("s2d_gemma", dict(messages=[]))
        self.assertEqual(b["top_k"], 0)
        self.assertEqual(b["model"], "google/gemma-4-31B-it")
        self.assertEqual(payload("s2d_9b", dict(messages=[]))["model"], "qwen3.5-9b")

    def test_receipt(self):
        item = dict(messages=[], id="x", context_hash="z")
        body = payload("hp_main", item)
        result = dict(model=body["model"], choices=[dict(message=dict(content="Answer: x"),
                      finish_reason="stop", token_ids=[2])], prompt_token_ids=[1])
        self.assertEqual(unpack("hp_main", item, body, result)["prediction"], "x")
        del result["prompt_token_ids"]
        with self.assertRaises(ValueError):
            unpack("hp_main", item, body, result)

    def test_block_wrong_data(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "tmp.jsonl"
            p.write_text("{}")
            with self.assertRaises(ValueError):
                records(p, "musique", "split")

    def test_block_duplicate_ids(self):
        c = dict(id="x", draw=0, context="ctx", messages="x")
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            check_cases(JOBS["med_main"], [c, c])
