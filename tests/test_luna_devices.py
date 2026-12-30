from contextlib import nullcontext, redirect_stderr, redirect_stdout
import io
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from tools.s2d import check_luna
from optimization.luna.devices import workspace_engine
import train


def simulated_torch(n, bf16=True):
    cuda = SimpleNamespace(device_count=lambda: n, device=lambda i: nullcontext(),
                           is_bf16_supported=lambda: bf16)
    return SimpleNamespace(cuda=cuda, set_num_threads=Mock())


def simulated_engine(n):
    params = [SimpleNamespace(device=f"cuda:{i}", numel=lambda: 11, element_size=lambda: 2)
              for i in range(n)]
    return SimpleNamespace(net=SimpleNamespace(parameters=lambda: iter(params)), info={})


class PlacementTests(TestCase):
    def test_single(self):
        with patch.dict(sys.modules, {"torch": simulated_torch(1)}), \
             patch("optimization.luna.devices.Engine", return_value=simulated_engine(1)) as load:
            result = workspace_engine("m", "a", "single")
            load.assert_called_once_with("s2d_main", "m", "a", device="single")
            self.assertTrue(result.workspace_records)
            self.assertEqual(result.info["parameter_bytes_by_device"], {"cuda:0": 22})

    def test_missing_or_wrong_device(self):
        for n, bf16, choice in [(0, True, "auto"), (2, True, "single"), (1, False, "auto")]:
            with self.subTest(n=n), patch.dict(sys.modules, {"torch": simulated_torch(n, bf16)}), \
                 patch("optimization.luna.devices.Engine") as load, self.assertRaises(ValueError):
                workspace_engine("m", "a", choice)
            load.assert_not_called()

    def test_dispatch(self):
        with TemporaryDirectory() as temp, patch.dict(sys.modules, {"torch": simulated_torch(2)}), \
             patch("optimization.luna.devices.Engine", return_value=simulated_engine(2)) as load, \
             patch("optimization.luna.transport.CodexRunner", return_value=SimpleNamespace(identity={}, binary=Path("bin"), catalog={"models": []})), \
             patch("optimization.luna.preflight.isolation_check") as isolation, \
             patch("train.verify_release"), patch("train.sandbox", return_value=""), \
             patch("train.train") as run, patch("train.evaluate") as evaluate:
            args = train.arguments(["smoke", "--job", "s2d_main", "--synthetic", "--luna",
                                    "--model", "m", "--adapter", "a", "--out", str(Path(temp)/"out"),
                                    "--luna-catalog", "c", "--luna-requests", "1",
                                    "--allow-paid-editor", "--device", "auto"])
            old = os.umask(0o077)
            try:
                train.execute(args)
            finally:
                os.umask(old)
            isolation.assert_called_once_with(Path("bin"), {"models": []})
            load.assert_called_once_with("s2d_main", Path("m"), Path("a"), device="auto")
            engine = run.call_args.args[3]
            self.assertIs(evaluate.call_args.args[2], engine)
            self.assertTrue(engine.workspace_records)
            self.assertEqual(engine.info["parameter_bytes_by_device"], {"cuda:0": 22, "cuda:1": 22})

    def test_offline_load(self):
        argv = ["tools.s2d.check_luna", "--device", "auto", "--model", "m", "--adapter", "a"]
        with patch.object(sys, "argv", argv), patch("tools.s2d.check_luna.verify_release"), \
             patch("optimization.luna.devices.workspace_engine", return_value=simulated_engine(2)) as load, \
             patch("optimization.luna.transport.CodexRunner") as runner, redirect_stdout(io.StringIO()) as text:
            check_luna.main()
            load.assert_called_once_with(Path("m"), Path("a"), "auto")
            runner.assert_not_called()
            self.assertIn('"generated": 0', text.getvalue())
            self.assertIn('"api_requests": 0', text.getvalue())

    def test_auto_without_billing_consent(self):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            train.arguments(["smoke", "--job", "s2d_main", "--synthetic", "--luna", "--model", "m",
                             "--adapter", "a", "--out", "o", "--luna-catalog", "c",
                             "--luna-requests", "1", "--device", "auto"])

    def test_other_jobs_keep_automatic_placement(self):
        args = train.arguments(["run", "--job", "hp_main", "--model", "m", "--out", "o", "--paths", "p"])
        self.assertEqual(args.device, "auto")
