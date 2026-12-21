import json
import unittest

from genesis2 import antigravity as ag
from genesis2.isolation import Refused


class Antigravity(unittest.TestCase):
    def setUp(self):
        self.start = {
            "event": "init",
            "conversation_id": "x",
            "init": {
                "agent": "genesis-raw",
                "model": ag.MODEL,
                "permission_mode": "strict",
                "tools": ["run_command"],
            },
        }
        self.end = {
            "event": "result",
            "result": {
                "conversation_id": "x",
                "status": "SUCCESS",
                "num_turns": 1,
                "response": "int i;",
                "usage": {"input_tokens": 4, "output_tokens": 3},
            },
        }

    def run_stream(self, *steps):
        return ag.parse(
            b"\n".join(json.dumps(x).encode() for x in [self.start, *steps, self.end])
        )

    def test_success(self):
        self.assertEqual(self.run_stream()["program"], "int i;")

    def test_tool(self):
        with self.assertRaises(Refused):
            self.run_stream(
                {
                    "event": "step_update",
                    "step_update": {"step_type": "tool", "conversation_id": "x"},
                }
            )

    def test_configuration(self):
        for key in ("model", "permission_mode", "agent"):
            with self.subTest(key=key):
                self.setUp()
                self.start["init"][key] = "unexpected"
                with self.assertRaises(Refused):
                    self.run_stream()

    def test_conversation(self):
        self.end["result"]["conversation_id"] = "y"
        with self.assertRaises(Refused):
            self.run_stream()
