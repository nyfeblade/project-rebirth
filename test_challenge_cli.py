from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from contextlib import redirect_stdout
from io import StringIO
from tempfile import TemporaryDirectory
import json

from genesis2 import cli
from genesis2.isolation import Refused

ROOT = Path(__file__).parent / "examples"
LOG = ROOT / "streams/planning/once-first.jsonl"
SUITE = ROOT / "challenge/services.json"


class ChallengeCli(TestCase):
    def run_cli(self, *flags, human=False, log=LOG, plan=SUITE):
        out = StringIO()
        with (
            patch.object(cli, "Docker", side_effect=AssertionError("offline")),
            redirect_stdout(out),
        ):
            cli.main(
                ([] if human else ["--json"])
                + ["challenge", str(log), str(plan), *flags]
            )
        return out.getvalue() if human else json.loads(out.getvalue())

    def test_input(self):
        with self.assertRaises(Refused):
            self.run_cli()
        for flag in [
            "0:1",
            "001:1",
            "end:01",
            "-1:10",
            "1:4096",
            "1:-1",
            "01:002",
            "end:1.0",
            "2:1\n",
            "end:١",
            "END:5",
            "14001:1",
            "9" * 5000,
        ]:
            with self.subTest(flag=flag[:15]), self.assertRaises(Refused):
                self.run_cli("--tool", flag)
        with self.assertRaises(Refused):
            self.run_cli("--tool", "end:1", "--tool", "end:1")
        with self.assertRaises(Refused):
            self.run_cli("--tool", "end:1", "--world", "2")
        with self.assertRaises(Refused):
            self.run_cli("--tool", "3:100", "--parent", str(LOG))

    def test_fixture(self):
        flags = ["--tool", "1:100", "--tool", "7:100"]
        result = self.run_cli(*flags)
        self.assertEqual(result["executions"], 32)
        a, b = result["tools"]
        self.assertEqual(a["chained"]["correct"], 4)
        self.assertEqual(b["chained"]["correct"], 4)
        self.assertEqual(a["chained"]["wrong"], 4)
        self.assertEqual(b["chained"]["faulted"], 4)
        self.assertEqual(
            b["vs_first"], dict(both=0, neither=0, first_only=4, this_only=4)
        )
        self.assertEqual(a["origin"]["first_writer"], "1")
        self.assertEqual(b["origin"]["first_writer"], "7")
        text = self.run_cli(*flags, human=True)
        for mark in [
            "1:100",
            "7:100",
            "writer of first byte 1",
            "writer of first byte 7",
            "Chained",
            "Reset",
            "4/8",
            "products",
            "reversals",
            "32",
            "first only",
            result["digest"],
            result["suite_digest"],
        ]:
            self.assertIn(mark, text)

    def test_writer_label(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "evidence.html"
            self.run_cli("--tool", "1:100", "--html", str(path))
            self.assertTrue("writer of first byte " in path.read_text())

    def test_file(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "invalid"
            path.write_bytes(b" " * 262145)
            with self.assertRaises(Refused):
                self.run_cli("--tool", "1:10", plan=path)
            path.write_text('{"version":1,"version":1}')
            with self.assertRaises(Refused):
                self.run_cli("--tool", "1:10", plan=path)

    def test_actual_parent(self):
        child = ROOT / "handoff/explicit-codex.jsonl"
        source = ROOT / "native/creation-claude.jsonl"
        a = self.run_cli("--tool", "end:100", log=child)
        b = self.run_cli("--tool", "end:100", "--parent", str(source), log=child)
        self.assertEqual(a["ancestry"], "unconfirmed")
        self.assertEqual(b["ancestry"], "verified")
