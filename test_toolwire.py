from copy import deepcopy
import hashlib
import json
import unittest

from genesis2.isolation import Refused
from genesis2.mcp import tool
from genesis2.profiles import builtin
from genesis2.toolwire import ToolExchange, tool_command, NAME

TASK = "Use the computer."
PATH = "/v1/messages?beta=true"
PROGRAM = "(out 3)"
ORDER = dict(kind="dispatch", index=1, program=PROGRAM, input=9, output=8)
VALUE = dict(ok=True, output=[3])
ACK = '{"complete":true}'


def messages():
    return dict(
        stream=True,
        messages=[dict(role="user", content=TASK)],
        tools=[dict(name=NAME, input_schema=tool()["inputSchema"])],
    )


def more(value=VALUE):
    body = messages()
    text = json.dumps(value, separators=(",", ":"))
    result: dict = dict(
        type="tool_result",
        tool_use_id="toolu_genesis_1",
        content=[dict(type="text", text=text)],
    )
    if not value["ok"]:
        result.update(is_error=True, content=text)
    body["messages"] += [
        dict(
            role="assistant",
            content=[
                dict(
                    type="tool_use",
                    id="toolu_genesis_1",
                    name=NAME,
                    input=dict(program=PROGRAM),
                )
            ],
        ),
        dict(role="user", content=[result]),
    ]
    return body


class ToolWire(unittest.TestCase):
    def new(self, value=VALUE):
        self.sent = []
        replies = iter([ORDER, dict(kind="observation", value=value)])
        return ToolExchange(TASK, 1, self.sent.append, lambda: next(replies))

    def dispatched(self, value=VALUE):
        ex = self.new(value)
        mime, events = ex.post(PATH, messages())
        self.assertEqual(mime, "text/event-stream")
        self.assertIn(NAME.encode(), events)
        self.assertIn(b"toolu_genesis_1", events)
        self.assertEqual(
            self.sent,
            [
                dict(
                    kind="infer",
                    index=1,
                    task=hashlib.sha256(TASK.encode()).hexdigest(),
                )
            ],
        )
        mime, body = ex.post("/step", dict(program=PROGRAM))
        self.assertEqual(json.loads(body), value)
        self.assertEqual(self.sent[-1], dict(kind="call", index=1, program=PROGRAM))
        return ex

    def test_round_trip(self):
        for value in (VALUE, dict(ok=False, error="division by zero")):
            ex = self.dispatched(value)
            mime, final = ex.post(PATH, more(value))
            self.assertIn(b"end_turn", final)
            self.assertEqual(self.sent[-1]["kind"], "returned")
            result = dict(
                type="result",
                subtype="success",
                num_turns=2,
                is_error=False,
                permission_denials=[],
                result=ACK,
            )
            self.assertEqual(
                ex.result("claude", json.dumps(result).encode()),
                dict(kind="done", steps=1),
            )
            for change in [
                dict(num_turns=1),
                dict(result=""),
                dict(is_error=True),
                dict(permission_denials=[1]),
            ]:
                with self.assertRaises(Refused):
                    ex.result("claude", json.dumps(result | change).encode())

    def test_reject_extra_tool_or_prompt(self):
        primary = messages()
        for diff in [
            dict(messages=[]),
            dict(stream=False),
            dict(tools=[]),
            dict(tools=primary["tools"] + [{"name": "other"}]),
            dict(messages=[dict(role="user", content="other")]),
        ]:
            ex = self.new()
            with self.assertRaises(Refused):
                ex.post(PATH, primary | diff)
            self.assertTrue(ex.failed)
            self.assertEqual(self.sent, [])

    def test_no_extra_or_mismatched_program(self):
        for payload in [dict(program="1"), dict(program=PROGRAM, foo=True)]:
            ex = self.new()
            ex.post(PATH, messages())
            with self.assertRaises(Refused):
                ex.post("/step", payload)
            self.assertEqual(len(self.sent), 1)
        ex = self.dispatched()
        with self.assertRaises(Refused):
            ex.post("/step", dict(program=PROGRAM))
        self.assertEqual(len(self.sent), 2)

    def test_receipt_tamper(self):
        for key in (
            "tool_use_id",
            "content",
            "is_error",
            "type",
            "name",
            "input",
            "id",
        ):
            ex = self.dispatched()
            body = deepcopy(more())
            msg = body["messages"][-2 if key in ("name", "input", "id") else -1]
            msg["content"][0][key] = "wrong"
            with self.assertRaises(Refused):
                ex.post(PATH, body)
            self.assertEqual(len(self.sent), 2)

    def test_no_early_exit(self):
        ex = self.dispatched()
        with self.assertRaises(Refused):
            ex.result("claude", b"{}")

    def test_command(self):
        cmd, env = tool_command(builtin("claude"), 1234, 2)
        self.assertIn(NAME, cmd)
        self.assertEqual(cmd[cmd.index("--tools") + 1], "")
        self.assertEqual(cmd[cmd.index("--max-turns") + 1], "3")
        self.assertEqual(env["ENABLE_TOOL_SEARCH"], "false")
        config = json.loads(cmd[cmd.index("--mcp-config") + 1])
        self.assertEqual(list(config["mcpServers"]), ["genesis"])
        with self.assertRaises(Refused):
            tool_command(builtin("codex"), 100, 1)
