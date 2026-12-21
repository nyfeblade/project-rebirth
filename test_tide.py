import unittest

from genesis2 import team, tide
from genesis2.isolation import Refused


class WorldTest(unittest.TestCase):
    def test_shared_context(self):
        state = {
            "stage": 0,
            "round": 1,
            "files": {"main.c": "int x;"},
            "rows": [],
            "inherited": [],
        }
        a = tide.prompt("Astra", state)
        b = tide.prompt("Gemini", state)
        self.assertEqual(a.split(".", 1)[1], b.split(".", 1)[1])
        self.assertNotIn("Winter.", a)
        self.assertIn("int x;", a)
        state["stage"] = 2
        self.assertTrue(all(s in tide.prompt("Astra", state) for s in tide.BRIEFS[:3]))

    def test_limits(self):
        with self.assertRaises(Refused):
            team.merge({}, {}, {"x.c": "X" * 20000})
        new, lost = team.merge(
            {"x.c": "a"},
            {"x.c": "b"},
            {"x.c": "X" * 20000},
            source_limit=tide.MAX_SOURCE,
            total_limit=58000,
        )
        self.assertEqual(lost, ["x.c"])
        self.assertEqual(len(new["x.c"]), 20000)

    def test_smoke(self):
        class Stub:
            def reset(self):
                pass

            def frame(self, *args):
                return bytes(16000)

        for k in range(len(tide.NAMES)):
            with self.assertRaises(ValueError):
                tide.test(Stub(), k)
