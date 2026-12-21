from pathlib import Path
import unittest
from qa import confirmation
from genesis2.isolation import Refused
from genesis2.evidence import Writer
import json, tempfile

BASE = Path(__file__).resolve().parent / "examples" / "development" / "confirmation"


class Followup(unittest.TestCase):
    def test_paired(self):
        rows = confirmation.verify(BASE)
        self.assertEqual(len(rows), 4)
        self.assertEqual(sum(row["calls"] for row in rows), 70)
        self.assertEqual([r["training"] for r in rows], [0, 1, 1, 0])
        self.assertEqual([r["tokens"] for r in rows], [14268, 12597, 11876, 14235])
        self.assertFalse(any(r["occupied"] for r in rows))

    def test_variant_and_damaged_data(self):
        path = BASE / "H1-confirm-106-0.jsonl"
        with self.assertRaises(Refused):
            confirmation.check(path, 209, 0)
        with self.assertRaises(Refused):
            confirmation.check(path, 106, 1)
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp) / "new"
            seq = [
                json.loads(line)["event"] for line in path.read_bytes().splitlines()
            ][:-1]
            seq[-1]["receipt"]["passed"] = True
            with Writer(dst) as f:
                for item in seq:
                    f.put(item)
                f.commit()
            with self.assertRaises(Refused):
                confirmation.check(dst, 106, 0)
