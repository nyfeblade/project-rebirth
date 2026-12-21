import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from test_broker import IMAGE, LOCK
from test_evidence import FakeClient


class CliV2(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.lock = self.root / "profile.json"
        self.lock.write_text(json.dumps(LOCK))

    def run_cli(self, *args, fail=False):
        r = subprocess.run(
            [sys.executable, "-m", "genesis2", *map(str, args)],
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode, 2 if fail else 0, r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        return r.stdout + r.stderr

    def test_help(self):
        out = self.run_cli("--help")
        for command in (
            "setup",
            "register",
            "doctor",
            "qualify",
            "benchmark",
            "verify",
        ):
            self.assertIn(command, out)

    def test_corruption(self):
        path = self.root / "error"
        path.write_text("{}\n")
        out = self.run_cli("--json", "verify", path, fail=True)
        self.assertFalse(json.loads(out)["ok"])

    def test_direct(self):
        from genesis2.cli import main

        with (
            patch("genesis2.cli.Docker"),
            patch("genesis2.cli.qualify", return_value={"kind": "fixture"}),
            patch("genesis2.cli.setup", return_value=IMAGE) as setup,
            patch("genesis2.cli.probe", return_value={"removed": True}),
        ):
            new = self.root / "new"
            with redirect_stdout(io.StringIO()):
                main(["setup", "claude", str(new)])
            self.assertEqual(json.loads(new.read_text()), LOCK)
            with self.assertRaises(FileExistsError):
                main(["setup", "claude", str(new)])
            setup.assert_called_once()

    def test_benchmark_offline(self):
        from genesis2.cli import main

        log = self.root / "log"
        with (
            patch("genesis2.cli.Docker"),
            patch("genesis2.benchmark.Broker", FakeClient),
            redirect_stdout(io.StringIO()),
        ):
            main(
                [
                    "benchmark",
                    str(self.lock),
                    str(log),
                    "--worlds",
                    "1",
                    "--generations",
                    "1",
                ]
            )
        self.assertIn("Verified", self.run_cli("verify", log))
        data = json.loads(self.run_cli("--json", "verify", log))
        self.assertTrue(data["ok"])
        self.assertEqual(data["client"], "claude")
        self.assertEqual(data["arms"]["inherit"]["passed"], 1)
        self.assertEqual(data["arms"]["train"]["attempts"], 1)
        self.assertIn("total(x)", self.run_cli("verify", log, "--inspect"))

    def test_invalid_credential_profile(self):
        self.lock.write_text(json.dumps(LOCK | dict(auth="sensitive-canary")))
        result = self.run_cli("--json", "qualify", self.lock, fail=True)
        self.assertNotIn("sensitive-canary", result)
        self.assertFalse(json.loads(result)["ok"])

    def test_qualification_rejects_bad_actions(self):
        from genesis2 import cli

        with patch.object(cli, "Broker") as mock:
            for raw in [
                '{"program":"bad","program":"(out (in 0))"}',
                '{"program":null}',
                '{"program":2}',
                "[]",
                "{}",
                "invalid",
                '{"program":"(out (in 0))","other":1}',
                '{"program":"(out 0)"}',
            ]:
                mock.return_value.ask.return_value = {"raw": raw}
                with self.subTest(raw=raw):
                    self.assertFalse(
                        cli.live(None, None, "qwen3:4b")["objective_passed"]
                    )
            mock.return_value.ask.return_value = {"raw": '{"program":"(out (in 0))"}'}
            self.assertTrue(cli.live(None, None, "qwen3:4b")["objective_passed"])

    def test_parser_json_and_untrusted_errors(self):
        for args in [
            ("inspect", "missing", "--world", "wrong"),
            ("inspect", "mcp"),
            ("verify", "missing", "--unrecognized"),
            ("invalid",),
        ]:
            out = self.run_cli("--json", *args, fail=True)
            self.assertFalse(json.loads(out)["ok"])
        for value in ["\x1b[2J", "\u202e", "\x07"]:
            out = self.run_cli("catalog", "--unknown" + value, fail=True)
            self.assertNotIn(value, out)

    def test_mcp_errors_never_use_stdout(self):
        r = subprocess.run(
            [sys.executable, "-m", "genesis2", "--json", "mcp", "--steps", "bad"],
            capture_output=True,
        )
        self.assertEqual(r.returncode, 2)
        self.assertFalse(r.stdout)
