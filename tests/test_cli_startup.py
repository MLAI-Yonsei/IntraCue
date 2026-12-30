import asyncio
from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import AsyncMock, MagicMock, patch

from tools.s2d import check_luna
from optimization.luna import preflight, transport, worker


class StartupTests(TestCase):
    def test_home_mount_order(self):
        with TemporaryDirectory() as tmp, patch.object(transport, "find_tool", side_effect=Path):
            folder = Path(tmp)
            for role in ("meta", "base"):
                for exe in (None, folder/"codex"):
                    args = transport.command(folder/"work", role, "iter1_sub0", folder, exe)
                    home = args[args.index("CODEX_HOME")+1]
                    self.assertEqual(home, "/agent-home/codex")
                    self.assertEqual(args[args.index(home)-1], "--dir")
                    self.assertLess(args.index("/agent-home"), args.index(home))
                    self.assertLess(args.index(home), args.index("--"))

    def test_home_missing_then_created(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True):
            folder = Path(tmp)/"codex"
            os.environ["CODEX_HOME"] = str(folder)
            with self.assertRaisesRegex(RuntimeError, "CODEX_HOME"):
                worker.verify_home()
            folder.mkdir()
            worker.verify_home()
            self.assertFalse(list(folder.iterdir()))
            os.environ["OPENAI_API_KEY"] = self.id()
            with self.assertRaises(RuntimeError):
                worker.verify_home()

    def test_launch_and_relay_without_network(self):
        async def run(role):
            server = MagicMock()
            callback = None
            async def listen(handler, path):
                nonlocal callback
                callback = handler
                return server
            async def launch(args, prompt, temp, limit):
                self.assertEqual(args[-1], "edit")
                self.assertEqual(json.loads((temp/"catalog.json").read_text()), {"models": []})
                reader = asyncio.StreamReader()
                data = json.dumps(dict(model=transport.MODEL, stream=True, input=prompt)).encode()
                reader.feed_data(b"POST /v1/responses HTTP/1.1\r\nContent-Length: " +
                                 str(len(data)).encode() + b"\r\n\r\n" + data)
                reader.feed_eof()
                output = bytearray()
                writer = MagicMock()
                writer.drain = AsyncMock()
                writer.write = output.extend
                await callback(reader, writer)
                self.assertIn(b"LOCAL_PROBE_OK", output)
                self.assertIn(b"response.completed", output)
                (temp/"codex.jsonl").write_text('{"type":"turn.completed"}\n')
            with patch.object(asyncio, "start_unix_server", listen), \
                 patch.object(preflight, "launch", launch), \
                 patch.object(transport, "find_tool", side_effect=Path), \
                 patch.dict(os.environ, {}, clear=True), \
                 patch("httpx.AsyncHTTPTransport.handle_async_request", side_effect=AssertionError("Network")):
                await preflight.cli_probe(role, Path("codex"), {"models": []})
        for role in ("meta", "base"):
            asyncio.run(run(role))

    def test_missing_local_request(self):
        with patch.object(asyncio, "start_unix_server", AsyncMock(return_value=MagicMock())), \
             patch.object(transport, "find_tool", side_effect=Path), patch.object(preflight, "launch", AsyncMock()):
            with self.assertRaisesRegex(ValueError, "Local CLI request"):
                preflight.check_cli("meta", Path("codex"), {"models": []})

    def test_offline_checks_both_roles(self):
        with patch.object(check_luna, "check_role"), patch.object(check_luna, "check_retrieval"), \
             patch.object(check_luna, "check_cli") as probe, redirect_stdout(StringIO()) as output:
            check_luna.check_sandboxes(Path("cli"), {"models": []})
            self.assertEqual([c.args[0] for c in probe.call_args_list], ["meta", "base"])
            self.assertIn("meta CLI offline PASS", output.getvalue())
            self.assertIn("base CLI offline PASS", output.getvalue())

    def test_preflight_blocks_training_on_cli_error(self):
        with patch.object(preflight, "check_role"), \
             patch.object(preflight, "check_cli", side_effect=RuntimeError("CLI failed")):
            with self.assertRaisesRegex(RuntimeError, "CLI failed"):
                preflight.isolation_check(Path("codex"), {"models": []})
