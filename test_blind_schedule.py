"""Perturb grading independently of the public task, including after a retry."""

import json
import unittest

from genesis2 import experiments, schedule
from genesis2.machine import execute
from genesis2.world import World


def sample(version, fail_private):
    def job(n):
        def req(i, delta=0):
            return dict(input=[i], expected=[i + 1 + delta])

        cases = [req(n * 100 + i, int(fail_private and i == 4)) for i in (2, 4)]
        data = dict(objective=f"Increment for customer {n}.", checks=cases)
        if version == 2:
            return data | dict(
                role="release", public=[req(n)], checks=[[c, req(n)] for c in cases]
            )
        data.update(req(n))
        if version == 3:
            return data | dict(role="work", limit=96)
        return data | dict(role="test")

    return experiments.validate_mission(
        dict(
            name="audit",
            kit="(store 203 (out (+ (in 0) 1)))",
            version=version,
            steps=[job(8), job(9)],
        )
    )


def collect(version, reference, fail_private):
    prompts = []
    events = []
    commits = []
    config = dict(worlds=2, generations=2, workers=3, tries=2, seed=0, budget=48)
    initial = World().apply(execute("(put 50 -1)"), "5").rebase("a" * 64)

    def answer(text, seed):
        prompts.append((text, seed))
        if seed % 2:
            # Delivery retains a valid construction even when publication fails.
            code = (
                "(do (put 51 71) 20)" if version == 2 else "(do (put 51 71) (out -12))"
            )
        elif version == 2:
            code = "(do (put 50 (+ 1 (get 50))) (store 200 (out (+ (in 0) 1))))"
        else:
            code = "(do (put 50 (+ 1 (get 50))) (out (+ (in 0) 1)))"
        return dict(raw=json.dumps(dict(program=code)))

    states = schedule.play(
        config,
        sample(version, fail_private),
        answer,
        events.append,
        initial=initial,
        version=reference,
        on_commit=lambda *args: commits.append(args),
    )
    return prompts, events, commits, states


class BlindSchedule(unittest.TestCase):
    def test_private_failure_keeps_public_path(self):
        for family in (1, 2, 3):
            for version in (1, 2, 3):
                with self.subTest(family=family, reference=version):
                    a, success, first, states = collect(family, version, False)
                    b, failure, second, changed = collect(family, version, True)
                    self.assertEqual(a, b)
                    self.assertEqual(len(a), 48)
                    self.assertEqual(first, second)
                    self.assertEqual(states, changed)
                    self.assertEqual(
                        [w.cells[50] for w in states],
                        [-1, -1] if family == 1 else [3, 3],
                    )
                    self.assertEqual(
                        [w.cells[51] for w in states],
                        [71, 71] if family == 2 else [0, 0],
                    )
                    self.assertEqual(len(first), {1: 0, 2: 16, 3: 8}[family])
                    for i in range(0, len(a), 6):
                        six = success[i : i + 6]
                        self.assertEqual(
                            {r["arm"] for r in six}, {"empty", "inherit", "equipped"}
                        )
                        self.assertEqual(len({r["seed"] for r in six}), 2)
                    for p, q in zip(success, failure):
                        if p["turn"] == 1:
                            self.assertEqual(p, q)
                        else:
                            self.assertTrue(p["receipt"]["passed"])
                            self.assertFalse(q["receipt"]["passed"])
                            self.assertEqual(q["receipt"]["error"], "held-out failure")
                            self.assertTrue(q["receipt"]["locked"])
