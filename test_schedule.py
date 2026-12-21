import json
import unittest

from genesis2 import schedule as s
from genesis2.isolation import Refused
from genesis2.world import World

CONFIG = dict(worlds=2, generations=2, workers=2, tries=2, budget=100, seed=42)
MISSION: dict = dict(
    version=1,
    name="lab",
    kit="(store 97 (+ (in 0) 1))",
    steps=[
        dict(
            role="train",
            objective="Remember a way to increment one integer.",
            input=[1],
            expected=[2],
            checks=[],
        ),
        dict(
            role="test",
            objective="Increment any one integer.",
            input=[7],
            expected=[8],
            checks=[
                dict(input=[31], expected=[32]),
                dict(input=[106101], expected=[106102]),
            ],
        ),
    ],
)


def ask(prompt, seed):
    if "Remember" in prompt:
        program = "(do (store 97 (+ (in 0) 1)) (out (call 97)))"
    elif "(+ (in 0) 1)" in prompt:
        program = "(out (call 97))"
    else:
        program = "(out (+ (in 0) 1))"
    return dict(raw=json.dumps(dict(program=program)))


class ScheduleTests(unittest.TestCase):
    def test_reservation(self):
        self.assertEqual(s.reserve(CONFIG, MISSION), 40)
        for change in [
            dict(worlds=0),
            dict(workers=5),
            dict(generations=21),
            dict(tries=True),
            dict(seed=-1),
            dict(budget=39),
            dict(budget=14001),
            dict(key=1),
        ]:
            with self.subTest(change=change), self.assertRaises(Refused):
                s.reserve(CONFIG | change, MISSION)

    def test_prompt(self):
        stage = MISSION["steps"][1]
        p = s.prompt(World(), stage, "")
        self.assertIn(stage["objective"], p)
        self.assertNotIn("106101", p)
        self.assertNotIn("106102", p)
        self.assertNotIn(MISSION["kit"], p)
        self.assertNotIn("Git", p)
        big = World((2**31 - 1,) * 4096, ("1",) * 4096)
        p = s.prompt(big, stage, "x" * 10000)
        self.assertLessEqual(len(p.encode()), 7168)
        self.assertIn(stage["objective"], p)

    def test_schedule(self):
        events = []
        seeds = []

        def policy(task, seed):
            self.assertNotIn("106101", task)
            seeds.append(seed)
            return ask(task, seed)

        worlds = s.play(CONFIG, MISSION, policy, events.append)
        self.assertEqual(len(events), 20)
        for j in range(0, 20, 5):
            a, b, *tests = events[j : j + 5]
            self.assertEqual(a["arm"], "train")
            self.assertEqual(a["worker"], 0)
            self.assertEqual(b["worker"], 1)
            self.assertEqual(a["receipt"]["after"], b["receipt"]["before"])
            if j < 10:
                self.assertEqual(a["receipt"]["before"], World().identity())
            self.assertEqual(
                {t["arm"] for t in tests}, {"inherit", "empty", "equipped"}
            )
            self.assertEqual(len({t["seed"] for t in tests}), 1)
            self.assertEqual(len({t["seed"] for t in (a, b, *tests)}), 3)
            self.assertTrue(
                all(
                    t["receipt"]["passed"] and not t["receipt"]["committed"]
                    for t in tests
                )
            )
            self.assertTrue(
                next(t for t in tests if t["arm"] == "inherit")["receipt"]["reused"]
            )
        self.assertEqual(worlds[0].identity(), events[11]["receipt"]["after"])
        self.assertEqual(worlds[1].identity(), events[16]["receipt"]["after"])
        self.assertNotEqual(events[2]["arm"], events[7]["arm"])
        self.assertEqual(events[0]["seed"], seeds[0])

    def test_private_failure_locked(self):
        events = []

        def wrong(task, seed):
            return dict(raw='{"program":"(out 8)"}')

        s.play(
            CONFIG | dict(worlds=1, workers=1, generations=1),
            MISSION,
            wrong,
            events.append,
        )
        self.assertEqual(len(events), 5)
        self.assertFalse(events[0]["final"])
        self.assertTrue(events[1]["final"])
        self.assertEqual(
            [a["receipt"]["error"] for a in events[2:]], ["held-out failure"] * 3
        )

    def test_retry_and_inherited_state(self):
        observed = []
        free = s.open_goal("Keep increasing your own counter.", [7])

        def client(prompt, seed):
            observed.append(prompt)
            if len(observed) == 1:
                return dict(raw='{"program":"(get 5000)"}')
            return dict(raw='{"program":"(put 0 (+ (get 0) 1))"}')

        rows = []
        out = s.play(
            CONFIG | dict(worlds=1),
            free,
            client,
            rows.append,
            initial=World((7,) + (0,) * 4095, ("3",) + (None,) * 4095),
        )
        self.assertEqual(len(rows), 5)
        self.assertTrue(all(r["receipt"]["passed"] is None for r in rows))
        self.assertIn("5000", observed[1])
        self.assertNotIn("5000", observed[2])
        self.assertEqual(out[0].cells[0], 11)

    def test_open_prompt_bounds(self):
        for text, vector in [
            ("", []),
            ("X" * 769, []),
            ("test\x1b", []),
            ("yes", [True]),
            ("task", [1] * 33),
        ]:
            with self.subTest(length=len(text)), self.assertRaises(Refused):
                s.open_goal(text, vector)

    def test_continuation_targets_stay_private(self):
        example = MISSION["steps"][0] | dict(expected=[91181919])
        self.assertNotIn("91181919", s.prompt(World(), example, ""))
        control = MISSION["steps"][1] | dict(expected=[91181919])
        self.assertIn("91181919", s.prompt(World(), control, ""))
