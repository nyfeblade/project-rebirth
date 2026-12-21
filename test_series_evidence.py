"""Verify the public client rotation examples and observed development costs."""

import json
from pathlib import Path
import unittest

from genesis2 import series, interactive
from genesis2.evidence import opened, Reader

ROOT = Path(__file__).resolve().parent / "examples" / "series"


class Sample(unittest.TestCase):
    def test_customer_handoffs(self):
        for mode in ("explicit", "free"):
            with self.subTest(mode=mode):
                folder = ROOT / mode
                plan = json.loads((ROOT / f"{mode}.json").read_text())
                report = series.replay(folder)
                with opened(folder / series.INDEX) as stream:
                    self.assertEqual(Reader(stream).take()["plan"], plan)
                self.assertEqual(
                    report["clients"],
                    ["claude", "codex", "opencode", "pi", "stdio_demo", "wrapped_cli"],
                )
                self.assertEqual(report["model"], "qwen3:8b")
                self.assertEqual(report["prompt_version"], 3)
                self.assertEqual(report["seed"], 1551)
                self.assertEqual(report["max_calls"], 20)
                self.assertFalse(report["graded"])
                totals = report["totals"]
                self.assertEqual(
                    [
                        totals[k]
                        for k in (
                            "calls",
                            "commits",
                            "tokens",
                            "fuel",
                            "prior_calls",
                            "cross_session_calls",
                        )
                    ],
                    [10, 9, 6132, 1182, 7, 5]
                    if mode == "explicit"
                    else [8, 8, 4431, 80, 0, 0],
                )
                first = report["sessions"][0]
                for i, session in enumerate(plan["sessions"], 1):
                    rows = []
                    result = interactive.replay(series.location(folder, i), rows.append)
                    served = [r for r in rows if r["advanced"]]
                    self.assertEqual(len(served), len(session["tasks"]))
                    if i == 1:
                        served = served[1:]
                    for row in served:
                        target = session["tasks"][row["step"]]["input"][::-1]
                        self.assertEqual(row["receipt"]["output"], target)
                        if mode == "explicit":
                            self.assertEqual(row["program"], "(call 100)")
                            expected = "3" if i == 1 else first["digest"] + ":3"
                            self.assertEqual(
                                row["receipt"]["reused"][0]["authors"], [expected]
                            )
                    if mode == "free":
                        self.assertTrue(
                            all(
                                not r["receipt"]["touched"]
                                and not r["receipt"]["calls"]
                                for r in rows
                            )
                        )
                        self.assertFalse(any(result.worlds[0].cells))
