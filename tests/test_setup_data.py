import io
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from intracue.memory import ROOT, sha
from tools import setup_data as setup


class SetupDataTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name) / "data"
        self.cache = Path(temp.name) / "cache"
        source = ROOT / "data"
        manifest = json.loads((source / "manifest.json").read_bytes())
        for name in ("manifest.json", *manifest["files"]):
            path = source / name
            self.assertEqual(path.resolve(), path)
            dest = self.data / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, dest, follow_symlinks=False)
        self.file = self.data / "s2d/validation.jsonl"
        self.original = self.file.read_bytes()

    def test_fixture_only_contains_registered_records(self):
        manifest = json.loads((self.data / "manifest.json").read_bytes())
        names = {str(p.relative_to(self.data)) for p in self.data.rglob("*") if p.is_file()}
        self.assertEqual(names, {"manifest.json", *manifest["files"]})

    def test_documented_command_and_unchanged_inputs(self):
        self.assertIn("python -B -m tools.setup_data", (ROOT / "README.md").read_text())
        with patch.object(setup, "urlopen") as network:
            setup.prepare(self.data, self.cache, False)
        network.assert_not_called()
        self.assertFalse(self.cache.exists())

    def test_missing_file_recovered_without_touching_others(self):
        self.file.unlink()
        keep = self.data / "s2d/train.jsonl"
        timestamp = keep.stat().st_mtime_ns
        with patch.object(setup, "urlopen", return_value=io.BytesIO(self.original)) as network:
            setup.prepare(self.data, self.cache, False)
        self.assertEqual(network.call_count, 1)
        self.assertIn("/env/symptom_diagnosis/data/val.jsonl", network.call_args.args[0])
        self.assertEqual(keep.stat().st_mtime_ns, timestamp)
        self.assertEqual(self.file.read_bytes(), self.original)
        self.file.unlink()
        with patch.object(setup, "urlopen") as network:
            setup.prepare(self.data, self.cache, True)
        network.assert_not_called()
        self.assertEqual(self.file.read_bytes(), self.original)

    def test_corrupted_download_not_published(self):
        self.file.unlink()
        with patch.object(setup, "urlopen", return_value=io.BytesIO(b"wrong")):
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                setup.prepare(self.data, self.cache, False)
        self.assertFalse(self.file.exists())
        self.assertFalse(list(self.cache.rglob("*.jsonl")))

    def test_invalid_or_linked_existing_data_is_preserved(self):
        self.file.write_bytes(b"local edits")
        with self.assertRaisesRegex(ValueError, "validation.jsonl"):
            setup.prepare(self.data, self.cache, False)
        self.assertEqual(self.file.read_bytes(), b"local edits")
        self.file.unlink()
        self.file.symlink_to(ROOT / "data/s2d/validation.jsonl")
        with self.assertRaisesRegex(ValueError, "validation.jsonl"):
            setup.prepare(self.data, self.cache, False)
        self.assertTrue(self.file.is_symlink())

    def test_missing_workspace_prompt_stops_before_network(self):
        self.file.unlink()
        (self.data / "wb_model_multihop/train_prompts.jsonl").unlink()
        with patch.object(setup, "urlopen") as network:
            with self.assertRaisesRegex(ValueError, "wb_model_multihop/train_prompts.jsonl"):
                setup.prepare(self.data, self.cache, False)
        network.assert_not_called()

    def test_offline_cache_miss(self):
        self.file.unlink()
        with patch.object(setup, "urlopen") as network:
            with self.assertRaisesRegex(ValueError, "offline"):
                setup.prepare(self.data, self.cache, True)
        network.assert_not_called()

    def test_export_id_order_checked_even_when_file_hash_matches(self):
        rows = self.file.read_bytes().splitlines()
        self.file.write_bytes(b"\n".join(rows[::-1]) + b"\n")
        spec = json.loads((self.data / "manifest.json").read_bytes())["files"]["s2d/validation.jsonl"]
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            setup.check_export(self.file.read_bytes(), spec, "validation.jsonl")
        spec = json.loads((self.data / "manifest.json").read_bytes())["files"]["medcalc/test.jsonl"]
        raw = (self.data / "medcalc/test.jsonl").read_bytes().splitlines()
        changed = b"\n".join(raw[::-1]) + b"\n"
        with self.assertRaisesRegex(ValueError, "order"):
            setup.check_export(changed, dict(spec, sha256=sha(changed)), "test.jsonl")

    def test_hotpot_fold_and_format(self):
        self.assertEqual(set(setup.hotpot_files("train")), set(setup.hotpot_files("validation")))
        self.assertTrue(all("/train-" in name for name in setup.hotpot_files("validation")))
        self.assertTrue(all("/validation-" in name for name in setup.hotpot_files("test")))
        row = dict(id="x", context={"title": ["Title"], "sentences": [["A.", " B."]]},
                   supporting_facts={"title": ["Title"], "sent_id": [1]})
        converted = setup.hotpot_row(row)
        self.assertEqual(converted["_id"], "x")
        self.assertEqual(converted["context"], [("Title", ["A.", " B."])])
        self.assertEqual(converted["supporting_facts"], [("Title", 1)])
