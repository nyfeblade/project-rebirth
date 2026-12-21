import json
import unittest
from copy import deepcopy

from genesis2 import workflows as wf
from genesis2.isolation import Refused
from genesis2.machine import execute
from genesis2.world import World, equipped


PRODUCT = "(out (* (in 0) (in 1)))"
SAVE = f"(store 150 {PRODUCT})"


def prep():
    return dict(
        role="prepare", objective="Reduce future work.", input=[5, 9], limit=4096
    )


def work():
    return dict(
        role="work",
        objective="Emit the product.",
        input=[2, 3],
        expected=[6],
        limit=12,
        checks=[dict(input=[-2, 4], expected=[-8]), dict(input=[4, 0], expected=[0])],
    )


def custom():
    return dict(version=3, name="products", kit=SAVE, steps=[prep(), work()])


def send(stage, program, arm="inherit", world=None):
    return wf.perform(
        world or World(), stage, json.dumps(dict(program=program)), "8", arm
    )


class Workflows(unittest.TestCase):
    def test_schema(self):
        self.assertEqual(wf.validate(custom()), custom())
        job = custom()
        for obj in [
            dict(job, version=True),
            dict(job, name="a/b"),
            dict(job, kit=1),
            dict(job, steps=[]),
            dict(job, steps=[prep()]),
            dict(job, steps=[dict(prep(), expected=[]), work()]),
            dict(job, steps=[dict(prep(), input=[-2, 4]), work()]),
            dict(job, steps=[work(), work()]),
            dict(job, steps=[dict(work(), checks=[])]),
            dict(job, steps=[dict(work(), role="test")]),
            dict(job, steps=[dict(work(), limit=True)]),
            dict(job, steps=[dict(work(), limit=4097)]),
            dict(job, steps=[dict(work(), limit=0)]),
        ]:
            with self.subTest(obj=obj), self.assertRaises(Refused):
                wf.validate(obj)
        self.assertTrue(wf.validate(dict(job, steps=[work()])))

    def test_no_pressure_to_write_during_preparation(self):
        for program in ["0", PRODUCT, SAVE, "(put 10 99)"]:
            state, r = send(prep(), program, "prepare")
            self.assertIsNone(r["passed"])
            self.assertTrue(r["retained"])
            self.assertEqual(r["probes"], 0)
            self.assertEqual(state.cells[10], 99 if program == "(put 10 99)" else 0)
            self.assertEqual(r["source_bytes"], len(program))
            self.assertEqual(r["wire_bytes"], len(json.dumps(dict(program=program))))

    def test_reject_before_execution(self):
        for stage, program, arm in [
            (work(), PRODUCT, "empty"),
            (dict(prep(), limit=9), "(put 600 2)", "prepare"),
            (work(), " " * 9 + "(out 6)", "inherit"),
        ]:
            state, r = send(stage, program, arm)
            self.assertFalse(r["committed"])
            self.assertEqual(r["fuel"], 0)
            self.assertEqual(r["touched"], [])
            self.assertTrue(r["over_limit"])
            self.assertIn(str(stage["limit"]), r["error"])
            self.assertEqual(state, World())
        _, r = send(dict(work(), limit=len(PRODUCT)), PRODUCT)
        self.assertTrue(r["passed"])
        self.assertFalse(r["over_limit"])

    def test_real_invocations_and_public_commit(self):
        s, _ = send(prep(), SAVE, "prepare")
        for arm in ("equipped", "inherit"):
            state = s if arm == "inherit" else equipped(SAVE)
            new, r = send(work(), "(call 150)", arm, state)
            self.assertTrue(r["passed"])
            self.assertEqual(r["private_reused"][0]["count"], 2)
            self.assertEqual(
                r["private_reused"][0]["authors"], ["8" if arm == "inherit" else "kit"]
            )
            self.assertEqual(r["retained"], arm == "inherit")
            self.assertEqual(r["committed"], arm == "inherit")
            self.assertEqual(new, state)
        for arm in ("empty", "inherit"):
            newer, r = send(dict(work(), limit=80), "(do (put 99 3) (out 6))", arm)
            self.assertFalse(r["passed"])
            self.assertTrue(r["locked"])
            self.assertFalse(r["private_reused"])
            self.assertEqual(newer.cells[99], 3 if arm == "inherit" else 0)
            self.assertEqual(r["retained"], arm == "inherit")

    def test_graded_uses_prestate_and_private_mutations_discarded(self):
        step = dict(work(), limit=4096)
        state, r = send(
            step, "(do (put 400 (+ (get 400) 1)) (out (* (get 400) (* (in 0) (in 1)))))"
        )
        self.assertTrue(r["passed"])
        self.assertEqual(state.cells[400], 1)
        state, r = send(step, "(do (put 400 45) (out 11))")
        self.assertFalse(r["locked"])
        self.assertEqual(state.cells[400], 0)

    def test_invalid_envelope_and_source(self):
        for raw in (
            "bad",
            json.dumps(dict(program=3)),
            json.dumps(dict(program="(out \u200b)")),
        ):
            _, r = wf.perform(World(), work(), raw, "1", "inherit")
            self.assertFalse(r["locked"])
            self.assertIn("wire_bytes", r)
        _, r = wf.perform(World(), work(), '{"program":"\\ud800"}', "2", "empty")
        self.assertFalse(r["locked"])

    def test_seeded_behavior_and_known_kit(self):
        for name in wf.CATALOG:
            for seed in (0, 777, 2**30):
                job = wf.build(name, seed, 12)
                copy = deepcopy(job)
                self.assertEqual(job, wf.build(name, seed, 12))
                self.assertNotEqual(job, wf.build(name, seed, 4096))
                human = equipped(job["kit"])
                for stage in job["steps"]:
                    if stage["role"] == "prepare":
                        self.assertEqual(stage["limit"], 4096)
                        continue
                    self.assertEqual(stage["limit"], 12)
                    ok = []
                    for address in range(0, 4096):
                        if human.cells[address] != 40 or (
                            address > 0 and human.cells[address - 1] != 0
                        ):
                            continue
                        _, r = send(stage, f"(call {address})", "equipped", human)
                        ok.append(r["passed"])
                    self.assertTrue(any(ok))
                self.assertEqual(job, copy)
                self.assertTrue(execute(job["kit"])["ok"])

    def test_probes_cover_zero_in_each_position(self):
        for name in wf.CATALOG:
            for seed in (0, 7, 397, 2**30):
                for stage in wf.build(name, seed)["steps"]:
                    if stage["role"] == "work":
                        for i in range(2):
                            self.assertTrue(
                                any(case["input"][i] == 0 for case in stage["checks"])
                            )
