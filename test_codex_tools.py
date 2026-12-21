from copy import deepcopy
import json
import unittest
from genesis2 import toolwire
from genesis2.codexwire import CodexTools, codex_command
from genesis2.profiles import builtin
from genesis2.isolation import Refused
from test_toolwire import TASK, PROGRAM, ORDER, VALUE, ACK

TEXT = json.dumps(VALUE, separators=(",", ":"))
NAMESPACE = "mcp__genesis"
DECL = dict(
    type="namespace",
    name=NAMESPACE,
    tools=[
        dict(
            type="function",
            name="step",
            parameters=dict(
                type="object",
                properties={"program": {"type": "string"}},
                required=["program"],
                additionalProperties=False,
            ),
        )
    ],
)
INITIAL: dict = dict(
    input=[
        dict(type="message", role="user", content=[dict(type="input_text", text=TASK)])
    ],
    stream=True,
    tools=[DECL],
)
CALL = dict(
    type="function_call",
    id="fc_genesis_1",
    call_id="toolu_genesis_1",
    name="step",
    namespace=NAMESPACE,
    status="completed",
    arguments=json.dumps(dict(program=PROGRAM)),
)
RESULT = dict(
    type="function_call_output",
    id="fco_xyz",
    call_id="toolu_genesis_1",
    output=[
        dict(type="input_text", text="Wall time: 0.01 seconds\nOutput:"),
        dict(type="input_text", text=TEXT),
    ],
)
FINAL: dict = INITIAL | dict(input=INITIAL["input"] + [CALL, RESULT])
ITEM = dict(
    type="mcp_tool_call",
    id="x",
    server="genesis",
    tool="step",
    arguments=dict(program=PROGRAM),
    result=None,
    error=None,
    status="in_progress",
)
END: list[dict] = [
    dict(type="thread.started", thread_id="thread"),
    dict(type="turn.started"),
    dict(type="item.started", item=ITEM),
    dict(
        type="item.completed",
        item=ITEM
        | dict(
            status="completed",
            result=dict(
                content=[dict(type="text", text=TEXT)], structured_content=None
            ),
        ),
    ),
    dict(type="item.completed", item=dict(type="agent_message", text=ACK, id="final")),
    dict(
        type="turn.completed",
        usage=dict(
            input_tokens=12,
            output_tokens=8,
            cached_input_tokens=0,
            cache_write_input_tokens=0,
            reasoning_output_tokens=0,
        ),
    ),
]
PATH = "/v1/responses"


def lines(events):
    return b"".join(json.dumps(e).encode() + b"\n" for e in events)


class CodexDispatch(unittest.TestCase):
    def new(self):
        self.sent = []
        replies = iter([ORDER, dict(kind="observation", value=VALUE)])
        return CodexTools(TASK, 1, self.sent.append, lambda: next(replies))

    def called(self):
        ex = self.new()
        mime, payload = ex.post(PATH, INITIAL)
        self.assertIn(b"function_call_arguments.delta", payload)
        self.assertIn(b"mcp__genesis", payload)
        self.assertNotIn(b"view_image", payload)
        ex.post("/step", dict(program=PROGRAM))
        return ex

    def test_roundtrip(self):
        ex = self.called()
        ex.post(PATH, FINAL)
        self.assertEqual(ex.result("codex", lines(END)), dict(kind="done", steps=1))
        self.assertEqual([x["kind"] for x in self.sent], ["infer", "call", "returned"])

    def test_non_genesis(self):
        for tools in [
            [],
            [DECL, DECL],
            [DECL, dict(type="function", name="exec_command")],
            [DECL | dict(name="mcp__unexpected")],
            [DECL | dict(tools=[])],
        ]:
            ex = self.new()
            with self.assertRaises(Refused):
                ex.post(PATH, INITIAL | dict(tools=tools))
            self.assertEqual(self.sent, [])

    def test_history(self):
        for pos, changes in [
            (-2, dict(arguments='{"program":"wrong"}')),
            (-2, dict(namespace="mcp__external")),
            (-1, dict(call_id="x")),
            (-1, dict(output=[])),
            (-1, dict(output=[{}, {}])),
            (-3, dict(role="assistant")),
        ]:
            body = deepcopy(FINAL)
            body["input"][pos].update(changes)
            with self.assertRaises(Refused):
                self.called().post(PATH, body)
            self.assertEqual(len(self.sent), 2)

    def test_unexpected_client_action(self):
        ex = self.called()
        ex.post(PATH, FINAL)
        for order in [
            END[:3] + END[2:],
            END[:2] + END[4:],
            END[:-1],
            END + [dict(type="extra")],
        ]:
            with self.assertRaises(Refused):
                ex.result("codex", lines(order))
        for index, updates in [
            (2, dict(tool="oops")),
            (3, dict(result={})),
            (3, dict(status="failed")),
            (4, dict(text="changed")),
        ]:
            data = deepcopy(END)
            data[index]["item"].update(updates)
            with self.assertRaises(Refused):
                ex.result("codex", lines(data))

    def test_command(self):
        cmd, env = codex_command(builtin("codex"), 60000, 3)
        self.assertEqual(cmd[-1], "-")
        self.assertIn('mcp_servers.genesis.enabled_tools=["step"]', cmd)
        self.assertIn("mcp_servers.genesis.required=true", cmd)
        self.assertEqual(env["CODEX_HOME"], "/home/genesis/.codex")
        self.assertIn(toolwire.RELAY, " ".join(cmd))

    def test_unexpected_local_declaration(self):
        for extra in (
            dict(
                type="namespace",
                name="goals",
                tools=[dict(type="function", name="other")],
            ),
            dict(type="namespace", name="view_image", tools=[]),
            dict(type="function", name="view_image", tools=[dict(name="shell")]),
        ):
            ex = self.new()
            with self.assertRaises(Refused):
                ex.post(PATH, INITIAL | dict(tools=[DECL, extra]))
            self.assertFalse(self.sent)

    def test_conflicting_codex_success(self):
        ex = self.called()
        ex.post(PATH, FINAL)
        for idx in range(len(END)):
            events = deepcopy(END)
            events[idx]["error"] = "failed"
            with self.assertRaises(Refused):
                ex.result("codex", lines(events))

    def test_nested_conflict(self):
        ex = self.called()
        ex.post(PATH, FINAL)
        for i, change in [
            (-1, dict(item=dict(type="error", severity="error"))),
            (-2, dict(item=END[-2]["item"] | dict(error="failed"))),
            (-1, dict(usage={"error": "failed"})),
        ]:
            events = deepcopy(END)
            events[i].update(change)
            with self.assertRaises(Refused):
                ex.result("codex", lines(events))
