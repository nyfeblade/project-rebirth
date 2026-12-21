"""Pinned OpenCode Chat Completions tool loop inside a supervised guest."""

import hashlib
import json

if __package__:
    from .profiles import builtin, ensure, launch, parse_line, task_match
    from .toolwire import ACK, RELAY, TOOL_SCHEMA, ToolExchange, same_schema


OPEN_NAME = "genesis_step"


def open_command(profile, port, steps):
    ensure(profile == builtin("opencode") and type(steps) is int and 1 <= steps <= 10)
    cmd, env = launch(profile, port)
    cfg = json.loads(env["OPENCODE_CONFIG_CONTENT"])
    cfg["permission"] = {"*": "deny", OPEN_NAME: "allow"}
    cfg["mcp"] = dict(
        genesis=dict(
            type="local",
            command=["/usr/local/bin/python3", "-I", RELAY, str(port), str(steps)],
            enabled=True,
        )
    )
    env["OPENCODE_CONFIG_CONTENT"] = json.dumps(cfg)
    return cmd, env


def open_call(key, program):
    return dict(
        id=key,
        type="function",
        function=dict(
            name=OPEN_NAME,
            arguments=json.dumps(dict(program=program), separators=(",", ":")),
        ),
    )


def open_receipt(pair, key, program, value):
    assistant, result = pair
    ensure(
        assistant
        == dict(role="assistant", content="", tool_calls=[open_call(key, program)]),
        "unissued tool call",
    )
    text = json.dumps(value, separators=(",", ":"))
    ensure(
        result == dict(role="tool", tool_call_id=key, content=text),
        "wrong tool observation",
    )
    return hashlib.sha256(text.encode()).hexdigest()


def open_event(rows, key, program, receipt):
    ensure([r.get("type") for r in rows] == ["step_start", "tool_use", "step_finish"])
    tool = rows[1].get("part")
    ensure(
        type(tool) is dict
        and tool.get("callID") == key
        and tool.get("type") == "tool"
        and tool.get("tool") == OPEN_NAME
    )
    state = tool.get("state")
    ensure(type(state) is dict and state.get("input") == dict(program=program))
    if receipt["ok"]:
        ensure("error" not in state)
        meta = state.get("metadata")
        ensure(
            type(meta) is dict
            and meta.get("truncated") is False
            and state.get("status") == "completed"
        )
        out = state.get("output")
    else:
        ensure(state.get("status") == "error" and "output" not in state)
        out = state.get("error")
    ensure(out == json.dumps(receipt, separators=(",", ":")), "OpenCode event changed")
    end = rows[2].get("part")
    ensure(type(end) is dict and end.get("reason") == "tool-calls")


class OpenTools(ToolExchange):
    protocol = "chat"
    routes = ("/v1/chat/completions",)

    def validate_history(self, body):
        tools = body.get("tools")
        ensure(
            type(tools) is list
            and len(tools) == 1
            and type(tools[0]) is dict
            and tools[0].get("type") == "function"
        )
        fn = tools[0].get("function")
        ensure(
            type(fn) is dict
            and fn.get("name") == OPEN_NAME
            and same_schema(fn.get("parameters"), TOOL_SCHEMA),
            "unexpected OpenCode tools",
        )
        rows = body.get("messages")
        count = len(self.history)
        ensure(type(rows) is list and len(rows) > count * 2)
        prefix = rows[: len(rows) - count * 2]
        ensure(all(type(r) is dict and r.get("role") == "system" for r in prefix[:-1]))
        task_match("chat", dict(messages=prefix), self.task)
        digest = None
        for i, record in enumerate(self.history):
            start = len(prefix) + i * 2
            digest = open_receipt(rows[start : start + 2], *record)
        return digest

    def issue(self, index, reply):
        frames = []
        tool = open_call(f"toolu_genesis_{index}", self.program) | dict(index=0)
        for delta, finish in [
            (dict(role="assistant", tool_calls=[tool]), None),
            ({}, "tool_calls"),
        ]:
            frame = dict(
                id=f"chatcmpl-genesis-{index}",
                object="chat.completion.chunk",
                created=1,
                model="local",
                choices=[dict(index=0, delta=delta, finish_reason=finish)],
            )
            frames.append("data: " + json.dumps(frame) + "\n\n")
        return "text/event-stream", ("".join(frames) + "data: [DONE]\n\n").encode(
            "ascii"
        )

    def result(self, style, data):
        ensure(self.done and not self.failed and style == "opencode")
        rows = [parse_line(line) for line in data.splitlines() if line.strip()]
        ensure(len(rows) == 3 * (self.steps + 1), "unexpected OpenCode events")
        kinds = {
            "step_start": "step-start",
            "tool_use": "tool",
            "text": "text",
            "step_finish": "step-finish",
        }
        sid = rows[0].get("sessionID")
        ensure(type(sid) is str and 1 <= len(sid) <= 256, "missing client session")
        for row in rows:
            part = row.get("part")
            ensure(
                row.get("sessionID") == sid
                and type(part) is dict
                and part.get("sessionID") == sid,
                "mixed client sessions",
            )
            ensure(
                type(row.get("type")) is str
                and row["type"] in kinds
                and type(part) is dict
                and part.get("type") == kinds[row["type"]]
                and "error" not in row
                and "error" not in part,
                "conflicting OpenCode event",
            )
        for i, record in enumerate(self.history):
            open_event(rows[3 * i : 3 * i + 3], *record)
        final = rows[-3:]
        ensure([r.get("type") for r in final] == ["step_start", "text", "step_finish"])
        ensure(all(type(r.get("part")) is dict for r in final))
        ensure(
            final[1]["part"].get("text") == ACK
            and final[2]["part"].get("reason") == "stop",
            "OpenCode acknowledgement mismatch",
        )
        return dict(kind="done", steps=self.steps)
