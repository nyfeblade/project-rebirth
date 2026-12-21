from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import json
from genesis2 import stream, reports, offline, timeline, stream_score
from genesis2.isolation import Refused
from test_stream_repairs import (
    PLAN,
    FIRST,
    BAD,
    LAST,
    header,
    raw,
    Client,
    Planner,
    BATCH,
)

SHEET = dict(version=1, plan=PLAN, outputs=[[2], [7], [8]])


class Metered(Client):
    def ask(self, task, seed):
        reply = super().ask(task, seed)
        return reply | dict(
            input=100 * self.requests,
            output=10 * self.requests,
            seconds=0.125 * self.requests,
            elapsed=0.25 * self.requests,
        )


class Cost(TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.folder / "new"
        self.code = Metered([raw(FIRST), raw(BAD), "SECRET", raw(LAST)])
        self.planner = Planner([BATCH])
        self.factory = self.enterContext(patch.object(stream, "Broker"))
        self.factory.side_effect = lambda *a, **k: (
            self.planner if k.get("mode") == "strategy" else self.code
        )
        stream.run(self.path, None, header(order="once-first"))

    def test_charge(self):
        report = reports.summarize(self.path)
        self.assertEqual(report["calls"], 5)
        self.assertAlmostEqual(report["elapsed"], 2.7)
        arm = report["arms"]["open"]
        self.assertEqual(arm["tasks"], 3)
        self.assertEqual(arm["commits"], 3)
        self.assertEqual(arm["tokens"], 1148)
        self.assertAlmostEqual(arm["model_seconds"], 1.25)
        jobs = report["stream"]
        self.assertEqual(jobs["code_calls"], 4)
        self.assertEqual(jobs["repair_calls"], 2)
        self.assertEqual(jobs["repair_tokens"], 770)
        self.assertEqual(jobs["repaired"], 1)
        self.assertEqual(jobs["retried"], 1)
        self.assertEqual(jobs["interruptions"], 1)
        self.assertEqual(jobs["recoveries"], 1)
        self.assertEqual(jobs["transactions"], 9)
        self.assertEqual(jobs["discarded_transactions"], 4)
        self.assertEqual(jobs["planning_calls"], 1)

    def test_inspect(self):
        info = offline.inspect(self.path)
        row = info["details"][1]
        self.assertEqual(row["tokens"], 990)
        self.assertEqual(row["seconds"], 1.125)
        self.assertEqual(row["drafts"][1]["seed"], 19)
        self.assertEqual(row["drafts"][1]["raw"], "SECRET")
        self.assertEqual(row["drafts"][1]["tokens"], 330)
        page = timeline.collect(self.path)
        event = page["events"][1]
        self.assertEqual(event["input_tokens"], 900)
        self.assertEqual(event["output_tokens"], 90)
        self.assertNotIn("SECRET", json.dumps(page))
        self.assertEqual(event["drafts"][1]["program"], "")
        self.assertEqual(event["drafts"][0]["program"], BAD)

    def test_score(self):
        run = stream_score.score(self.path, SHEET, explain=True)["runs"][0]
        self.assertNotIn("SECRET", json.dumps(run))
        self.assertEqual(run["repairs"], 2)
        self.assertEqual(run["totals"]["correct"], 3)
        self.assertEqual(run["totals"]["repaired_correct"], 1)
        self.assertEqual(run["blocks"][0]["repair_tokens"], 770)
        self.assertEqual(run["blocks"][0]["calls"], 5)
        self.assertEqual(run["totals"]["tokens"], 1148)
        self.assertAlmostEqual(run["totals"]["elapsed"], 2.7)
        row = run["requests"][1]
        self.assertEqual(row["calls"], 3)
        self.assertEqual(row["repair_calls"], 2)
        self.assertEqual(row["seed"], 20)
        self.assertEqual(row["drafts"][0]["program"], BAD)
        self.assertEqual(row["drafts"][1]["program"], "")
        self.assertEqual(row["trace"]["program"], LAST)
        other = self.folder / "other"
        self.code = Client([raw("(out 1)")] * 3)
        stream.run(other, None, header(order="once-first", manual=True, repairs=1))
        with self.assertRaises(Refused):
            stream_score.score(self.path, SHEET, other)

    def test_repair_is_not_correctness(self):
        other = self.folder / "wrong"
        self.code = Client(
            [
                raw("(in 7)"),
                raw("(out 5)"),
                raw("(in 6)"),
                raw("(in 9)"),
                raw("(out 8)"),
            ]
        )
        stream.run(other, None, header(manual=True, repairs=1))
        score = stream_score.score(other, SHEET)["runs"][0]["totals"]
        self.assertEqual(score["retried"], 2)
        self.assertEqual(score["repaired"], 1)
        self.assertEqual(score["repaired_correct"], 0)
        self.assertEqual(score["correct"], 1)
        self.assertEqual(score["failed"], 1)
        self.assertEqual(score["wrong"], 1)

    def test_exhausted_final_privacy(self):
        path = self.folder / "canary"
        self.code = Client(
            [
                "INVALID_DRAFT",
                "INVALID_FINAL",
                raw("(BAD_DRAFT"),
                raw("(BAD_FINAL"),
                raw("(/ 1 0)"),
                raw("(out 8)"),
            ]
        )
        stream.run(path, None, header(manual=True, repairs=1))
        timeline_page = timeline.collect(path)
        score = stream_score.score(path, SHEET, explain=True)
        raw_data = json.dumps(offline.inspect(path))
        for marker in ["INVALID_DRAFT", "INVALID_FINAL", "BAD_DRAFT", "BAD_FINAL"]:
            self.assertNotIn(marker, json.dumps(timeline_page))
            self.assertNotIn(marker, json.dumps(score))
            self.assertIn(marker, raw_data)
        self.assertEqual(timeline_page["events"][2]["program"], "(out 8)")
        self.assertIsNone(timeline_page["events"][0]["raw"])

    def test_final_errors_are_not_discarded_errors(self):
        score = stream_score.score(self.path, SHEET, explain=True)
        action = score["runs"][0]["requests"][1]
        self.assertEqual(action["trace"]["errors"], [])
        self.assertEqual(
            action["trace"]["interruption_error"], "input index out of range"
        )
        self.assertEqual(action["drafts"][0]["error"], "input index out of range")
        self.assertEqual(action["drafts"][1]["error"], "invalid wire JSON")
