"""Paired replication with the smaller model, same public operational contract."""

from pathlib import Path
from unittest import TestCase
from genesis2 import stream, stream_score, evidence
from genesis2.isolation import Refused

ROOT = Path(__file__).parent / "examples"
DIR = ROOT / "bare"


class Replication(TestCase):
    def test_same_protocol(self):
        for job in ("service", "approvals"):
            sheet = evidence.read_object(
                (DIR if job == "approvals" else ROOT / "streams")
                / (job + "-answers.json")
            )
            paths = []
            for label in ("choice", "manual"):
                stem = job + "-" + label + ".jsonl"
                large = DIR / stem
                small = DIR / "4b" / stem
                paths.append(small)
                orig = stream.replay(large).header
                other = stream.replay(small).header
                self.assertEqual(other["model"], "qwen3:4b")
                self.assertEqual(
                    other["digest"],
                    "359d7dd4bcdab3d86b87d73ac27966f4dbb9f5efdfcc75d34a8764a09474fae7",
                )
                self.assertEqual(
                    orig | {"model": other["model"], "digest": other["digest"]}, other
                )
            with self.assertRaisesRegex(Refused, "different plan"):
                stream_score.score(paths[0], sheet, DIR / paths[1].name)
            result = stream_score.score(paths[0], sheet, paths[1])
            self.assertIsNotNone(result["comparison"])

    def test_same_request_call_is_not_reuse(self):
        path = DIR / "4b" / "approvals-manual.jsonl"
        events = []
        result = stream.replay(path, events.append)
        helper = b"(set x0 (in 0))"
        self.assertEqual(bytes(result.worlds[0].cells[: len(helper)]), helper)
        self.assertEqual(sum(bool(n) for n in result.worlds[0].cells), len(helper))
        row = events[10]
        self.assertEqual(row["serial"], 11)
        self.assertEqual(row["receipt"]["output"], [632])
        self.assertEqual(len(row["receipt"]["calls"]), 1)
        self.assertFalse(any(item["receipt"]["reused"] for item in events))

    def test_4b_results(self):
        expected = {
            "service-choice": (0, 0, 12, 12, 6857, 0),
            "service-manual": (0, 0, 12, 12, 6285, 0),
            "approvals-choice": (1, 6, 25, 59, 34921, 21),
            "approvals-manual": (0, 10, 22, 62, 34264, 438),
        }
        for stem, want in expected.items():
            job = stem.split("-")[0]
            sheet = evidence.read_object(
                (DIR if job == "approvals" else ROOT / "streams")
                / (job + "-answers.json")
            )
            path = DIR / "4b" / (stem + ".jsonl")
            run = stream_score.score(path, sheet)["runs"][0]
            totals = run["totals"]
            observed = tuple(
                totals[key]
                for key in ("correct", "wrong", "failed", "calls", "tokens", "fuel")
            )
            self.assertEqual(observed, want)
            self.assertEqual(totals["automatic"], 0)
            if stem == "approvals-choice":
                rows = []
                result = stream.replay(path, rows.append)
                self.assertFalse(any(result.worlds[0].cells))
                self.assertFalse(any(r["receipt"]["touched"] for r in rows))
                self.assertEqual(
                    [r["serial"] for r in run["requests"] if r["correct"]], [13]
                )
                self.assertEqual(
                    [r["actual"] for r in run["requests"] if r["delivered"]], [[0]] * 7
                )

    def test_returning_without_emitting(self):
        rows = []
        stream.replay(DIR / "4b" / "approvals-manual.jsonl", rows.append)
        reference = rows[10]["receipt"]["calls"][0]["sha256"]
        serials = []
        for row in rows[11:]:
            for call in row["receipt"]["calls"]:
                serials.append(row["serial"])
                self.assertEqual(row["attempt"], 2)
                self.assertTrue(call["ok"])
                self.assertEqual(call["origin"], "inherited")
                self.assertEqual(call["sha256"], reference)
                self.assertFalse(call["terminator_written"])
                self.assertFalse(row["receipt"]["committed"])
                self.assertEqual(row["receipt"]["error"], "manual request needs output")
                self.assertEqual(row["receipt"]["output"], [])
        self.assertEqual(serials, [25, 26, 27, 28, 32])
        self.assertIn("Five later calls", (DIR / "README.md").read_text())
