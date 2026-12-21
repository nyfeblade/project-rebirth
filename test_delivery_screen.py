import json
import io
from contextlib import redirect_stdout
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from genesis2.isolation import Refused
from genesis2.evidence import Writer
from qa import delivery
from test_experiments import LOCK, Policy


class DeliveryScreen(unittest.TestCase):
    def test_conditions(self):
        rows = list(delivery.trials())
        self.assertEqual(len(rows), 24)
        for start in range(0, 24, 3):
            group = rows[start : start + 3]
            self.assertEqual(len({r[4] for r in group}), 1)
            self.assertEqual(len({r[2] for r in group}), 3)
            self.assertEqual({r[1] for r in group}, {0, 1, 2})
            for label, v, text, stage, seed in group:
                self.assertTrue(stage["checks"])
                self.assertIn(stage["objective"], text)
                self.assertNotIn("private", text)
                self.assertNotIn("checks", text)
                self.assertTrue(
                    text.endswith(str(stage["public"][-1]["expected"]).replace(" ", ""))
                )
                self.assertEqual("Worked" in text, v == 2)

    def test_verification(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "journal"
        with patch.object(delivery, "Broker", Policy), redirect_stdout(io.StringIO()):
            fp = delivery.run(path, None, LOCK)
        report = delivery.verify(path)
        self.assertEqual(report["digest"], fp)
        for variant in report["variants"]:
            self.assertEqual(variant["tokens"], 121 * 8)
            self.assertEqual(variant["passes"], 0)
            self.assertEqual(len(variant["cases"]), 8)
        rows = [json.loads(line)["event"] for line in path.read_text().splitlines()][
            :-1
        ]
        rows[1]["receipt"]["passed"] = True
        altered = path.with_suffix(".altered")
        with Writer(altered) as w:
            for row in rows:
                w.put(row)
            w.commit()
        with self.assertRaises(Refused):
            delivery.verify(altered)

    def test_reject_alternate_client(self):
        from genesis2.profiles import builtin

        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "journal"
        with (
            patch.object(delivery, "Broker", Policy),
            redirect_stdout(io.StringIO()),
            self.assertRaises(Refused),
        ):
            delivery.run(path, None, LOCK | dict(profile=builtin("codex")))
        self.assertFalse(path.exists())

    def test_vectors(self):
        jobs = dict(delivery.cases())
        self.assertTrue(
            any(case[0]["input"] == [] for case in jobs["remember"]["checks"])
        )
        self.assertTrue(
            any(case[0]["input"][0] == 0 for case in jobs["replace"]["checks"])
        )
        self.assertTrue(
            any(
                case[0]["input"][0] == case[1]["input"][0]
                for case in jobs["replace"]["checks"]
            )
        )
        self.assertTrue(any(len(case) > 3 for case in jobs["delay"]["checks"]))

    def test_counterexamples_and_traces(self):
        jobs = dict(delivery.cases())
        for label, source in [
            (
                "replace",
                "(store 100 (do (put (- 1 (get 500)) (in 1)) (put 500 (- 1 (get 500))) (out (get 0)) (out (get 1))))",
            ),
            (
                "remember",
                "(store 100 (do (if (get 400) (if (size) (put 401 (in 0)) 0) (put 401 (in 0))) (put 400 1) (out (get 401))))",
            ),
            (
                "delay",
                "(store 100 (do (out (get 501)) (if (< (get 500) 2) (put 501 (in 0)) 0) (put 500 (+ (get 500) 1))))",
            ),
        ]:
            with self.subTest(label=label):
                row = delivery._event(
                    label,
                    0,
                    "prompt",
                    jobs[label],
                    dict(raw=json.dumps(dict(program=source))),
                )
                self.assertTrue(row["receipt"]["locked"])
                self.assertFalse(row["receipt"]["passed"])
                self.assertEqual(
                    row["outputs"][0], [r["expected"] for r in jobs[label]["public"]]
                )
                self.assertEqual(len(row["outputs"]), len(jobs[label]["checks"]) + 1)

    def test_failure_classes(self):
        for raw, expected in [
            ("invalid", "envelope"),
            ('{"program":"(eq 1 2)"}', "syntax"),
            ('{"program":"(/ 1 0)"}', "runtime"),
        ]:
            row = delivery._event(
                "test", 0, "task", dict(delivery.cases())["replace"], dict(raw=raw)
            )
            self.assertEqual(row["failure"], expected)
