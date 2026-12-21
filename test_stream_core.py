"""Backend-independent contract for a stream of single-response jobs."""

import copy
import json
from unittest import TestCase

from genesis2 import stream_core as sc
from genesis2.isolation import Refused
from genesis2.world import World

PLAN = dict(
    version=1,
    name="ledger",
    blocks=[
        dict(goal="Emit the balance after the change.", inputs=[[5], [-3], [8]]),
        dict(goal="Return the previous balance.", inputs=[[]]),
    ],
)
SETUP = "(store 100 (do (put 0 (+ (get 0) (in 0))) (out (get 0))))"


def raw(program):
    return json.dumps(dict(program=program))


def reply(program):
    def model(reason):
        return dict(raw=raw(program))

    return model


def absent(reason):
    raise AssertionError("unexpected model decision")


class Core(TestCase):
    def test_first_request_installs_and_next_two_run_themselves(self):
        tasks = list(sc.requests(PLAN))
        self.assertEqual([r["serial"] for r in tasks], [1, 2, 3, 4])
        self.assertEqual([r["remaining"] for r in tasks], [3, 2, 1, 1])
        self.assertEqual([r["block"] for r in tasks], [1, 1, 1, 2])
        self.assertNotIn("inputs", tasks[0])
        state = sc.State()
        for i, (task, choose, expected) in enumerate(
            zip(
                tasks,
                [reply(SETUP), absent, absent, reply("(out (get 0))")],
                [5, 2, 10, 10],
            )
        ):
            state, event = sc.step(state, task, choose, manual=False)
            receipt = event["receipt"]
            self.assertEqual(receipt["output"], [expected])
            self.assertEqual(receipt["after"], state.world.identity())
            self.assertTrue(receipt["committed"])
            self.assertIsNone(receipt["passed"])
            self.assertEqual(state.world.cells[0], expected)
            self.assertEqual(state.address, None if i == 3 else 100)
            self.assertEqual(state.world.writers[0], str(min(i + 1, 3)))
            self.assertEqual(
                event["route"], ["install", "automatic", "automatic", "direct"][i]
            )
            self.assertEqual(event["answer"] is None, i in (1, 2))
            self.assertEqual(
                sum(c["count"] for c in receipt["reused"]), int(i in (1, 2))
            )
            self.assertEqual(receipt["fuel"], sum(p["fuel"] for p in event["parts"]))
            self.assertEqual(len(event["parts"]), 2 if i == 0 else 1)
            if i == 0:
                self.assertEqual(state.world.writers[100], "1")

    def test_incomplete_or_broken_installations_are_atomic(self):
        for p in [
            "(store 5 (put 100 4))",
            "(do (put 7 1) 9999)",
            "(do (put 7 1) 0)",
            "(store 5 (do (put 101 3) (out 1) (/ 1 0)))",
            "(do (put 7 1) (/ 1 0))",
            "(bad)",
        ]:
            with self.subTest(p=p):
                state, event = sc.step(
                    sc.State(), next(sc.requests(PLAN)), reply(p), manual=False
                )
                self.assertEqual(state.world, World())
                self.assertIsNone(state.address)
                self.assertFalse(event["receipt"]["committed"])
                self.assertEqual(event["receipt"]["output"], [])
                self.assertTrue(event["receipt"]["error"])
                self.assertFalse(event["receipt"]["reused"])
                self.assertEqual(event["route"], "failed")
        self.assertTrue(any(x["error"] for x in event["parts"]))

    def test_automatic_fault_can_repair_same_request(self):
        a, b, c, _ = list(sc.requests(PLAN))
        state, first = sc.step(
            sc.State(),
            a,
            reply(
                "(store 120 (if (< (in 0) 0) (do (put 0 999) (/ 1 0)) (out (put 0 (in 0)))))"
            ),
            manual=False,
        )
        self.assertTrue(first["receipt"]["committed"])
        seen = []

        def repair(reason):
            seen.append(reason)
            return dict(raw=raw(SETUP))

        state, second = sc.step(state, b, repair, manual=False)
        self.assertEqual(len(seen), 1)
        self.assertIn("zero", seen[0])
        self.assertEqual(second["receipt"]["output"], [2])
        self.assertEqual(second["route"], "install")
        self.assertEqual(
            [p["kind"] for p in second["parts"]], ["automatic", "model", "activate"]
        )
        self.assertEqual([p["retained"] for p in second["parts"]], [False, True, True])
        self.assertEqual(second["receipt"]["reused"], [])
        self.assertEqual(state.address, 100)
        self.assertEqual(state.world.cells[0], 2)
        state, third = sc.step(state, c, absent, manual=False)
        self.assertEqual(third["receipt"]["output"], [10])

    def test_implicit_yield_then_no_second_chance(self):
        a, b, c, _ = list(sc.requests(PLAN))
        state, _ = sc.step(
            sc.State(),
            a,
            reply("(store 100 (if (> (in 0) 0) (out 1) (put 0 12)))"),
            manual=False,
        )
        before = state.world
        seen = []

        def fail(reason):
            seen.append(reason)
            return dict(raw="{}")

        state, row = sc.step(state, b, fail, manual=False)
        self.assertEqual(len(seen), 1)
        self.assertIn("output", seen[0])
        self.assertIsNone(state.address)
        self.assertEqual(state.world, before)
        self.assertFalse(row["receipt"]["committed"])
        self.assertEqual(len(row["parts"]), 2)
        state, row = sc.step(state, c, reply("(out (get 0))"), manual=False)
        self.assertEqual(row["receipt"]["output"], [0])

    def test_manual_can_use_persistent_memory_but_not_automatically(self):
        a, b, *_ = sc.requests(PLAN)
        state, row = sc.step(sc.State(), a, reply(SETUP), manual=True)
        self.assertFalse(row["receipt"]["committed"])
        self.assertEqual(state.world, World())
        state, row = sc.step(
            state, a, reply("(do " + SETUP + " (call 100))"), manual=True
        )
        self.assertTrue(row["receipt"]["committed"])
        self.assertIsNone(state.address)
        self.assertEqual(row["receipt"]["reused"], [])
        state, row = sc.step(state, b, reply("(call 100)"), manual=True)
        self.assertEqual(row["receipt"]["output"], [2])
        self.assertEqual(row["receipt"]["reused"][0]["authors"], ["1"])

    def test_same_byte_rewrite_of_terminator_does_not_count_as_prior(self):
        a, b, *_ = sc.requests(PLAN)
        state, _ = sc.step(
            sc.State(), a, reply("(do (store 100 (out 1)) (out 1))"), manual=False
        )
        for addr in [100, 106, 107]:
            _, row = sc.step(
                state, b, reply(f"(do (put {addr} (get {addr})) 100)"), manual=False
            )
            self.assertEqual(row["receipt"]["output"], [1])
            self.assertEqual(row["receipt"]["reused"], [])
        _, row = sc.step(state, b, reply("100"), manual=False)
        self.assertEqual(row["receipt"]["reused"][0]["authors"], ["1"])

    def test_plan_and_oracle(self):
        sheet = dict(version=1, plan=PLAN, outputs=[[5], [2], [10], [10]])
        self.assertEqual(sc.targets(PLAN, sheet), sheet["outputs"])
        for edit in [
            dict(extra=0),
            dict(version=True),
            dict(name=""),
            dict(blocks=[]),
            dict(blocks=[dict(goal="x", inputs=[[False]])]),
            dict(blocks=[dict(goal="x", inputs=[[]] * 257)]),
            dict(blocks=[dict(goal="x", inputs=[[]])] * 33),
            dict(blocks=[dict(goal="x", inputs=[[-(2**31)] * 32] * 256)]),
        ]:
            with self.assertRaises(Refused):
                list(sc.requests(PLAN | edit))
        for change in [
            dict(version=True),
            dict(outputs=[[]] * 4),
            dict(outputs=[[3]]),
            dict(outputs=[[1.0]] * 4),
            dict(outputs=[[2**31]] * 4),
            dict(plan=PLAN | dict(name="else")),
            dict(other=True),
        ]:
            with self.assertRaises(Refused):
                sc.targets(PLAN, sheet | change)
        bad: dict = copy.deepcopy(sheet)
        bad["plan"]["blocks"][0]["inputs"][0] = [5.0]
        with self.assertRaises(Refused):
            sc.targets(PLAN, bad)

    def test_rollback_does_not_charge_reuse_or_writes_to_repair(self):
        a, b, *_ = sc.requests(PLAN)
        state, _ = sc.step(
            sc.State(),
            a,
            reply("(store 200 (if (< (in 0) 0) (put 4 112) (out 1)))"),
            manual=False,
        )
        state, row = sc.step(state, b, reply("(out (get 4))"), manual=False)
        self.assertEqual(row["parts"][0]["writes"], 1)
        self.assertEqual(row["receipt"]["touched"], [])
        self.assertEqual(row["receipt"]["reused"], [])
        self.assertEqual(row["receipt"]["output"], [0])
        self.assertEqual(row["receipt"]["fuel"], sum(p["fuel"] for p in row["parts"]))

    def test_self_replacement_and_nested_inherited_code(self):
        a, b, c, _ = sc.requests(PLAN)
        state, row = sc.step(
            sc.State(),
            a,
            reply("(store 100 (do (store 100 (out 88)) (out 6)))"),
            manual=False,
        )
        self.assertEqual(row["receipt"]["output"], [6])
        state, row = sc.step(state, b, absent, manual=False)
        self.assertEqual(row["receipt"]["output"], [88])
        self.assertEqual(row["receipt"]["reused"][0]["authors"], ["1"])
        state, row = sc.step(state, c, absent, manual=False)
        self.assertEqual(row["receipt"]["output"], [88])
        state, row = sc.step(
            sc.State(), a, reply("(do (store 200 (out 27)) (out 9))"), manual=False
        )
        state, row = sc.step(state, b, reply("(store 100 (call 200))"), manual=False)
        self.assertEqual([r["address"] for r in row["receipt"]["reused"]], [200])
        state, row = sc.step(state, c, absent, manual=False)
        self.assertEqual([r["address"] for r in row["receipt"]["reused"]], [100, 200])

    def test_high_call_volume_repair_stays_within_journal_limit(self):
        from genesis2.evidence import MAX_RECORD
        from genesis2.transport import encode

        a, b, *_ = sc.requests(PLAN)
        load = "(while (< x0 350) (do (call 500) (set x0 (+ x0 1))))"
        state, row = sc.step(
            sc.State(),
            a,
            reply(f"(do (store 500 1) (store 100 (if (> (in 0) 0) (out 1) {load})))"),
            manual=False,
        )
        self.assertTrue(row["receipt"]["committed"])
        state, row = sc.step(
            state,
            b,
            reply(f"(do {load} (store 100 (do {load} (out 1))))"),
            manual=False,
        )
        self.assertEqual(row["route"], "install")
        self.assertEqual(len(row["receipt"]["calls"]), 1052)
        self.assertLess(len(encode(row)), MAX_RECORD - 65536)
        self.assertEqual(row["receipt"]["reused"][0]["count"], 700)
