"""Offline oracle cross-checks. Programs here are never available to guest agents."""

import json
from pathlib import Path
import unittest
from typing import Any, cast

from genesis2.isolation import Refused
from genesis2.machine import execute
from genesis2.objectives import CATALOG, build, validate


def emit(*expressions):
    return "(do " + " ".join(f"(out {e})" for e in expressions) + ")"


def group(*operations):
    return "(do " + " ".join(operations) + ")"


def read(i):
    return f"(in {i})"


def add(a, b):
    return f"(+ {a} {b})"


def save(start, n):
    return group(*(f"(put {i + start} (in {i}))" for i in range(n)))


def revisions():
    def combine(items):
        a, b, c, d, e, f, g = items
        return (
            (a, b, c),
            (add(a, d), add(b, e), c),
            (a, add(b, f), add(c, g)),
            (add(a, d), add(b, add(e, f)), add(c, g)),
        )

    base, left, right, both = combine([f"(get {i})" for i in range(7)])
    _, lt, rt, joined = combine([read(i) for i in range(7)])
    return [
        group(save(0, 3), emit(*base)),
        group(save(3, 2), emit(*left)),
        group(save(5, 2), emit(*right)),
        emit(*both),
        emit(*right),
        emit(both[0], right[1], right[2]),
        group(emit(*joined), f"(if (in 7) {emit(*lt)} {emit(*rt)})"),
    ]


def recovery():
    # Store existence separately from amounts, then advance a running frontier.
    apply = (
        "(while (get (+ x0 1)) (do (set x0 (+ x0 1)) (set x1 (+ x1 (get (+ 10 x0))))))"
    )
    update = "(do (put (in x2) 1) (put (+ 10 (in x2)) (in (+ x2 1))))"
    train = group("(set x1 (get 0))", update, apply, emit("x0", "x1"))
    clear = group(*(f"(put {i} 0)" for i in range(1, 7)))
    replay = group(
        clear,
        "(set x1 (in 0))",
        "(set x2 1)",
        f"(while (< x2 (size)) (do {update} (set x2 (+ x2 2))))",
        apply,
        emit("x0", "x1"),
    )
    return [emit(0, "(put 0 (in 0))")] + [train] * 5 + [replay]


SUM = "(while (< x0 (size)) (do (set x1 (+ x1 (in x0))) (set x2 (+ x2 (< (in x0) 0))) (set x0 (+ x0 1))))"
THRESHOLD = "(do (set x0 1) (while (< x0 (size)) (do (if (< (in x0) (in 0)) (set x1 0) (do (set x1 (+ x1 1)) (set x2 (+ x2 1)))) (if (> x1 x3) (do (set x3 x1) (set x4 (- x0 x1))) 0) (set x0 (+ x0 1)))))"

SUBMISSIONS = {
    "workshop": [
        emit("(+ (in 0) (in 1))"),
        emit("(- (in 0) (in 1))"),
        emit(
            "(+ (in 0) (in 1))",
            "(if (> (in 0) (in 1)) (- (in 0) (in 1)) (- (in 1) (in 0)))",
        ),
    ],
    "transfer": [
        group(SUM, emit("x1")),
        group(SUM, emit("x2")),
        emit(read(1), read(2), read(0)),
        emit("(* (in 0) (in 0))"),
        group(SUM, emit("(- x1 (* 2 x2))", "x2")),
    ],
    "holdout": [
        group(THRESHOLD, emit("x2")),
        group(THRESHOLD, emit("x1")),
        group("(set x4 -1)", THRESHOLD, emit("x3", "x4")),
    ],
    "revisions": revisions(),
    "recovery": recovery(),
}


