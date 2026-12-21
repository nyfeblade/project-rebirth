"""Can a retained tool actually work on fresh customer scenarios?"""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from genesis2 import challenge, stream
from genesis2.isolation import Refused
from test_stream import LOCK, MODEL, Client, raw


def step(inputs, outputs):
    return dict(input=inputs, output=outputs)


def suite(*steps):
    return dict(
        version=1, name="bills", scenarios=[dict(name="daily", steps=list(steps))]
    )


LEDGER = "(do (put 70 (+ (get 70) (in 0))) (out (get 70)))"
RESET = "(out (in 0))"
SERIES = suite(step([2], [2]), step([3], [5]), step([-2], [3]))


class Challenge(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.log = self.root / "experiment"
        self.record(f"(store 100 {LEDGER})", f"(store 100 {RESET})")

    def record(self, *programs):
        plan = dict(
            name="demo",
            version=1,
            blocks=[dict(goal="Work.", inputs=[[] for _ in programs])],
        )
        client = Client([raw(f"(do {p} (out 0))") for p in programs])
        meta = stream.header(LOCK, MODEL, plan, manual=True, seed=54)
        with patch.object(stream, "Broker", return_value=client):
            return stream.run(self.log, None, meta)

    def test_histories(self):
        before = self.log.read_bytes()
        original = deepcopy(SERIES)
        with patch.object(stream, "Broker", side_effect=AssertionError("offline")):
            result = challenge.assess(
                self.log, original, [(1, 100), (2, 100), (None, 200)]
            )
        self.assertEqual(self.log.read_bytes(), before)
        self.assertEqual(original, SERIES)
        self.assertEqual(result["digest"], stream.replay(self.log).digest)
        self.assertEqual(result["world"], 1)
        self.assertEqual(result["ancestry"], "root")
        self.assertEqual(result["executions"], 18)
        a, b, c = result["tools"]
        self.assertEqual(a["at"], 1)
        self.assertEqual(a["entry"], 100)
        self.assertEqual(a["origin"]["first_writer"], "1")
        self.assertEqual(a["origin"]["author_count"], 1)
        self.assertEqual(b["origin"]["first_writer"], "2")
        self.assertNotEqual(a["origin"]["sha256"], b["origin"]["sha256"])
        self.assertNotEqual(a["snapshot"], b["snapshot"])
        self.assertEqual(b["snapshot"], c["snapshot"])
        self.assertNotIn("(put", str(result))
        self.assertEqual(a["chained"]["correct"], 3)
        self.assertEqual(a["chained"]["complete"], 1)
        self.assertEqual(a["chained"]["writes"], 3)
        self.assertEqual(a["reset"]["correct"], 1)
        self.assertEqual(a["reset"]["wrong"], 2)
        self.assertEqual(
            a["paired"], dict(both=1, neither=0, chained_only=2, reset_only=0)
        )
        self.assertEqual(b["chained"]["correct"], 1)
        self.assertEqual(
            b["vs_first"], dict(both=1, neither=0, first_only=2, this_only=0)
        )
        self.assertEqual(c["chained"]["faulted"], 3)
        self.assertEqual(c["chained"]["wrong"], 0)
        self.assertIsNone(c["origin"]["sha256"])
        self.assertIsNone(c["origin"]["first_writer"])
        self.assertFalse(c["scenarios"][0]["steps"][0]["reset"]["ok"])

    def test_rollback_and_isolation(self):
        # A failed read shouldn't lose a previous edit. An incorrect result still writes.
        case = suite(step([5], [8]), step([], []), step([7], [12]))
        case["scenarios"].append(dict(name="new_day", steps=[step([6], [6])]))
        item = challenge.assess(self.log, case, [(1, 100)])["tools"][0]
        self.assertEqual(item["chained"]["faulted"], 1)
        self.assertEqual(item["chained"]["correct"], 2)
        self.assertEqual(item["chained"]["wrong"], 1)
        self.assertEqual(item["chained"]["complete"], 1)
        cases = item["scenarios"]
        self.assertEqual(cases[0]["steps"][-1]["chained"]["actual"], [12])
        self.assertEqual(cases[0]["steps"][-1]["reset"]["actual"], [7])
        self.assertEqual(cases[1]["steps"][0]["chained"]["actual"], [6])

    def test_rewrite_and_fault(self):
        self.log.unlink()
        self.record("(store 10 (do (store 10 (out 99)) (out (in 0))))")
        case = suite(step([], []), step([7], [7]), step([3], [99]))
        item = challenge.assess(self.log, case, [(None, 10)])["tools"][0]
        first, second, third = item["scenarios"][0]["steps"]
        self.assertFalse(first["chained"]["ok"])
        self.assertFalse(first["chained"]["correct"])
        self.assertEqual(first["chained"]["changed"], 0)
        self.assertGreater(first["chained"]["writes"], 0)
        self.assertGreater(second["chained"]["changed"], 0)
        self.assertEqual(third["chained"]["actual"], [99])
        self.assertEqual(third["reset"]["actual"], [3])
        self.assertNotEqual(third["chained"]["sha256"], item["origin"]["sha256"])
        self.assertEqual(item["origin"]["sha256"], third["reset"]["sha256"])

    def test_retention_and_full_verification(self):
        with self.assertRaises(Refused):
            challenge.assess(self.log, SERIES, [(1, 100), (3, 100)])
        with self.assertRaises(Refused):
            challenge.assess(self.log, SERIES, [(1, 100)], world=2)
        self.log.write_bytes(self.log.read_bytes()[:-24])
        with patch.object(
            challenge, "execute", side_effect=AssertionError("test leaked before end")
        ):
            with self.assertRaises(Refused):
                challenge.assess(self.log, SERIES, [(1, 100)])

    def test_selector_strict(self):
        for tools in (
            [],
            [None],
            [(True, 10)],
            [(1, False)],
            [(1, -1)],
            [(0, 20)],
            [(1, 4096)],
            [(None, 1)] * 2,
            [(None, k) for k in range(5)],
            [(None, 10.0)],
            [(1, 2, 3)],
            [[1, 2]],
        ):
            with self.subTest(tools=tools), self.assertRaises(Refused):
                challenge.assess(self.log, SERIES, tools)
        for world in (True, 0, -1, 1.0):
            with self.assertRaises(Refused):
                challenge.assess(self.log, SERIES, [(None, 1)], world=world)

    def test_exact_shape(self):
        one = SERIES["scenarios"][0]
        for bad in [
            None,
            [],
            {},
            SERIES | dict(version=True),
            SERIES | dict(name="../"),
            SERIES | dict(extra=1),
            SERIES | dict(scenarios=[]),
            SERIES | dict(scenarios=[one, one]),
            SERIES | dict(scenarios=[one | dict(more=1)]),
            suite(),
            suite({}),
            suite(step([], []) | dict(check=True)),
            suite(step([True], [])),
            suite(step([0] * 33, [])),
            suite(step([], [-(2**31) - 1])),
            suite(step([], [2**31])),
            suite(step([], [1] * 257)),
            suite(*([step([], [])] * 33)),
            SERIES
            | dict(
                scenarios=[
                    dict(name=f"name{i}", steps=[step([], [])] * 32) for i in range(5)
                ]
            ),
            SERIES
            | dict(
                scenarios=[
                    dict(name=f"name{i}", steps=[step([], [-(2**31)] * 256)] * 32)
                    for i in range(4)
                ]
            ),
        ]:
            with self.assertRaises(Refused):
                challenge.assess(self.log, bad, [(1, 100)])

    def test_anchor_and_mixed_writers(self):
        self.log.unlink()
        self.record("(store 100 (out 1))", "(put 105 50)")
        a, b = challenge.assess(self.log, suite(step([], [2])), [(1, 100), (2, 100)])[
            "tools"
        ]
        self.assertEqual(a["chained"]["wrong"], 1)
        self.assertEqual(b["chained"]["correct"], 1)
        self.assertEqual(b["origin"]["first_writer"], "1")
        self.assertEqual(b["origin"]["author_count"], 2)
        self.assertEqual(b["vs_first"]["this_only"], 1)

    def test_sorted_writer_is_not_first_byte_writer(self):
        from genesis2 import report

        self.log.unlink()
        self.record("(store 100 (out 1))", "(put 100 40)", "(call 100)")
        rows = []
        stream.replay(self.log, rows.append)
        invoked = rows[-1]["receipt"]["reused"][0]
        self.assertEqual(invoked["author_count"], 2)
        self.assertEqual(invoked["authors"], ["1"])
        origin = challenge.assess(self.log, suite(step([], [1])), [(None, 100)])[
            "tools"
        ][0]["origin"]
        self.assertEqual(origin["first_writer"], "2")
        page = self.root / "timeline.html"
        report.write(self.log, page)
        self.assertTrue("first sorted writer ID" in page.read_text())

    def test_multiple_worlds(self):
        from genesis2 import experiments
        from test_experiments import Policy
        from test_schedule import CONFIG, MISSION

        log = self.root / "multiple"
        with patch.object(experiments, "Broker", Policy):
            experiments.run(log, None, LOCK, MODEL, CONFIG, MISSION)
        state = experiments.replay_world(log).worlds[1]
        report = challenge.assess(log, SERIES, [(None, 0)], world=2)
        self.assertEqual(report["tools"][0]["snapshot"], state.identity())
        self.assertEqual(report["world"], 2)

    def test_parent(self):
        examples = Path(__file__).parent / "examples"
        child = examples / "handoff/explicit-codex.jsonl"
        source = examples / "native/creation-claude.jsonl"
        self.assertEqual(
            challenge.assess(child, SERIES, [(None, 100)])["ancestry"], "unconfirmed"
        )
        self.assertEqual(
            challenge.assess(child, SERIES, [(None, 100)], parent=source)["ancestry"],
            "verified",
        )
        with self.assertRaises(Refused):
            challenge.assess(child, SERIES, [(None, 100)], parent=self.log)
