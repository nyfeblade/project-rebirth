from copy import deepcopy
import unittest
import json

from genesis2.openwire import OpenTools, open_command
from genesis2.toolwire import TOOL_SCHEMA
from genesis2.profiles import builtin
from genesis2.isolation import Refused
from test_toolwire import TASK, PROGRAM, ORDER, VALUE, ACK
from test_codex_tools import lines

TOOL = "genesis_step"
FUNCTION = dict(name=TOOL, parameters=TOOL_SCHEMA)
REQUEST: dict = dict(
    messages=[dict(role="system", content="local"), dict(role="user", content=TASK)],
    tools=[dict(type="function", function=FUNCTION)],
    stream=True,
)
CALL = dict(
    id="toolu_genesis_1",
    type="function",
    function=dict(
        name=TOOL, arguments=json.dumps(dict(program=PROGRAM), separators=(",", ":"))
    ),
)
TEXT = json.dumps(VALUE, separators=(",", ":"))
RESULT: dict = REQUEST | dict(
    messages=REQUEST["messages"]
    + [
        dict(role="assistant", content="", tool_calls=[CALL]),
        dict(role="tool", tool_call_id=CALL["id"], content=TEXT),
    ]
)
PHASES: list[dict] = [
    dict(type="step_start", part=dict(type="step-start")),
    dict(
        type="tool_use",
        part=dict(
            type="tool",
            tool=TOOL,
            callID=CALL["id"],
            state=dict(
                input=dict(program=PROGRAM),
                output=TEXT,
                status="completed",
                metadata=dict(truncated=False),
            ),
        ),
    ),
    dict(type="step_finish", part=dict(type="step-finish", reason="tool-calls")),
    dict(type="step_start", part=dict(type="step-start")),
    dict(type="text", part=dict(type="text", text=ACK)),
    dict(type="step_finish", part=dict(type="step-finish", reason="stop")),
]
for event in PHASES:
    event["sessionID"] = "session"
    event["part"]["sessionID"] = "session"
PATH = "/v1/chat/completions"


class OpenDispatch(unittest.TestCase):
    def new(self):
        self.sent = []
        replies = iter([ORDER, dict(kind="observation", value=VALUE)])
        return OpenTools(TASK, 1, self.sent.append, lambda: next(replies))

    def dispatch(self):
        ex = self.new()
        _, raw = ex.post(PATH, REQUEST)
        self.assertIn(TOOL.encode(), raw)
        self.assertIn(b"tool_calls", raw)
        ex.post("/step", dict(program=PROGRAM))
        return ex

    def test_native(self):
        ex = self.dispatch()
        ex.post(PATH, RESULT)
        self.assertEqual(
            ex.result("opencode", lines(PHASES)), dict(kind="done", steps=1)
        )
        self.assertEqual([s["kind"] for s in self.sent], ["infer", "call", "returned"])

    def test_bad_tool(self):
        for tools in [
            [],
            REQUEST["tools"] * 2,
            [dict(type="function", function=FUNCTION | dict(name="bad"))],
        ]:
            ex = self.new()
            with self.assertRaises(Refused):
                ex.post(PATH, REQUEST | dict(tools=tools))
            self.assertEqual(self.sent, [])

    def test_bad_history(self):
        for pos, updates in [
            (-2, dict(tool_calls=[])),
            (-2, dict(content="other")),
            (-1, dict(content="different")),
            (-1, dict(tool_call_id="abc")),
            (-3, dict(content="new task")),
        ]:
            ex = self.dispatch()
            body = deepcopy(RESULT)
            body["messages"][pos].update(updates)
            with self.assertRaises(Refused):
                ex.post(PATH, body)
            self.assertEqual(len(self.sent), 2)

    def test_result_events(self):
        ex = self.dispatch()
        ex.post(PATH, RESULT)
        for pos, updates in [
            (1, dict(callID="other")),
            (1, dict(state={})),
            (2, dict(reason="stop")),
            (4, dict(text="other")),
        ]:
            bad = deepcopy(PHASES)
            bad[pos]["part"].update(updates)
            with self.assertRaises(Refused):
                ex.result("opencode", lines(bad))

    def test_command(self):
        cmd, env = open_command(builtin("opencode"), 123, 2)
        settings = json.loads(env["OPENCODE_CONFIG_CONTENT"])
        self.assertEqual(settings["permission"], {"*": "deny", TOOL: "allow"})
        self.assertEqual(list(settings["mcp"]), ["genesis"])
        self.assertIn("--pure", cmd)

    def test_contradictory_success(self):
        ex = self.dispatch()
        ex.post(PATH, RESULT)
        data = deepcopy(PHASES)
        data[1]["part"]["state"]["error"] = "failed"
        with self.assertRaises(Refused):
            ex.result("opencode", lines(data))
        for pos in range(len(PHASES)):
            bad = deepcopy(PHASES)
            bad[pos]["part"]["type"] = "unexpected"
            with self.assertRaises(Refused):
                ex.result("opencode", lines(bad))

    def test_session_confusion(self):
        ex = self.dispatch()
        ex.post(PATH, RESULT)
        for key in ["", None, "different"]:
            for nested in [False, True]:
                events = deepcopy(PHASES)
                (events[2]["part"] if nested else events[2])["sessionID"] = key
                with self.assertRaises(Refused):
                    ex.result("opencode", lines(events))