class Objectives(unittest.TestCase):
    def test_catalog_and_seeds(self):
        self.assertIs(type(CATALOG), tuple)
        self.assertEqual(set(CATALOG), set(SUBMISSIONS))
        for name in CATALOG:
            m = build(name, 0)
            self.assertEqual(m["name"], name)
            self.assertEqual(validate(json.loads(json.dumps(m))), m)
            self.assertEqual(m, build(name, 0))
            self.assertNotEqual(m, build(name, 1))
            self.assertNotEqual(
                m["steps"][-1]["checks"], build(name, 1)["steps"][-1]["checks"]
            )
            self.assertTrue(m["kit"])
            self.assertGreaterEqual(len(m["steps"]), 3)
            for step in m["steps"]:
                self.assertNotIn("git", step["objective"].lower())
                self.assertNotIn("(store", step["objective"])
            for seed in [True, 1.0, -1, None, 2**30 + 1, "3"]:
                with self.assertRaises(Refused):
                    build(name, cast(Any, seed))
        for name in ["unknown", "../mission", [], 1, None]:
            with self.assertRaises(Refused):
                build(cast(Any, name), 0)

    def test_independent_machine_solutions(self):
        for name, programs in SUBMISSIONS.items():
            for seed in [0, 1, 7, 236, 2**30]:
                with self.subTest(name=name, seed=seed):
                    mission = build(name, seed)
                    steps = mission["steps"]
                    self.assertEqual(
                        [s["role"] for s in steps],
                        ["train"] * (len(programs) - 1) + ["test"],
                    )
                    equipped = execute(mission["kit"])
                    self.assertTrue(equipped["ok"])
                    self.assertTrue(equipped["changed"])
                    state = None
                    for step, program in zip(steps[:-1], programs[:-1], strict=True):
                        r = execute(program, step["input"], state)
                        self.assertTrue(r["ok"], r["error"])
                        self.assertEqual(r["output"], step["expected"])
                        state = r["memory"]
                    for before in [state, None, equipped["memory"]]:
                        for probe in [steps[-1], *steps[-1]["checks"]]:
                            r = execute(programs[-1], probe["input"], before)
                            self.assertTrue(r["ok"], r["error"])
                            self.assertEqual(r["output"], probe["expected"])

    def test_private_cases_unique_nonconstant(self):
        for name in CATALOG:
            for seed in range(100):
                steps = build(name, seed)["steps"]
                seen = {tuple(s["input"]) for s in steps}
                for s in steps:
                    if s["role"] == "test":
                        self.assertGreaterEqual(
                            len({tuple(c["expected"]) for c in s["checks"]}), 2
                        )
                        for c in s["checks"]:
                            self.assertNotIn(tuple(c["input"]), seen)
                            seen.add(tuple(c["input"]))

    def test_custom(self):
        mission = json.loads(
            (Path(__file__).parent / "examples/mission.json").read_text()
        )
        self.assertEqual(validate(mission), mission)
        for step in mission["steps"]:
            for case in [step, *step["checks"]]:
                self.assertEqual(
                    case["expected"],
                    execute("(out (* 3 (in 0)))", case["input"])["output"],
                )
        train = build("workshop", 0)["steps"][0]
        mission.update(name="a" + "0" * 39, steps=[train] * 32, kit="")
        self.assertEqual(validate(mission), mission)
        train.update(
            objective="A" * 768, input=[-(2**31)] * 32, expected=[2**31 - 1] * 32
        )
        self.assertEqual(validate(mission), mission)
        mission.update(steps=[build("workshop", 1)["steps"][-1]])
        self.assertEqual(validate(mission), mission)

    def test_reject_missions(self):
        m = build("workshop", 0)
        for obj in [
            None,
            1,
            [],
            {},
            dict(name="x"),
            m | {"extra": 1},
            m | {"name": None},
            m | {"name": "X"},
            m | {"name": "a" * 41},
            m | {"name": "a\n"},
            m | {"name": "/tmp"},
            m | {"version": True},
            m | {"version": 1.0},
            m | {"version": 2},
            m | {"steps": []},
            m | {"steps": [m["steps"][0]] * 33},
            m | {"steps": [None]},
            m | {"steps": tuple(m["steps"])},
            m | {"kit": 1},
            m | {"kit": "(while 1 0)"},
            m | {"kit": "(in 0)"},
            m | {"kit": "0" * 4097},
            m | {"kit": "(foo 0)"},
        ]:
            with self.assertRaises(Refused):
                validate(obj)

    def test_reject_steps(self):
        m = build("workshop", 0)
        s = m["steps"][-1]
        a, b = s["checks"][:2]
        bad = [
            {"checks": []},
            {"checks": [a]},
            {"checks": [a, b] * 7},
            {"checks": [a, a | {"expected": [999]}]},
            {"checks": [a, b | {"expected": a["expected"]}]},
            {"checks": [a, b | {"extra": 1}]},
            {"checks": [a, b | {"input": s["input"]}]},
            {"checks": [a, b | {"input": [False]}]},
            {"checks": [a, b | {"expected": [1.0]}]},
            {"checks": [a, None]},
            {"checks": None},
            {"role": "train"},
            {"role": "testing"},
            {"role": None},
            {"role": []},
            {"other": 42},
            {"objective": None},
            {"objective": "a" * 769},
            {"objective": "   "},
            {"objective": "\r"},
            {"objective": "é"},
            {"objective": "a\x7f"},
            {"objective": "a\n"},
        ]
        for key in ["input", "expected"]:
            for v in [
                [True],
                [1.0],
                ["1"],
                [2**31],
                [-(2**31) - 1],
                [0] * 33,
                (0,),
                None,
            ]:
                bad.append({key: v})
        for changes in bad:
            with self.subTest(changes=changes), self.assertRaises(Refused):
                validate(m | {"steps": [s | changes]})
        for steps in [
            [s, s],
            [m["steps"][0] | {"input": a["input"]}, s],
            [s, m["steps"][0] | {"input": a["input"]}],
        ]:
            with self.assertRaises(Refused):
                validate(m | {"steps": steps})

    def test_workshop_copy_vs_reuse(self):
        first, second, test = build("workshop", 28)["steps"]
        state = None
        for step, program in [
            (first, "(out (call (store 30 (+ (in 0) (in 1)))))"),
            (second, "(out (call (store 90 (- (in 0) (in 1)))))"),
        ]:
            receipt = execute(program, step["input"], state)
            self.assertTrue(receipt["ok"])
            self.assertEqual(receipt["output"], step["expected"])
            state = receipt["memory"]
        solve = (
            "(do (out (call 30)) (set x0 (call 90)) (out (if (< x0 0) (- 0 x0) x0)))"
        )
        copy = emit(*test["expected"])
        self.assertEqual(execute(copy, test["input"])["output"], test["expected"])
        self.assertTrue(
            any(
                execute(copy, c["input"])["output"] != c["expected"]
                for c in test["checks"]
            )
        )
        for probe in [test, *test["checks"]]:
            r = execute(solve, probe["input"], state)
            self.assertEqual(r["output"], probe["expected"])
            self.assertEqual(
                [c["origin"] for c in r["calls"]], ["inherited", "inherited"]
            )
            self.assertFalse(r["touched"])

    def test_equipped_helpers(self):
        for name, source, inputs, want in [
            ("workshop", "(do (out (call 800)) (out (call 900)))", [4, 3], [7, 1]),
            (
                "revisions",
                "(do (set x0 9) (set x1 5) (out (call 800)) (out (call 900)))",
                [],
                [14, 4],
            ),
            (
                "transfer",
                "(do (set x2 -1) (out (call 800)) (out (call 1000)))",
                [2, -8, 0],
                [-6, 1],
            ),
            (
                "recovery",
                "(do (set x0 2) (out (call 800)) (set x0 3) (out (call 800)))",
                [50, 1, 5, 2, -2],
                [4, 0],
            ),
            (
                "holdout",
                "(do (set x0 4) (set x1 9) (out (call 800)) (out (call 900)))",
                [0],
                [9, 1],
            ),
        ]:
            kit = execute(build(name, 11)["kit"])
            r = execute(source, inputs, kit["memory"])
            self.assertEqual(r["output"], want)

    def test_recovery_detects_one_missing_contribution(self):
        for seed in range(100):
            cases = build("recovery", seed)["steps"][-1]["checks"]
            caught = set()
            saw_zero = False
            for case in cases:
                x = case["input"]
                changes = dict(zip(x[1::2], x[2::2]))
                frontier, total = case["expected"]
                for rev in range(1, frontier + 1):
                    saw_zero |= changes[rev] == 0
                    mutant = x[0] + sum(
                        changes[i] for i in range(1, frontier + 1) if i != rev
                    )
                    if mutant != total:
                        caught.add(rev)
            self.assertTrue(saw_zero)
            self.assertEqual(caught, {1, 2, 3, 4, 5})
