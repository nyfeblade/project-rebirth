from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from genesis2.isolation import Refused
from qa import reference
from test_experiments import Policy, LOCK


class ReferenceStudy(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "study"

    def test_balanced_schedule(self):
        rows = list(reference.trials())
        self.assertEqual(len(rows), 36)
        for j in range(0, len(rows), 4):
            quartet = rows[j : j + 4]
            self.assertEqual({r[1] for r in quartet}, set(range(4)))
            self.assertEqual(len({r[0] for r in quartet}), 1)
            self.assertEqual(len({r[4] for r in quartet}), 1)
            for label, index, prompt, case, seed in quartet:
                self.assertNotIn("holdout", label)
                self.assertNotIn("checks", prompt)
                self.assertEqual(index in (1, 3), "(out 19)" in prompt)
                self.assertEqual(index in (2, 3), "Memory example" in prompt)

    def test_replay(self):
        with patch.object(reference, "Broker", Policy):
            digest = reference.run(self.path, None, LOCK)
        result = reference.verify(self.path)
        self.assertEqual(result["digest"], digest)
        for group in result["variants"]:
            self.assertEqual(group["attempts"], 9)
            self.assertEqual(group["tokens"], 121 * 9)
        self.path.write_bytes(self.path.read_bytes()[:-2])
        with self.assertRaises(Refused):
            reference.verify(self.path)

    def test_real(self):
        root = Path(__file__).resolve().parent
        s = reference.verify(root / "examples" / "development" / "reference.jsonl")
        self.assertEqual([x["passes"] for x in s["variants"]], [4, 8, 7, 8])
        self.assertEqual([x["tokens"] for x in s["variants"]], [4037, 4423, 4672, 5044])
