from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import unittest
from unittest.mock import patch

from intracue import collect
import evaluate
from intracue.inputs import JOBS


class RoutingTests(unittest.TestCase):
    def test_coverage(self):
        self.assertEqual(len(JOBS), 16)
        self.assertEqual(collect.EXTRA, {"s2d_tp2": "s2d_main"})
        with redirect_stdout(StringIO()) as buf:
            evaluate.main(["catalog"])
        self.assertEqual(len(buf.getvalue().splitlines()), 16)

    def test_native_inputs(self):
        with patch("intracue.native.main") as runner:
            evaluate.main(["prepare", "--job", "med_9b", "--data", "med.jsonl"])
            runner.assert_called_once_with(["prepare", "--job", "med_9b", "--split", "med.jsonl"])
        with patch("intracue.native.main") as runner:
            evaluate.main(["prepare", "--job", "wb_wrong", "--prompts", "p", "--items", "i"])
            runner.assert_called_once_with(["prepare", "--job", "wb_wrong", "--items", "i", "--prompts", "p"])

    def test_qa_input(self):
        with patch("intracue.parallel.main") as runner:
            evaluate.main(["prepare", "--job", "hp_main", "--data", "q", "--gold", "g"])
            runner.assert_called_once_with(["prepare", "--job", "hp_main", "--data", "q", "--gold", "g"])

    def test_reject_implicit_engine_change(self):
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            evaluate.main(["run", "--job", "s2d_main", "--data", "x", "--model", "m", "--adapter", "a", "--out", "new"])
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            evaluate.main(["prepare", "--job", "hp_at", "--data", "x"])

    def test_s2d_profiles(self):
        with patch("intracue.run.run") as runner:
            evaluate.main(["run", "--job", "s2d_main", "--data", "x", "--out", "new", "--port", "8123"])
            args = runner.call_args.args[0]
            self.assertEqual((args.variant, args.port), ("intracue", 8123))

    def test_separate_reports(self):
        from intracue.s2d import CFG
        cohort = dict(n=211, n_generated=212, excluded_id=CFG["primary"]["excluded_id"],
                      scored_ids_sha256=CFG["primary"]["ordered_ids_sha256"])
        v = dict(job="s2d_tp2", metrics=dict(job="s2d_tp2", engine="vllm", comparison_of="s2d_main", **cohort))
        h = dict(job="s2d_main", metrics=dict(variant="intracue", engine="vllm", **cohort))
        w = dict(job="wb_multi", metrics=dict(job="wb_multi", scoring_status="pending"))
        self.assertIn("s2d_main", collect.summarize([v])["no_result"])
        s = collect.summarize([v, h, w])
        self.assertEqual(s["comparisons"], ["s2d_tp2"])
        self.assertEqual(s["scored_unique"], ["s2d_main"])
        self.assertEqual(s["scoring_pending"], ["wb_multi"])
        self.assertEqual(collect.summarize([h,h])["scored_unique"], [])
        self.assertEqual(collect.summarize([h,h])["repeated"], ["s2d_main"])
        with self.assertRaises(ValueError):
            collect.summarize([dict(job="s2d_main", metrics=dict(variant="intracue",engine="transformers"))])

    def test_hotpotqa_summary_inputs(self):
        from intracue.parallel import CHECKS
        for job in ("hp_main", "hp_at", "hp_at_tt", "hp_at_lt"):
            with self.subTest(job=job):
                record = dict(job=job, metrics=dict(job=job), inputs=dict(CHECKS[job]))
                self.assertEqual(collect.summarize([record])["scored_unique"], [job])
                for field in ("ids_sha256", "gold_sha256", "messages_sha256", "context_sha256"):
                    changed = dict(record, inputs={**record["inputs"], field: "0" * 64})
                    with self.assertRaisesRegex(ValueError, "HotpotQA"):
                        collect.summarize([changed])

    def test_reject_stale_cohort_on_merge(self):
        for m in (dict(n=212), dict(n=211, n_generated=212, scored_ids_sha256="wrong")):
            with self.assertRaises(ValueError):
                collect.summarize([dict(job="s2d_at", metrics=dict(variant="at", **m))])

    def test_reject_bad_replicas(self):
        ports = ["--replica-ports", "8000", "8001", "8002", "8003"]
        for job, flags in (("s2d_at", ports), ("s2d_main", ports + ["--port", "8800"]),
                           ("s2d_main", ports[:-1] + ["8000"]), ("s2d_main", ports[:-1] + ["0"])):
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                evaluate.main(["run", "--job", job, "--data", "x", "--out", "new", *flags])
