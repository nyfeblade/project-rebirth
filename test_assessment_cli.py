from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from genesis2 import cli
from genesis2.evidence import write_object
from genesis2.isolation import Refused
from test_assessment import ROOT, REVERSE, INSTALL, sheet


class Command(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.folder / "sheet"
        self.docker = self.enterContext(
            patch.object(
                cli, "Docker", side_effect=AssertionError("not an offline check")
            )
        )

    def read(self, *args):
        text = StringIO()
        with redirect_stdout(text):
            cli.main(list(map(str, args)))
        return text.getvalue()

    def test_create_from_plan(self):
        plan = ROOT / "series" / "explicit.json"
        result = json.loads(self.read("--json", "rubric", plan, self.path, "--plan"))
        self.assertEqual(result["status"], "Created")
        self.assertEqual(result["assignments"], 8)
        self.assertEqual(self.path.stat().st_mode & 0o077, 0)
        before = self.path.read_bytes()
        with self.assertRaises(FileExistsError):
            self.read("rubric", INSTALL, self.path)
        self.assertEqual(before, self.path.read_bytes())
        with self.assertRaises(Refused):
            self.read("assess", INSTALL, self.path)
        rubric = sheet(INSTALL)
        self.path.write_text(json.dumps(rubric))
        current = self.path.read_bytes()
        data = json.loads(self.read("--json", "assess", INSTALL, self.path))
        self.assertEqual(data["status"], "Assessed")
        self.assertEqual(data["totals"]["matched"], 7)
        self.assertEqual(current, self.path.read_bytes())
        text = self.read("assess", INSTALL, self.path)
        self.assertIn("7/7", text)
        self.assertIn("blank", text)
        self.assertIn("unscored", text)
        self.assertIn("offline", text)
        self.assertNotIn("Execute the program", text)

    def test_create_from_queue(self):
        source = ROOT / "choice" / "reverse-free.json"
        text = self.read("rubric", source, self.path, "--queue")
        self.assertIn("3 assignments", text)
        with self.assertRaises(Refused):
            self.read(
                "rubric", source, self.folder / "new", "--queue", "--parent", REVERSE
            )
        result = sheet(REVERSE)
        self.path.write_text(json.dumps(result))
        text = self.read("assess", REVERSE, self.path)
        self.assertIn("mismatch", text)
        self.assertIn("earlier", text)
        self.assertIn("choice", text)
        self.assertIn("0/2", text)

    def test_files(self):
        write_object(self.path, sheet(REVERSE))
        link = self.folder / "link"
        link.symlink_to(self.path)
        with self.assertRaises((OSError, Refused)):
            self.read("assess", REVERSE, link)
        self.path.write_bytes(b" " * (2**21 + 1))
        with self.assertRaises(Refused):
            self.read("assess", REVERSE, self.path)
        self.path.write_bytes(b'{"version":1,"sessions":[],"version":1}')
        with self.assertRaises(Refused):
            self.read("assess", REVERSE, self.path)
        damaged = self.folder / "bad"
        damaged.write_bytes(REVERSE.read_bytes()[:-10])
        with self.assertRaises(Refused):
            self.read("rubric", damaged, self.folder / "out")
        self.assertFalse((self.folder / "out").exists())

    def test_no_fake_check_ratios(self):
        obj = sheet(REVERSE)
        write_object(self.path, obj)
        text = self.read("assess", REVERSE, self.path)
        self.assertNotIn("0/0", text)
        self.assertIn("No additional checks requested", text)
        obj["sessions"][0][0]["expect"] = dict(
            output=[], checks=[dict(input=[], output=[])]
        )
        self.path.write_text(json.dumps(obj))
        text = self.read("assess", REVERSE, self.path)
        self.assertNotIn("0/0", text)
        self.assertIn("checks skipped", text)
        self.assertIn("No additional checks executed", text)

    def test_attempts_and_output(self):
        write_object(self.path, sheet(REVERSE))
        text = self.read("assess", REVERSE, self.path)
        self.assertIn("Attempts", text)
        self.assertIn("Commits", text)
        job = next(line for line in text.splitlines() if line.startswith("1.2 "))
        self.assertEqual(job.split()[:6], ["1.2", "choice", "mismatch", "2", "2", "5"])
        self.assertIn("[-5, 4, 7]", job)
