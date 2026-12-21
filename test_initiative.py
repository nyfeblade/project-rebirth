import json
import unittest

from genesis2 import initiative as plan
from genesis2.isolation import Refused
from genesis2.world import World

QUEUE = {
    "version": 1,
    "tasks": [
        {"goal": "First job", "input": [7]},
        {"goal": "Second job", "input": [91]},
    ],
}


def decision(program, finish):
    return dict(
        raw=json.dumps(dict(program=program, finish=finish)),
        input=3,
        output=10,
        seconds=0.2,
    )


def make_session(**updates):
    return plan.Session(
        dict(dict(queue=QUEUE, steps=5, seed=8, self_direction=True), **updates),
        World(),
        3,
    )


class Initiative(unittest.TestCase):
    def test_validation(self):
        for obj in [
            dict(steps=1),
            dict(steps=11),
            dict(steps=True),
            dict(queue=None),
            dict(seed=False),
            dict(seed=2**31 - 3),
            dict(self_direction=1),
            dict(self_direction=False),
            dict(bad=""),
            dict(queue=dict(version=1, tasks=[])),
        ]:
            with self.subTest(obj=obj), self.assertRaises(Refused):
                make_session(**obj)
        make_session(steps=2, seed=2**31 - 2)
        for raw in [
            "{}",
            '{"program":"1"}',
            '{"program":3,"finish":true}',
            '{"program":"3","finish":0}',
            '{"program":"3","finish":false,"finish":true}',
            '{"program":"1","finish":false,"extra":1}',
            json.dumps(dict(program="1" * 4097, finish=True)),
            json.dumps(dict(program="\n", finish=True)),
        ]:
            with self.subTest(raw=raw[:44]), self.assertRaises(Refused):
                plan.parse(raw)
        self.assertEqual(plan.parse('{"finish":true,"program":"0"}'), ("0", True))

    def test_pending_and_advancement(self):
        s = make_session()
        self.assertEqual(s.index, 1)
        self.assertIn("First job", s.task())
        self.assertNotIn("Second job", s.task())
        self.assertIn("finish", s.task())
        self.assertNotIn("one string field", s.task())
        e, v = s.accept(decision("(store 410 (out (in 0)))", False))
        self.assertTrue(v["ok"])
        self.assertFalse(e["advanced"])
        self.assertFalse(s.done)
        self.assertEqual(e["step"], 0)
        self.assertEqual(e["turn"], 1)
        self.assertEqual(e["seed"], 8)
        self.assertEqual(s.index, 2)
        self.assertIn("410..", s.task())
        self.assertIn("First job", s.task())
        e, v = s.accept(decision("(do (put 410 0) (/ 1 0))", True))
        self.assertFalse(v["ok"])
        self.assertTrue(e["finish"])
        self.assertFalse(e["advanced"])
        self.assertIn("First job", s.task())
        self.assertIn("zero", s.task())
        self.assertEqual(s.world.cells[410], 40)
        e, v = s.accept(decision("(call 410)", True))
        self.assertTrue(e["advanced"])
        self.assertEqual(e["turn"], 3)
        self.assertEqual(v["output"], [7])
        self.assertNotIn("First job", s.task())
        self.assertNotIn("Last output", s.task())
        self.assertIn("Second job", s.task())
        self.assertIn("410..", s.task())
        self.assertNotIn("Last program", s.task())
        e, v = s.accept(decision("(call 410)", True))
        self.assertEqual(e["turn"], 1)
        self.assertEqual(e["step"], 1)
        self.assertEqual(e["seed"], 11)
        self.assertEqual(v["output"], [91])
        self.assertEqual(e["receipt"]["reused"][0]["authors"], ["1"])
        self.assertIsNone(e["receipt"]["passed"])
        self.assertTrue(s.done)
        self.assertEqual(
            s.summary(),
            dict(reason="declared", actions=4, declared=2, goals=2, unstarted=0),
        )
        with self.assertRaises(Refused):
            s.task()
        with self.assertRaises(Refused):
            s.accept(decision("1", True))

    def test_spends_cap(self):
        for finish in (True, False):
            s = make_session(steps=2)
            s.accept(decision("1", finish))
            with self.assertRaises(Refused):
                s.summary()
            s.accept(decision("(/ 1 0)", True))
            self.assertEqual(
                s.summary(),
                dict(
                    reason="limit",
                    actions=2,
                    declared=int(finish),
                    goals=2,
                    unstarted=int(not finish),
                ),
            )
        s = make_session(steps=2)
        s.accept(decision("2", True))
        s.accept(decision("3", True))
        self.assertEqual(s.summary()["reason"], "declared")
