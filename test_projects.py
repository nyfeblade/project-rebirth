from copy import deepcopy
import json
import unittest

from genesis2 import projects
from genesis2.isolation import Refused
from genesis2.world import World, equipped


def scenario(*pairs):
    return [dict(input=[x], expected=[y]) for x, y in pairs]


def total():
    return dict(
        role="release",
        objective="Emit running sum since start.",
        public=scenario((2, 2), (3, 5)),
        checks=[scenario((4, 4), (-2, 2)), scenario((-7, -7), (3, -4))],
    )


def attempt(source, state=None, stage=None, writer="1"):
    return projects.construct(
        state or World(), stage or total(), json.dumps({"program": source}), writer
    )


RUNNING = "(store 0 (out (put 500 (+ (get 500) (in 0)))))"


class ProjectContract(unittest.TestCase):
    def test_shape(self):
        obj = dict(version=2, name="total", kit="", steps=[total()])
        self.assertEqual(projects.validate(deepcopy(obj)), obj)
        bad = [
            dict(obj, version=1),
            dict(obj, secret=""),
            dict(obj, steps=[]),
            dict(obj, kit="(put 4123 0)"),
            dict(obj, name=".."),
        ]
        st = total()
        for patch in (
            dict(role="test"),
            dict(role="build"),
            dict(public=[]),
            dict(public=st["checks"][0]),
            dict(public=scenario((False, 1))),
            dict(public=[dict(input=[1], expected=[2], name="hidden")]),
            dict(public=scenario((1, 42)) * 17),
            dict(checks=st["checks"][:1]),
            dict(checks=[scenario((1, 1)), scenario((2, 1))]),
            dict(checks=[scenario((1, 1)), scenario((1, 2))]),
            dict(objective="\n"),
        ):
            bad.append(dict(obj, steps=[dict(st, **patch)]))
        for candidate in bad:
            with self.subTest(candidate=candidate), self.assertRaises(Refused):
                projects.validate(candidate)

    def test_construction_is_separate_from_delivered_program(self):
        state, r = attempt(RUNNING)
        self.assertTrue(r["passed"], r)
        self.assertTrue(r["locked"])
        self.assertEqual(r["entry"], 0)
        self.assertEqual(state.cells[500], 0)
        self.assertEqual(r["probes"], 2)
        self.assertEqual([check["requests"] for check in r["checks"]], [2, 2])
        self.assertEqual(r["private_reused"], [])
        self.assertLess(r["public_fuel"], r["fuel"])
        self.assertEqual(state.writers[0], "1")
        _, r = attempt("0", state, writer="2")
        self.assertTrue(r["passed"])
        self.assertEqual(r["entry_reused"][0]["count"], 4)
        self.assertEqual(r["entry_reused"][0]["authors"], ["1"])
        self.assertEqual(r["private_reused"], [])

    def test_nested_helpers_and_rewrites(self):
        old = equipped("(store 100 (+ (get 500) (in 0)))")
        program = "(store 0 (out (put 500 (call 100))))"
        state, r = attempt(program, old)
        self.assertTrue(r["passed"])
        self.assertEqual(r["entry_reused"], [])
        self.assertEqual(r["private_reused"][0]["count"], 4)
        self.assertEqual(r["private_reused"][0]["authors"], ["kit"])
        end = state.cells.index(0, 100)
        for index in (100, end):
            _, r = attempt(f"(do (put {index} (get {index})) 0)", state, writer="2")
            self.assertTrue(r["passed"])
            self.assertEqual(r["private_reused"], [])
            _, r = attempt(
                f"(store 0 (do (out (put 500 (call 100))) (put {index} (get {index}))))",
                old,
            )
            self.assertTrue(r["passed"])
            self.assertEqual(r["private_reused"][0]["count"], 2)

    def test_locked_private_failure_still_keeps_public_edits(self):
        state, r = attempt("(store 200 (out (if (= (in 0) 2) 2 5)))")
        self.assertFalse(r["passed"])
        self.assertTrue(r["locked"])
        self.assertEqual(r["error"], "held-out failure")
        self.assertTrue(r["committed"])
        self.assertEqual(state.cells[200], 40)
        self.assertEqual(len(r["checks"]), 2)
        self.assertEqual(r["entry_reused"], [])
        self.assertEqual(r["private_reused"], [])

    def test_unpublished_scratch_fault_and_repair(self):
        state, r = attempt("(do (put 600 9) (out 3))")
        self.assertTrue(r["committed"])
        self.assertFalse(r["locked"])
        self.assertIsNone(r["entry"])
        self.assertEqual(state.cells[600], 9)
        for source in ("(do (put 600 0) (in 0))", "", "(while 1 1)"):
            current, r = attempt(source, state)
            self.assertFalse(r["committed"])
            self.assertEqual(current, state)
        for source in (
            "-1",
            "4096",
            "0",
            "(store 33 (/ 1 0))",
            "(store 2 (out (in 0)))",
        ):
            _, r = attempt(source, state)
            self.assertFalse(r["locked"])
            self.assertEqual(r["probes"], 0)
            self.assertTrue(r["error"])
        _, r = attempt(RUNNING, state)
        self.assertTrue(r["passed"])

    def test_build_does_not_run_private_scenarios(self):
        _, r = attempt(RUNNING, stage=dict(total(), role="build", checks=[]))
        self.assertTrue(r["passed"])
        self.assertEqual(r["probes"], 0)
        self.assertEqual(r["fuel"], r["public_fuel"])
