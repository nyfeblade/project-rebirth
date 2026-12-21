from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import json
from qa import inventory
from genesis2.isolation import Refused
from genesis2 import evidence

ROOT = Path(__file__).parent / "examples"
BASE = "native/creation-claude.jsonl"
CHILD = "handoff/explicit-codex.jsonl"
OLD = "workers.jsonl"
ABORT = "retention/123-order-cells-choice.aborted"


class Inventory(TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(inventory, "ROOT", self.folder))

    def add(self, source, name=None):
        target = self.folder / (name or source)
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_bytes((ROOT / source).read_bytes())
        return target

    def test_positive(self):
        for name in [BASE, CHILD, OLD, ABORT]:
            self.add(name)
        with patch(
            "genesis2.transport.Docker.__init__", side_effect=AssertionError("offline")
        ):
            result = inventory.audit()
            second = inventory.audit(expect=result["root"])
        self.assertEqual(second, result)
        self.assertEqual(result["verified"], 3)
        self.assertEqual(result["rejected"], 1)
        self.assertEqual(result["linked"], 1)
        self.assertEqual(len(result["entries"]), 4)
        self.assertEqual(sum(v["files"] for v in result["clients"].values()), 2)
        by_name = {item["path"]: item for item in result["entries"]}
        self.assertEqual(by_name[CHILD]["parent"], by_name[BASE]["digest"])
        self.assertEqual(by_name[BASE]["calls"], 3)
        self.assertEqual(by_name[ABORT]["status"], "rejected")
        self.assertNotIn("raw", str(result))
        self.assertNotIn(str(self.folder), str(result))
        with self.assertRaises(Refused):
            inventory.audit(expect="0" * 64)
        self.add("qwen.jsonl")
        self.assertNotEqual(inventory.audit()["root"], result["root"])

    def test_broken(self):
        with self.assertRaises(Refused):
            inventory.audit()
        self.add(CHILD)
        with self.assertRaisesRegex(Refused, "parent"):
            inventory.audit()
        path = self.add(BASE)
        path.write_bytes(path.read_bytes() + b"\n")
        with self.assertRaises(Refused):
            inventory.audit()

    def test_unrecognized(self):
        other = self.add(BASE, "copy.aborted")
        with self.assertRaises(Refused):
            inventory.audit()
        other.unlink()
        self.add(BASE)
        other = self.add(BASE, "duplicate.jsonl")
        with self.assertRaises(Refused):
            inventory.audit()
        other.unlink()
        other.symlink_to(self.folder / BASE)
        with self.assertRaises(Refused):
            inventory.audit()
        other.unlink()
        self.add(OLD, "pretend.jsonl")
        with self.assertRaises(Refused):
            inventory.audit()

    def test_limits(self):
        self.add(BASE)
        for key in ("FILES", "SIZE", "TOTAL"):
            with (
                self.subTest(limit=key),
                patch.object(inventory, key, 0),
                self.assertRaises(Refused),
            ):
                inventory.audit()

    def test_cli(self):
        self.add(BASE)
        output = StringIO()
        with redirect_stdout(output):
            inventory.main(["--json"])
        data = json.loads(output.getvalue())
        self.assertEqual(
            data["entries"][0]["sha256"], evidence.digest((ROOT / BASE).read_bytes())
        )
        out = StringIO()
        with redirect_stdout(out):
            inventory.main(["--expect", data["root"]])
        self.assertIn(data["root"], out.getvalue())

    def test_hidden_names_and_aliases(self):
        log = self.add(BASE)
        for name in (".jsonl", ".aborted"):
            odd = self.folder / name
            odd.write_bytes(b"incomplete")
            with self.subTest(name=name), self.assertRaises(Refused):
                inventory.audit()
            odd.unlink()
        (self.folder / "other.txt").hardlink_to(log)
        with self.assertRaises(Refused):
            inventory.audit()
