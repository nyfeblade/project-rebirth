import json
import unittest

from genesis2 import world as w
from genesis2.isolation import Refused
from genesis2.transport import encode


def step(role="train", x=None, y=None, checks=None):
    return dict(
        role=role,
        objective="Emit the sum of two inputs",
        input=x or [2, 3],
        expected=y if y is not None else [5],
        checks=checks or [],
    )


def act(state, source, stage=None, writer="1"):
    return w.submit(state, stage or step(), json.dumps({"program": source}), writer)


class WorldTests(unittest.TestCase):
    def test_lifecycle(self):
        old = w.World()
        self.assertEqual(sum(old.cells), 0)
        self.assertEqual(old.view(), "All cells zero.")
        state, row = act(old, "(do (store 50 (+ (in 0) (in 1))) (out (call 50)))")
        self.assertTrue(row["committed"])
        self.assertTrue(row["passed"])
        self.assertEqual(row["reused"], [])
        self.assertIn("(+ (in 0) (in 1))", state.view())
        self.assertEqual(sum(old.cells), 0)
        self.assertEqual(state.writers[50], "1")
        self.assertEqual(w.World.restore(state.snapshot()), state)
        self.assertEqual(row["after"], state.identity())
        copy, row = act(state, "(out (call 50))", writer="2")
        self.assertEqual(copy, state)
        self.assertEqual(row["reused"][0]["address"], 50)
        self.assertEqual(row["reused"][0]["authors"], ["1"])
        self.assertEqual(old.cells[50], 0)

    def test_rollback(self):
        old = w.World()
        for src in [
            "(do (put 71 2) (out 0))",
            "(do (put 71 2) (out (/ 1 0)))",
            "(do (put 0 3) (out (call 2)))",
            "(+ (in index) (in index))",
            "(in 0)",
        ]:
            state, row = act(old, src)
            self.assertEqual(old, state)
            self.assertFalse(row["committed"])
            self.assertFalse(row["passed"])
            self.assertFalse(row["locked"])
            self.assertTrue(row["error"])
            self.assertEqual(row["after"], old.identity())

    def test_no_fabricated_score(self):
        initial = w.World()
        free = dict(role="open", input=[7], objective="Save one value")
        state, row = act(initial, "(put 0 (in 0))", free)
        self.assertIsNone(row["passed"])
        self.assertEqual(state.cells[0], 7)
        self.assertTrue(row["committed"])
        state, bad = act(state, "(put 4096 9)", free, "2")
        self.assertIsNone(bad["passed"])
        self.assertFalse(bad["committed"])
        self.assertEqual(state.cells[0], 7)

    def test_hidden_lock_and_rollback(self):
        stage = step(
            "test",
            checks=[
                dict(input=[3, 4], expected=[7]),
                dict(input=[5, 6], expected=[11]),
            ],
        )
        state = w.World()
        before, bad = act(state, "(do (put 0 1) (out 5))", stage)
        self.assertEqual(state, before)
        self.assertTrue(bad["locked"])
        self.assertFalse(bad["passed"])
        self.assertFalse(bad["committed"])
        self.assertEqual(bad["error"], "held-out failure")
        before, ok = act(
            state,
            "(do (put 3 (+ (get 3) 1)) (out (+ (+ (in 0) (in 1)) (- (get 3) 1))))",
            stage,
        )
        self.assertTrue(ok["passed"])
        self.assertFalse(ok["committed"])
        self.assertEqual(state, before)
        self.assertEqual(ok["probes"], 2)

    def test_same_value_and_terminator(self):
        old, _ = act(w.World(), "(do (store 100 5) (out 5))")
        self.assertEqual(old.cells[100], 53)
        for addr, val in [(100, 53), (101, 0)]:
            state, row = act(
                old, f"(do (put {addr} {val}) (out (call 100)))", writer="2"
            )
            self.assertEqual(row["reused"], [])
            self.assertEqual(state.writers[addr], "2")
            self.assertNotEqual(old.identity(), state.identity())
            self.assertEqual(old.cells, state.cells)

    def test_invalid_snapshot(self):
        initial = w.World().snapshot()
        for bad in [
            dict(cells=[]),
            dict(writers=["x"]),
            dict(cells=[True] * 4096),
            dict(cells=[1] * 4096),
            dict(writers=["unknown"] * 4096),
            dict(extra=4),
        ]:
            with self.subTest(keys=list(bad)), self.assertRaises(Refused):
                w.World.restore(initial | bad)

    def test_limits_and_reuse_filter(self):
        state, _ = act(w.World(), "(do (store 0 5) (out 5))")
        for program in ["(do (out (call 0)) (/ 1 0))", "(do (call 0) (out 6))"]:
            _, row = act(state, program, writer="2")
            self.assertEqual(row["reused"], [])
        state, row = act(state, "(while 1 (call 0))", writer="2")
        self.assertEqual(row["fuel"], 20000)
        self.assertLess(len(encode(row)), 200000)
        self.assertLessEqual(len(state.view().encode()), 2000)

    def test_corrupt_envelopes(self):
        for value in ["", '{"program":"0","program":"(out 5)"}', '{"program":1}', "[]"]:
            old = w.World()
            state, row = w.submit(old, step(), value, "1")
            self.assertEqual(state, old)
            self.assertFalse(row["passed"])
            self.assertFalse(row["committed"])

    def test_hidden_reuse_separate_from_public(self):
        initial = w.equipped("(store 100 (+ (in 0) 1))")
        task = step(
            "test",
            [0],
            [1],
            [dict(input=[1], expected=[2]), dict(input=[2], expected=[3])],
        )
        _, private = act(initial, "(out (if (in 0) (call 100) 1))", task)
        self.assertTrue(private["passed"])
        self.assertFalse(private["reused"])
        self.assertEqual(private["private_reused"][0]["count"], 2)
        self.assertEqual(private["private_reused"][0]["authors"], ["kit"])
        self.assertEqual([r["calls"] for r in private["checks"]], [1, 1])
        self.assertEqual(
            private["public_fuel"] + sum(r["fuel"] for r in private["checks"]),
            private["fuel"],
        )
        _, public = act(initial, "(out (if (in 0) (+ 1 (in 0)) (call 100)))", task)
        self.assertTrue(public["passed"])
        self.assertTrue(public["reused"])
        self.assertFalse(public["private_reused"])
        self.assertEqual([r["calls"] for r in public["checks"]], [0, 0])

    def test_private_attempts_distinguished(self):
        initial = w.equipped("(store 100 (+ (in 0) 1))")
        task = step(
            "test",
            [0],
            [1],
            [dict(input=[1], expected=[2]), dict(input=[2], expected=[3])],
        )
        for src in [
            "(out (if (in 0) (do (call 100) (/ 1 0)) 1))",
            "(out (if (in 0) (do (call 100) 10) 1))",
        ]:
            _, result = act(initial, src, task)
            self.assertFalse(result["passed"])
            self.assertEqual(result["private_reused"], [])
            self.assertEqual([c["prior_calls"] for c in result["checks"]], [1, 1])
        _, changed = act(
            initial, "(do (store 100 (+ (in 0) 1)) (out (call 100)))", task
        )
        self.assertTrue(changed["passed"])
        self.assertEqual(changed["private_reused"], [])
        self.assertEqual([c["prior_calls"] for c in changed["checks"]], [0, 0])

    def test_many_parent_writers_bounded(self):
        authors = ["a" * 64 + ":" + str(i + 1) for i in range(4096)]
        state = w.World.restore(dict(cells=[32] * 4094 + [49, 0], writers=authors))
        stage = step(
            "test", [0], [1], [dict(input=[i], expected=[i + 1]) for i in range(1, 13)]
        )
        _, result = act(state, "(out (+ (in 0) (call (in 0))))", stage)
        self.assertTrue(result["passed"])
        self.assertLess(len(encode(result)), 65536)
        self.assertEqual(result["private_reused"][0]["author_count"], 4095)
        self.assertEqual(
            result["private_reused"][0]["author_digest"],
            w.digest(encode({"authors": sorted(authors[1:])})),
        )
