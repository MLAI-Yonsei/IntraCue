import asyncio
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import AsyncMock, call, patch

from tools.s2d import check_luna
from optimization import state
from optimization.luna import transport


class IsolationTests(TestCase):
    def check_command(self, cmd):
        self.assertNotIn("--clearenv", cmd)
        self.assertEqual(cmd.count("--"), 1)
        split = cmd.index("--")
        self.assertEqual(cmd[split + 1], "/usr/bin/python3")
        for arg in ("--die-with-parent", "--new-session", "--unshare-all", "--chdir", "--ro-bind"):
            self.assertIn(arg, cmd[:split])
        self.assertNotIn("--share-net", cmd)
        env = {cmd[i + 1]: cmd[i + 2] for i in range(split) if cmd[i] == "--setenv"}
        self.assertNotIn("OPENAI_API_KEY", env)
        return env

    def test_retrieval_call(self):
        fake = SimpleNamespace(returncode=0, stdout='"sample"', stderr="")
        with patch("optimization.state.shutil.which", return_value="/usr/bin/bwrap"), \
             patch("optimization.state.Path.is_file", return_value=True), \
             patch("optimization.state.subprocess.run", return_value=fake) as run:
            self.assertEqual(state.sandbox(state.empty("python"), "query"), "sample")
        cmd, = run.call_args.args
        self.assertEqual(self.check_command(cmd), {"LANG": "C.UTF-8"})
        self.assertEqual(run.call_args.kwargs["env"], {})
        self.assertEqual(run.call_args.kwargs["input"], '"query"')
        self.assertNotIn("--bind", cmd)
        self.assertEqual(cmd[cmd.index("--") + 2:], ["-I", "-S", "-B", "-c", state.WORKER])

    def test_retrieval_stops_on_error(self):
        fake = SimpleNamespace(returncode=1, stdout="", stderr="denied")
        with patch("optimization.state.shutil.which", return_value="/usr/bin/bwrap"), \
             patch("optimization.state.Path.is_file", return_value=True), \
             patch("optimization.state.subprocess.run", return_value=fake) as run:
            with self.assertRaisesRegex(ValueError, "denied"):
                state.sandbox(state.empty("python"), "query")
            self.assertEqual(run.call_count, 1)

    def test_agent_commands(self):
        with TemporaryDirectory() as tmp, patch.object(transport, "find_tool", side_effect=lambda n: Path(n)):
            root = Path(tmp)
            for role in ("meta", "base"):
                for binary in (None, root / "codex"):
                    with self.subTest(role=role, live=bool(binary)):
                        cmd = transport.command(root/"work", role, "iter1_sub0", root, binary)
                        env = self.check_command(cmd)
                        self.assertEqual(env["INTRACUE_SANDBOX"], "isolated")
                        self.assertEqual(env["UV_OFFLINE"], "1")
                        self.assertEqual(cmd.count("--bind"), 1)
                        writable = cmd[cmd.index("--bind") + 2]
                        dest = Path("/work/iter1_sub0")
                        self.assertEqual(Path(writable), dest / transport.SKILL.parent if role == "meta" else dest)
                        readonly = [cmd[i+2] for i,v in enumerate(cmd) if v == "--ro-bind"]
                        if role == "meta":
                            self.assertIn("/work", readonly)
                        else:
                            for name in ("data", "utils", ".claude"):
                                self.assertIn(str(dest / name), readonly)
                        self.assertEqual(cmd[cmd.index("--")+5], "edit" if binary else "probe")

    def test_agent_launch_environment(self):
        fake = SimpleNamespace(returncode=0, communicate=AsyncMock(return_value=(b"", b"")))
        with TemporaryDirectory() as tmp, patch.object(asyncio, "create_subprocess_exec",
                new_callable=AsyncMock, return_value=fake) as start:
            asyncio.run(transport.launch(["bwrap", "--", "probe"], "", Path(tmp), 5))
            self.assertEqual(start.call_args.kwargs["env"], {})
            self.assertEqual(start.await_count, 1)

    def test_probe_checks_document(self):
        with patch.object(check_luna, "sandbox", side_effect=["", "read sample text"]) as run:
            check_luna.check_retrieval()
            state, query = run.call_args.args
            self.assertEqual(query, "read")
            self.assertEqual(state["documents"], {"sample.md": "sample text"})
            compile(state["retrieval"], "sample", "exec")
        with patch.object(check_luna, "sandbox", side_effect=["", ""]):
            with self.assertRaisesRegex(ValueError, "Unexpected retrieval"):
                check_luna.check_retrieval()

    def test_independent_diagnostics(self):
        with patch.object(check_luna, "check_retrieval", side_effect=ValueError("blocked")), \
             patch.object(check_luna, "check_role", side_effect=[RuntimeError("failed"), None]) as run, \
             redirect_stdout(StringIO()) as output:
            with self.assertRaisesRegex(ValueError, "retrieval, meta"):
                check_luna.check_sandboxes()
            self.assertEqual(run.call_args_list, [call("meta"), call("base")])
            self.assertIn("base PASS", output.getvalue())
            self.assertNotIn("relay and retrieval verified", output.getvalue())
