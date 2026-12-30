import re
import subprocess
import sys
import unittest

from intracue.inputs import JOBS
from intracue.memory import ROOT


class CheckoutTests(unittest.TestCase):
    def test_documented_jobs(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        main = {job for job, spec in JOBS.items() if spec["model"] == "qwen3.6-27b"
                and spec["context"].endswith("/intracue")}
        table = re.findall(r"^\| [^|]+ \| `(\w+)` \|", readme, re.M)
        self.assertCountEqual(table, main)
        command = re.search(r"^\s*--jobs ([\w ]+)$", readme, re.M)
        self.assertIsNotNone(command)
        self.assertCountEqual(command[1].split(), main)
        self.assertIn("](contexts/)", readme)

    def test_local_document_links(self):
        guides = [*ROOT.glob("*.md"), *(ROOT / "docs").rglob("*.md"),
                  ROOT / "data/README.md", ROOT / "adapters/README.md"]
        for guide in guides:
            for ref in re.findall(r"\]\(([^()]+)\)", guide.read_text(encoding="utf-8")):
                name = ref.partition("#")[0]
                if not name or "://" in name:
                    continue
                target = (guide.parent / name).resolve()
                self.assertTrue(target.is_relative_to(ROOT) and target.exists(), (guide.name, ref))

    def test_optional_s2d_tools(self):
        for name in ("preview", "overlap", "check_luna"):
            with self.subTest(tool=name):
                proc = subprocess.run([sys.executable, "-B", "-m", f"tools.s2d.{name}", "--help"],
                                      cwd=ROOT, text=True, capture_output=True, timeout=30)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertIn("--help", proc.stdout)

    def test_queue_entrypoint(self):
        from frozen import command
        cmd = command(sys.executable, "s2d_main", ["prepare", "--job", "s2d_main", "--help"])
        self.assertEqual(cmd[2:4], ["-m", "intracue.frozen_entry"])
        proc = subprocess.run(cmd, cwd=ROOT, text=True, capture_output=True, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("--data", proc.stdout)
