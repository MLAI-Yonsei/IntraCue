import csv
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import prepare_data as data
from intracue.inputs import JOBS, SPLITS


class ExportTests(unittest.TestCase):
    def test_rosters(self):
        self.assertEqual(set(SPLITS), set(data.SOURCES))
        self.assertEqual(set(SPLITS), set(data.PATHS))
        for name, split in SPLITS.items():
            self.assertEqual(len(data.roster(name)), split["count"])
            source = data.SOURCES[name]
            if name.startswith("wb_"):
                job = next(cfg for cfg in JOBS.values() if cfg["dataset"] == name)
                self.assertEqual(source["benchmark_commit"], job["judge"]["benchmark_commit"])
                self.assertEqual(source["revision"], job["judge"]["dataset_revision"])
                self.assertEqual(set(data.roster(name)), set(job["seed_by_id"]))

    def test_order_and_coverage(self):
        rows = [{"id": item} for item in "abcd"]
        self.assertEqual(data.select(rows, ["c", "a"]), [rows[2], rows[0]])
        for sample in (rows[:1], rows + [rows[2]]):
            with self.assertRaises(ValueError):
                data.select(sample, ["a", "c"])

    def test_hotpotqa_separate_files(self):
        obj = dict(_id="sample", question="Where?", context=[["Title", ["One.", " Two."]]],
                   answer="Example", level="hard", type="bridge", supporting_facts=[["Title", 0]])
        result = data.hotpotqa([obj])
        prompt = json.loads(result["data"])
        self.assertEqual(set(prompt), {"id", "question", "passages"})
        self.assertEqual(prompt["passages"][0]["text"], "[0] One.\n[1]  Two.")
        self.assertEqual(json.loads(result["gold"])["answer"], "Example")
        with self.assertRaisesRegex(ValueError, "differs"):
            data.verify("hotpotqa", result)

    def test_medical_csv(self):
        row = {"Patient Note": "A\nB", "Question": "C", "Calculator Name": "X", "Row Number": "4",
               "Calculator ID": "9", "Ground Truth Answer": "3", "Note ID": "PMC-42-3",
               "Lower Limit": "2", "Upper Limit": "4", "Output Type": "value", "Category": "score"}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.csv"
            with path.open("w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=list(row))
                writer.writeheader()
                writer.writerow(row)
            with patch.object(data, "roster", return_value=["medcalc-v108-test-00004"]):
                example = json.loads(data.prepare("medcalc", path)["data"])
            self.assertEqual(example["group_id"], "pmc-42")
            self.assertEqual(example["input"], "Patient Note:\nA\nB\n\nQuestion:\nC")
            self.assertEqual(example["answer"], "3")

    def test_musique_support(self):
        item = dict(id="toy", answerable=True, question="Which?", answer="A", answer_aliases=["B"],
                    question_decomposition=[1, 2],
                    paragraphs=[dict(idx=i, title="Label", paragraph_text="Body", is_supporting=i != 2)
                                for i in (5, 2, 3)])
        row = data.musique(item)
        self.assertEqual(row["support_idxs"], [5, 3])
        self.assertEqual(row["hops"], 2)
        self.assertTrue(row["input"].startswith("Question\nWhich?\n\nPassages\n[5] Label\nBody"))
        with self.assertRaises(ValueError):
            data.musique(dict(item, answerable=False))

    def test_prompt_alignment(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bank.json"
            manifest = Path(tmp) / "reader.json"
            for family in ("wrong_intermediate", "model_multihop"):
                bank = [{"name": "b"}, {"name": "a"}] if family == "wrong_intermediate" else [{"id": "b"}, {"id": "a"}]
                path.write_text(json.dumps(dict(items=bank)))
                manifest.write_text(json.dumps(dict(items=[dict(family=family, id=k) for k in "ab"])))
                with patch.object(data, "roster", return_value=["a", "b"]):
                    files = data.prepare("wb_" + family, path, manifest)
                for content in files.values():
                    self.assertEqual([json.loads(line)["id"] for line in content.splitlines()], ["a", "b"])

    def test_no_write_on_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, dest = root / "dev.json", root / "inputs"
            source.write_text("[]")
            with self.assertRaises(ValueError):
                data.main(["--hotpotqa", str(source), "--out", str(dest)])
            self.assertFalse(dest.exists())
