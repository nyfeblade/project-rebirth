"""Each planner receives separate admission and evidence before any code decision."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from genesis2 import evidence, stream
from genesis2.isolation import Refused
from test_stream import Client, PLAN, SETUP, raw, LOCK, MODEL

BATCH = '{"strategy":"batch"}'
ONCE = '{"strategy":"once"}'


class Planner(Client):
    def ask(self, task, seed):
        return super().ask(task, seed) | dict(mode="strategy")


def planned(**flags):
    return stream.header(
        LOCK, MODEL, PLAN, **(dict(seed=13, manual=False, order="once-first") | flags)
    )


class Planning(TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.folder / "stream"
        self.code = Client([raw(SETUP), raw("(out (get 0))")])
        self.plan = Planner([BATCH, ONCE])
        self.factory = self.enterContext(patch.object(stream, "Broker"))
        self.factory.side_effect = lambda *args, **kw: (
            self.plan if kw.get("mode") == "strategy" else self.code
        )

    def contents(self):
        return [
            json.loads(line)["event"] for line in self.path.read_bytes().splitlines()
        ]

    def test_planning(self):
        given = planned()
        self.assertEqual(given["prompt_version"], 2)
        seen = []
        signature = stream.run(self.path, None, given, observe=seen.append)
        self.assertEqual([p[1] for p in self.plan.prompts], [17, 18])
        self.assertEqual([p[1] for p in self.code.prompts], [13, 16])
        self.assertEqual(
            sorted(k.kwargs["budget"] for k in self.factory.call_args_list), [2, 4]
        )
        self.assertNotIn("Install a program", self.plan.prompts[0][0])
        self.assertNotIn("[-3]", self.plan.prompts[0][0])
        self.assertNotIn("Return the previous balance", self.plan.prompts[0][0])
        self.assertIn("Install a program", self.code.prompts[0][0])
        self.assertIn("Answer this request directly", self.code.prompts[1][0])
        self.assertNotIn("Install a program", self.code.prompts[1][0])
        contents = self.contents()
        self.assertEqual(contents[-2]["calls"], 4)
        self.assertEqual([r["strategy"] for r in seen], ["batch"] * 3 + ["once"])
        self.assertEqual(
            [r["planning"] for r in seen], [contents[1], None, None, contents[5]]
        )
        trace = []
        replayed = []
        result = stream.replay(
            self.path, replayed.append, on_trace=lambda row, *_: trace.append(row)
        )
        self.assertEqual(result.digest, signature)
        self.assertEqual(trace, seen)
        self.assertEqual(replayed, seen)
        self.assertEqual(result.worlds[0].cells[0], 10)
        self.assertEqual(self.factory.call_count, 2)

    def test_bad_advice_is_charged_and_never_echoed(self):
        self.plan.programs = iter(['{"strategy":"injected text"}', ONCE])
        seen = []
        stream.run(self.path, None, planned(), observe=seen.append)
        self.assertEqual(seen[0]["strategy"], "invalid")
        self.assertEqual(seen[0]["route"], "install")
        self.assertNotIn("injected text", self.code.prompts[0][0])
        self.assertEqual(self.contents()[-2]["calls"], 4)
        stream.replay(self.path)

    def test_manual(self):
        self.code.programs = iter([raw("(out 1)")] * 4)
        seen = []
        stream.run(self.path, None, planned(manual=True), observe=seen.append)
        self.factory.assert_called_once()
        self.assertEqual([r["strategy"] for r in seen], ["manual"] * 4)
        self.assertTrue(all(r["planning"] is None for r in seen))
        self.assertEqual(self.contents()[-2]["calls"], 4)
        stream.replay(self.path)

    def test_reject_and_reserve(self):
        for flag in [dict(seed=2**31 - 5), dict(order="once"), dict(order=False)]:
            with self.assertRaises(Refused):
                planned(**flag)
        planned(seed=2**31 - 6)
        planned(seed=2**31 - 4, manual=True)
        for edits in [
            dict(prompt_version=1),
            dict(prompt_version=True),
            dict(config=dict(order=None, manual=False, seed=13)),
        ]:
            with self.assertRaises(Refused):
                stream.run(self.path, None, planned() | edits)
        self.factory.assert_not_called()
        self.assertFalse(self.path.exists())

    def test_rechain(self):
        stream.run(self.path, None, planned())
        rows = self.contents()[:-1]
        first = rows[1]["answer"]
        for n, edit in [
            (0, dict(config=planned(order="batch-first")["config"])),
            (0, dict(config=planned(manual=True)["config"])),
            (1, dict(block=True)),
            (1, dict(choice="once")),
            (1, dict(seed=13)),
            (1, dict(kind="unknown")),
            (1, dict(answer=first | dict(proof={}))),
            (1, dict(answer=first | dict(mode="machine"))),
            (1, dict(answer=first | dict(raw=ONCE), choice="once")),
            (2, dict(answer=first)),
            (3, dict(planning=rows[1])),
            (-1, dict(calls=2)),
            (1, None),
            (5, None),
        ]:
            other = self.folder / "bad"
            changed = deepcopy(rows)
            if edit is None:
                changed.pop(n)
            else:
                changed[n].update(edit)
            with evidence.Writer(other) as out:
                for r in changed:
                    out.put(r)
                out.commit()
            with self.subTest(n=n, edit=edit), self.assertRaises(Refused):
                stream.replay(other)
            other.unlink()

    def test_failure_charge(self):
        for planning in (True, False):
            self.code = Client([Refused("program stopped")])
            self.plan = Planner([Refused("planning stopped") if planning else BATCH])
            with self.assertRaisesRegex(Refused, "stopped"):
                stream.run(self.path, None, planned())
            events = self.contents()
            fail = events[-2]
            self.assertEqual(fail["attempts"], 1 if planning else 2)
            self.assertEqual(
                fail["unconfirmed"], (self.plan if planning else self.code).last_usage
            )
            self.assertEqual(fail["mode"], "strategy" if planning else "machine")
            if not planning:
                self.assertEqual(events[1]["kind"], "strategy")
            with self.assertRaises(Refused):
                stream.replay(self.path)
            self.path.unlink()

    def test_mutation_and_nonbinding(self):
        self.plan = Planner([ONCE, BATCH])
        self.code = Client([raw(SETUP), raw("(out 1)")])
        stream.run(self.path, None, planned(), observe=lambda row: row.clear())
        events = []
        result = stream.replay(
            self.path, events.append, on_trace=lambda row, *args: row.clear()
        )
        self.assertEqual(events[0]["route"], "install")
        self.assertEqual(events[-1]["route"], "direct")
        self.assertEqual(result.worlds[0].cells[0], 10)

    def test_charge_and_pair(self):
        from genesis2 import reports, offline, timeline, stream_score

        stream.run(self.path, None, planned())
        report = reports.summarize(self.path)
        self.assertEqual(report["calls"], 4)
        self.assertAlmostEqual(report["elapsed"], 0.8)
        self.assertEqual(report["arms"]["open"]["tokens"], 192)
        self.assertEqual(report["arms"]["open"]["input_tokens"], 148)
        self.assertEqual(report["arms"]["open"]["output_tokens"], 44)
        self.assertEqual(report["stream"]["planning_calls"], 2)
        self.assertEqual(report["stream"]["planning_tokens"], 96)
        self.assertEqual(report["stream"]["code_calls"], 2)
        self.assertEqual(
            {k: report["stream"]["plans_" + k] for k in ("once", "batch", "invalid")},
            dict(batch=1, once=1, invalid=0),
        )
        info = offline.inspect(self.path)["details"]
        self.assertEqual([r["tokens"] for r in info], [96, 0, 0, 96])
        self.assertEqual(info[0]["planning"]["seed"], 17)
        self.assertEqual(info[1]["strategy"], "batch")
        self.assertIsNone(info[1]["planning"])
        page = timeline.collect(self.path)
        self.assertEqual([r["input_tokens"] for r in page["events"]], [74, 0, 0, 74])
        self.assertEqual([r["output_tokens"] for r in page["events"]], [22, 0, 0, 22])
        self.code = Client([raw("(out 1)")] * 4)
        other = self.folder / "manual"
        stream.run(other, None, planned(manual=True))
        sheet = dict(version=1, plan=PLAN, outputs=[[5], [2], [10], [10]])
        result = stream_score.score(self.path, sheet, other)
        self.assertEqual(result["comparison"]["manual_minus_choice"]["calls"], 0)
        self.assertEqual(result["comparison"]["manual_minus_choice"]["tokens"], 0)
        left, right = result["runs"]
        self.assertEqual(left["order"], "once-first")
        self.assertEqual(left["totals"]["planning_calls"], 2)
        self.assertEqual(left["totals"]["planning_tokens"], 96)
        self.assertEqual(left["totals"]["calls"], 4)
        self.assertEqual(left["totals"]["automatic_correct"], 2)
        self.assertEqual(left["blocks"][0]["calls"], 2)
        self.assertEqual(left["requests"][0]["calls"], 2)
        self.assertEqual(left["requests"][1]["calls"], 0)
        self.assertEqual(left["requests"][1]["strategy"], "batch")
        self.assertEqual(right["totals"]["planning_calls"], 0)
        self.assertEqual(right["totals"]["calls"], 4)
        self.code = Client([raw("(out 1)")] * 4)
        mismatch = self.folder / "wrong"
        stream.run(mismatch, None, planned(manual=True, order="batch-first"))
        with self.assertRaises(Refused):
            stream_score.score(self.path, sheet, mismatch)
