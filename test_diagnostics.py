import json
import unittest
from genesis2 import diagnostics
from genesis2.machine import execute
from genesis2.world import World, submit
from genesis2.isolation import Refused


def explain(program):
    reply = dict(raw=json.dumps(dict(program=program)))
    _, r = submit(World(), dict(role="open", input=[]), reply["raw"], "1")
    return diagnostics.feedback(reply, r)


class DiagnosticTests(unittest.TestCase):
    def test_unknown_operator_position(self):
        msg = explain("(out (+ x0 (abs 4)))")
        self.assertIn("abs", msg)
        self.assertIn("byte 12", msg)
        self.assertIn("unknown", msg.lower())

    def test_actionable_arity(self):
        msg = explain("(do (put 1 2) (out 1 2))")
        self.assertIn("out expects 1", msg)
        self.assertIn("got 2", msg)
        self.assertIn("byte 15", msg)

    def test_sequence(self):
        msg = explain(" (out 42) (out 11)")
        self.assertIn("(do", msg)
        self.assertIn("byte 10", msg)

    def test_machine_compatible(self):
        cases = [
            "",
            "()",
            "(out 1",
            "(set x256 7)",
            "(put 7)",
            "1 2",
            "(bad 7)",
            "(do 1 (set 3 4))",
        ]
        for p in cases:
            with self.subTest(source=p):
                self.assertIn(execute(p)["error"], explain(p))

    def test_runtime(self):
        self.assertIn("input index", explain("(out (in 0))"))
        self.assertIn("stored", explain("(call 100)"))
        self.assertIn("division by zero", explain("(/ 3 0)"))

    def test_truncated_response(self):
        self.assertIn(
            "512",
            diagnostics.feedback(
                dict(raw='{"program":"1', output=512),
                dict(error="invalid wire JSON", output=[], locked=False),
            ),
        )
        self.assertNotIn(
            "512",
            diagnostics.feedback(
                dict(raw='{"program":"1', output=3),
                dict(error="invalid wire JSON", output=[], locked=False),
            ),
        )

    def test_no_private_feedback(self):
        with self.assertRaises(Refused):
            diagnostics.feedback(
                dict(raw="{}"), dict(error="held-out failure", locked=True)
            )

    def test_bounded(self):
        for source in [
            "(" + ("a" * 4094) + ")",
            "\x1btest",
            "(out " + ("x" * 4096) + ")",
            "\ud888",
        ]:
            msg = explain(source)
            self.assertTrue(msg.isascii())
            self.assertNotIn("\x1b", msg)
            self.assertLessEqual(len(msg), 900)
