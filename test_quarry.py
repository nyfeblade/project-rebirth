import unittest

from genesis2 import quarry as q


class Quarry(unittest.TestCase):
    def test_cases(self):
        suites = q.scenarios(39)
        self.assertGreaterEqual(len(suites), 12)
        self.assertNotEqual(suites, q.scenarios(91))
        for steps in suites.values():
            for sql, answer in steps:
                self.assertTrue(sql.isascii() and len(sql) < 250)
                self.assertIs(type(answer), list)

    def test_wrong(self):
        from genesis2 import loom

        mem = loom.execute("save(0,'out(0)')", [], bytes(65536))["memory"]
        r = q.grade(mem, 77)
        self.assertFalse(r["passed"])
        self.assertEqual(r["score"], 0)
        self.assertLess(len(q.prompt(mem, [], r, 1, 4000).encode()), 32768)

    def test_response(self):
        from genesis2.quarry_run import Project

        self.assertEqual(Project.convert("```python\nout(7)\n```"), "out(7)")
        self.assertEqual(Project.convert("x" * 5000), "!invalid-response")

    def test_replay_escapes_source(self):
        from genesis2.quarry_watch import page

        dangerous = "</script><script>alert(1)</script>"
        self.assertNotIn(dangerous.encode(), page([{"program": dangerous}]))

    def test_action_is_transactional(self):
        from genesis2.quarry_run import execute

        blank = bytes(65536)
        info, image = execute(blank, {"program": "put(7,12)\nout(1//0)"})
        self.assertEqual(image, blank)
        self.assertFalse(info["ok"])
        self.assertEqual(info["changed"], 0)
        info, image = execute(blank, {"program": "put(7,12)"})
        self.assertEqual(image[7], 12)
        self.assertEqual(info["changed"], 1)
