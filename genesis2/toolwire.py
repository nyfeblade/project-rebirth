"""Guest-side state machine for native Claude Code MCP transactions."""

import hashlib
import json
from pathlib import Path

if __package__:
    from .profiles import ensure, launch, builtin, answer, render, task_match
    from .mcp import tool

    TOOL_SCHEMA = tool()["inputSchema"]
    MCP_SOURCE = ""

NAME = "mcp__genesis__step"
ACK = '{"complete":true}'
RELAY = "/tmp/genesis.py"


def same_schema(actual, expected):
    # Python dict equality conflates False with 0 and True with 1.
    return json.dumps(actual, sort_keys=True, allow_nan=False) == json.dumps(
        expected, sort_keys=True, allow_nan=False
    )


def tool_command(profile, port, steps):
    ensure(profile == builtin("claude") and type(steps) is int and 1 <= steps <= 10)
    cmd, extra = launch(profile, port)
    cmd[cmd.index("--max-turns") + 1] = str(steps + 1)
    config = dict(
        mcpServers=dict(
            genesis=dict(
                command="/usr/local/bin/python3",
                args=["-I", RELAY, str(port), str(steps)],
            )
        )
    )
    cmd += ["--mcp-config", json.dumps(config), "--allowedTools", NAME]
    return cmd, extra | dict(ENABLE_TOOL_SEARCH="false")


def write_relay():
    ensure(MCP_SOURCE, "missing guest relay")
    with Path(RELAY).open("x", encoding="utf-8") as f:
        f.write(MCP_SOURCE)


def block(msg, role, kind):
    ensure(type(msg) is dict and msg.get("role") == role)
    content = msg.get("content")
    ensure(
        type(content) is list
        and len(content) == 1
        and type(content[0]) is dict
        and content[0].get("type") == kind
    )
    return content[0]


def native_receipt(pair, identifier, program, receipt):
    use = block(pair[0], "assistant", "tool_use")
    ensure(
        use.get("id") == identifier
        and use.get("name") == NAME
        and use.get("input") == dict(program=program),
        "unissued tool call",
    )
    item = block(pair[1], "user", "tool_result")
    ensure(
        item.get("tool_use_id") == identifier
        and item.get("is_error", False) is (not receipt["ok"]),
        "wrong tool receipt",
    )
    expected = json.dumps(receipt, separators=(",", ":"))
    content = item.get("content")
    if type(content) is list:
        ensure(content == [dict(type="text", text=expected)], "tool receipt changed")
    else:
        ensure(content == expected, "tool receipt changed")
    return hashlib.sha256(expected.encode()).hexdigest()


class ToolExchange:
    protocol = "messages"
    routes = ("/v1/messages", "/v1/messages?beta=true")

    def __init__(self, task, steps, send, receive):
        self.task = task
        self.steps = steps
        self.send = send
        self.receive = receive
        self.failed = False
        self.history = []
        self.program = None
        self.done = False

    def post(self, path, body):
        try:
            ensure(not self.failed and not self.done)
            if path == "/step":
                return self.dispatch(body)
            ensure(path in self.routes)
            return self.messages(body)
        except Exception:
            self.failed = True
            raise

    def dispatch(self, body):
        ensure(
            self.program is not None and body == dict(program=self.program),
            "unexpected MCP dispatch",
        )
        i = len(self.history) + 1
        self.send(dict(kind="call", index=i, program=self.program))
        reply = self.receive()
        ensure(reply.get("kind") == "observation")
        # Only the host can shorten the session. Still require the final return
        # trip, native transcript and process exit for this exact action count.
        if reply.get("end") is True:
            self.steps = i
        value = reply["value"]
        self.history.append((f"toolu_genesis_{i}", self.program, value))
        self.program = None
        return "application/json", json.dumps(value).encode("ascii")

    def validate_history(self, body):
        tools = body.get("tools")
        ensure(
            type(tools) is list
            and len(tools) == 1
            and type(tools[0]) is dict
            and tools[0].get("name") == NAME
            and same_schema(tools[0].get("input_schema"), TOOL_SCHEMA),
            "unexpected tools",
        )
        turns = body.get("messages")
        count = len(self.history)
        ensure(
            type(turns) is list and len(turns) == 1 + 2 * count, "unexpected history"
        )
        task_match("messages", dict(messages=turns[:1]), self.task)
        digest = None
        for i, record in enumerate(self.history):
            digest = native_receipt(turns[1 + 2 * i : 3 + 2 * i], *record)
        return digest

    def messages(self, body):
        ensure(self.program is None and body.get("stream") is True)
        count = len(self.history)
        digest = self.validate_history(body)
        if count:
            self.send(dict(kind="returned", index=count, sha256=digest))
        if count == self.steps:
            self.done = True
            return render(self.protocol, ACK, True, 0, 0)
        index = count + 1
        reply = self.approve(index)
        return self.issue(index, reply)

    def approve(self, index):
        ensure(
            self.program is None
            and len(self.history) + 1 == index
            and index <= self.steps
        )
        self.send(
            dict(
                kind="infer",
                index=index,
                task=hashlib.sha256(self.task.encode()).hexdigest(),
            )
        )
        reply = self.receive()
        ensure(
            reply.get("kind") == "dispatch"
            and reply.get("index") == index
            and type(reply.get("program")) is str
        )
        self.program = reply["program"]
        return reply

    def issue(self, index, reply):
        return render(
            "messages",
            self.program,
            True,
            reply["input"],
            reply["output"],
            tool_use=(NAME, f"toolu_genesis_{index}"),
        )

    def result(self, style, data):
        ensure(self.done and not self.failed and style == "claude")
        ensure(
            answer(style, data, turns=self.steps + 1) == ACK,
            "client acknowledgement mismatch",
        )
        return dict(kind="done", steps=self.steps)
