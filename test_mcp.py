import io
import json
import subprocess
import sys
import unittest
from unittest.mock import Mock

from genesis2 import mcp as m
from genesis2 import endpoint as e


def message(method, id=1, **params):
    obj = {"jsonrpc": "2.0", "method": method, "params": params}
    if id is not None:
        obj["id"] = id
    return obj


def handshake(version="2025-11-25"):
    return [
        message(
            "initialize",
            protocolVersion=version,
            capabilities={},
            clientInfo={"name": "qa", "version": "0"},
        ),
        message("notifications/initialized", None),
    ]


def call(program, id=4):
    return message("tools/call", id, name="step", arguments=dict(program=program))


def transcript(rows):
    return b"".join(json.dumps(row).encode() + b"\n" for row in rows)


class Protocol(unittest.TestCase):
    def new(self, budget=3):
        self.handler = Mock(return_value={"ok": True, "output": [5]})
        self.server = m.Server(self.handler, budget, "Only Genesis")
        return self.server

    def ready(self, budget=3):
        s = self.new(budget)
        for req in handshake():
            s.handle(req)
        return s

    def test_negotiation(self):
        for version in m.VERSIONS:
            s = self.new()
            hello, ready = handshake(version)
            initial = s.handle(hello)
            self.assertEqual(initial["result"]["protocolVersion"], version)
            self.assertEqual(set(initial["result"]["capabilities"]), {"tools"})
            self.assertIsNone(s.handle(ready))
            tools = s.handle(message("tools/list", 2))["result"]["tools"]
            self.assertEqual([t["name"] for t in tools], ["step"])
            self.assertFalse(tools[0]["inputSchema"]["additionalProperties"])
            self.assertEqual(s.handle(message("ping", 3))["result"], {})

    def test_no_side_effect_before_ready(self):
        s = self.new()
        for req in [call("1"), message("notifications/initialized", None), call("2")]:
            s.handle(req)
        s.handle(handshake()[0])
        self.assertIn("error", s.handle(call("3", 5)))
        self.handler.assert_not_called()

    def test_refuse_unknown_and_notifications(self):
        s = self.ready()
        self.assertIsNone(s.handle(call("x", None)))
        for i, msg in enumerate(
            [
                message("tools/run"),
                message("tools/call", name="bash", arguments={"program": "1"}),
                message(
                    "tools/call", name="step", arguments={"program": "x", "file": "x"}
                ),
                call(1),
                call("x" * 4097),
                call("x", True),
                message("initialize"),
                message("tools/call", name="step", arguments={}),
            ],
            start=10,
        ):
            if type(msg["id"]) is not bool:
                msg["id"] = i
            with self.subTest(method=msg["method"]):
                self.assertIn("error", s.handle(msg))
        self.handler.assert_not_called()

    def test_cap_and_response(self):
        s = self.ready(1)
        result = s.handle(call("0", "first"))
        self.assertEqual(result["id"], "first")
        self.assertTrue(json.loads(result["result"]["content"][0]["text"])["ok"])
        self.assertIn("error", s.handle(call("1", 5)))
        self.handler.assert_called_once_with("0")

    def test_framing(self):
        s = self.new()
        out = io.BytesIO()
        s.serve(
            io.BytesIO(
                b'invalid\n{"id":1,"id":2}\n'
                + transcript(handshake() + [call("2")])
                + b"{}"
            ),
            out,
        )
        rows = list(map(json.loads, out.getvalue().splitlines()))
        self.assertEqual([row["error"]["code"] for row in rows[:2]], [-32700, -32700])
        self.assertEqual(rows[2]["id"], 1)
        self.assertEqual(rows[3]["id"], 4)
        self.handler.assert_called_once()

    def test_input_cap(self):
        s = self.new()
        data = io.BytesIO(b"x" * 70000 + b"\n" + transcript(handshake() + [call("1")]))
        out = io.BytesIO()
        s.serve(data, out)
        self.assertLessEqual(data.tell(), 65538)
        self.handler.assert_not_called()

    def test_external_cli(self):
        rows = handshake() + [
            message("tools/list", 2),
            call("(store 55 (+ (in 0) 9))", 3),
            call("(do (put 55 0) (/ 1 0))", 4),
            call("(out (call 55))", 5),
            call("(out 7)", 6),
        ]
        cmd = [
            sys.executable,
            "-m",
            "genesis2",
            "mcp",
            "--input",
            "[17]",
            "--steps",
            "3",
        ]
        first = subprocess.run(
            cmd, input=transcript(rows), capture_output=True, timeout=10
        )
        self.assertEqual(first.returncode, 0, first.stderr)
        results = list(map(json.loads, first.stdout.splitlines()))
        self.assertEqual(len(results), 6)
        self.assertTrue(results[3]["result"]["isError"])
        self.assertEqual(
            json.loads(results[4]["result"]["content"][0]["text"])["output"], [26]
        )
        self.assertIn("error", results[5])
        second = subprocess.run(
            cmd,
            input=transcript(handshake() + [rows[-2]]),
            capture_output=True,
            timeout=10,
        )
        self.assertTrue(json.loads(second.stdout.splitlines()[-1])["result"]["isError"])

    def test_isolated_memory(self):
        a = e.External([5])
        b = e.External([5])
        self.assertTrue(a.step("(put 0 82)")["ok"])
        self.assertEqual(a.step("(out (get 0))")["output"], [82])
        self.assertEqual(b.step("(out (get 0))")["output"], [0])

    def test_malformed_requests_cannot_dispatch(self):
        s = self.ready()
        for i, item in enumerate(
            [
                call("1") | {"result": {}},
                call("1") | {"error": {}},
                call("1") | {"other": 1},
                call("1")
                | {"params": dict(name="step", arguments={"program": "1"}, _meta=True)},
                call("1")
                | {"params": dict(name="step", arguments={"program": "1"}, task={})},
            ],
            start=10,
        ):
            with self.subTest(i=i):
                self.assertIn("error", s.handle(item | dict(id=i)))
        self.handler.assert_not_called()

    def test_invalid_lines_and_notifications_consume_frames(self):
        for frame in [
            b"bad\n",
            transcript([message("ping", None)]),
            transcript([message("ping", 5)]),
        ]:
            s = self.new()
            source = io.BytesIO(frame * 2048 + transcript(handshake() + [call("1")]))
            s.serve(source, io.BytesIO())
            self.assertEqual(source.tell(), 2048 * len(frame))
            self.handler.assert_not_called()

    def test_duplicate_call_id(self):
        s = self.ready()
        self.assertIn("result", s.handle(call("1", 2)))
        self.assertIn("error", s.handle(call("1", 2)))
        self.handler.assert_called_once_with("1")
