from contextlib import redirect_stdout
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from genesis2 import cli, stream
from genesis2.evidence import digest
from genesis2.isolation import Refused
from genesis2.transport import encode
from test_broker import LOCK, MODEL
from test_stream import Client
from test_stream_core import PLAN, SETUP, raw

SHEET = dict(version=1, plan=PLAN, outputs=[[5], [2], [10], [10]])


class ScoreStream(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.sheet = self.root / "answers"
        self.sheet.write_bytes(encode(SHEET))
        self.choice = self.record("jobs", [SETUP, "(out 1)"])
        self.manual = self.record(
            "control",
            ["(out 5)", "(out 2)", "(do (out 10) (out 10))", "(out 10)"],
            True,
        )
        self.docker = self.enterContext(
            patch.object(cli, "Docker", side_effect=AssertionError("offline only"))
        )

    def record(self, name, programs, manual=False, seed=85):
        path = self.root / name
        h = stream.header(LOCK, MODEL, PLAN, manual=manual, seed=seed)
        with patch.object(
            stream, "Broker", return_value=Client([raw(p) for p in programs])
        ):
            stream.run(path, None, h)
        return path

    def score(self, primary, other=None, *, human=False):
        out = io.StringIO()
        with (
            patch.object(stream, "Broker", side_effect=AssertionError("offline only")),
            redirect_stdout(out),
        ):
            cli.main(
                ([] if human else ["--json"])
                + ["score-stream", str(primary), str(self.sheet)]
                + ([] if other is None else ["--against", str(other)])
            )
        return out.getvalue() if human else json.loads(out.getvalue())

    def test_scoring(self):
        before = self.choice.read_bytes()
        data = self.score(self.choice)
        self.assertEqual(data["sheet_digest"], digest(encode(SHEET)))
        self.assertEqual(data["plan_digest"], digest(encode(PLAN)))
        self.assertIsNone(data["comparison"])
        run = data["runs"][0]
        self.assertEqual(run["mode"], "choice")
        self.assertEqual(run["digest"], stream.replay(self.choice).digest)
        totals = run["totals"]
        self.assertEqual(totals["requests"], 4)
        self.assertEqual(totals["correct"], 3)
        self.assertEqual(totals["automatic_correct"], 2)
        self.assertEqual(totals["calls"], 2)
        self.assertEqual(totals["tokens"], 96)
        self.assertEqual(totals["transactions"], 5)
        self.assertEqual(totals["failed"], 0)
        self.assertEqual(totals["wrong"], 1)
        self.assertEqual(totals["prior_calls"], 2)
        self.assertEqual([b["correct"] for b in run["blocks"]], [3, 0])
        self.assertEqual(
            [j["correct"] for j in run["requests"]], [True, True, True, False]
        )
        self.assertEqual(run["requests"][1]["handler"], 100)
        self.assertEqual(run["requests"][-1]["actual"], [1])
        self.assertEqual(self.choice.read_bytes(), before)

    def test_paired_and_extra_output(self):
        d = self.score(self.choice, self.manual)
        alt = self.score(self.manual, self.choice)
        self.assertEqual(alt["comparison"], d["comparison"])
        self.assertEqual(alt["runs"], d["runs"][::-1])
        self.assertFalse(alt["runs"][0]["requests"][2]["correct"])
        comp = d["comparison"]
        self.assertEqual(
            comp["paired"], dict(both=2, neither=0, choice_only=1, manual_only=1)
        )
        self.assertEqual(comp["manual_minus_choice"]["calls"], 2)
        self.assertEqual(comp["manual_minus_choice"]["tokens"], 96)
        self.assertEqual(comp["manual_minus_choice"]["transactions"], -1)
        text = self.score(self.manual, self.choice, human=True)
        self.assertIn("Manual minus choice", text)
        self.assertIn("3/4", text)
        self.assertIn("2 correct without inference", text)

    def test_failed_and_incorrect_automatic(self):
        bad = self.record("bad", ["(store 20 (out 5))", "(put 10 0)"])
        totals = self.score(bad)["runs"][0]["totals"]
        self.assertEqual(totals["automatic"], 2)
        self.assertEqual(totals["automatic_correct"], 0)
        self.assertEqual(totals["failed"], 1)
        self.assertEqual(totals["wrong"], 2)
        self.assertEqual(totals["correct"], 1)

    def test_require_matching_design(self):
        different = self.record("control2", ["(out 5)"] * 4, True, seed=91)
        for path in [different, self.choice]:
            with self.assertRaises(Refused):
                self.score(self.choice, path)
        for change in [
            dict(outputs=[[]] * 4),
            dict(version=1.0),
            dict(plan=PLAN | dict(name="else")),
        ]:
            self.sheet.write_bytes(encode(SHEET | change))
            with self.assertRaises(Refused):
                self.score(self.manual)

    def test_incomplete_or_wrong_type(self):
        self.manual.write_bytes(self.manual.read_bytes()[:-9])
        with self.assertRaises(Refused):
            self.score(self.choice, self.manual)
        path = (
            Path(__file__).resolve().parent
            / "examples"
            / "native"
            / "creation-claude.jsonl"
        )
        with self.assertRaises(Refused):
            self.score(path)

    def test_relinked_bad_footer(self):
        from genesis2.evidence import Writer

        other = self.root / "altered"
        events = [
            json.loads(row)["event"] for row in self.choice.read_bytes().splitlines()
        ]
        events[-2]["calls"] = 12
        with Writer(other) as writer:
            for event in events[:-1]:
                writer.put(event)
            writer.commit()
        with self.assertRaisesRegex(Refused, "stream end"):
            self.score(other)

    def test_documented_rubric(self):
        from genesis2 import stream_core

        examples = Path(__file__).resolve().parent / "examples" / "streams"
        plan = json.loads((examples / "service.json").read_text())
        answers = json.loads((examples / "service-answers.json").read_text())
        expected = stream_core.targets(plan, answers)
        self.assertEqual(
            expected,
            [
                [45],
                [105],
                [-14],
                [0],
                [-99],
                [16],
                [5, 3, 7],
                [4, 0, -5],
                [78, 66, 2],
                [6, 1, 3],
                [-14, 8, 17],
                [1, 5, -8],
            ],
        )
