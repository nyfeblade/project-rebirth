import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class Journey(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = Path(d.name) / "trial.jsonl"

    def cli(self, action, *flags, fail=False):
        r = subprocess.run(
            [
                sys.executable,
                str(Path(__file__).with_name("genesis.py")),
                action,
                str(self.path),
                *flags,
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode, 2 if fail else 0, r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        return r.stdout + r.stderr

    def test_journey(self):
        self.assertIn("SCRIPTED", self.cli("demo", "--select"))
        original = self.path.read_bytes()
        self.cli("demo", fail=True)
        self.assertEqual(original, self.path.read_bytes())
        self.assertIn("Verified", self.cli("verify"))
        out = self.cli("report", "--inspect")
        for s in [
            "total(x)",
            "paired",
            "6/6",
            "equipped",
            "train",
            "inherit",
            "seconds",
            "tokens",
            "fuel",
            "parents",
        ]:
            self.assertIn(s, out)

    def test_integrity(self):
        self.cli("demo")
        lines = self.path.read_bytes().splitlines(keepends=True)
        for data in [
            lines[:-1],
            lines + lines[-1:],
            lines[1:],
            [],
            [b"[]\n"],
            lines[:1] + lines[2:],
        ]:
            self.path.write_bytes(b"".join(data))
            self.cli("verify", fail=True)
        row = json.loads(lines[1])
        row["ok"] = False
        lines[1] = (json.dumps(row) + "\n").encode()
        self.path.write_bytes(b"".join(lines))
        self.cli("report", fail=True)

    def test_cap(self):
        self.assertIn("budget", self.cli("demo", "--budget", "1", fail=True))
        self.assertFalse(self.path.exists())
