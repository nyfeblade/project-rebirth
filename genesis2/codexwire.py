"""Guest Responses adapter. Only a broker-approved Genesis call can be emitted."""

import hashlib
import json
import re

if __package__:
    from .profiles import answer, builtin, ensure, launch, parse_line, task_match
    from .toolwire import ACK, RELAY, ToolExchange, same_schema

NAMESPACE = "mcp__genesis"
# Pinned Codex still advertises these names. No definitions go to the model.
LOCAL_DECLARATIONS = {
    "list_mcp_resources",
    "list_mcp_resource_templates",
    "read_mcp_resource",
    "message_user",
    "view_image",
    "goals",
}


def codex_command(profile, port, steps):
    ensure(profile == builtin("codex") and type(steps) is int and 1 <= steps <= 10)
    cmd, env = launch(profile, port)
    settings = dict(
        command="/usr/local/bin/python3",
        args=["-I", RELAY, str(port), str(steps)],
        enabled_tools=["step"],
        required=True,
        default_tools_approval_mode="approve",
    )
    for field, value in settings.items():
        cmd[-1:-1] = ["-c", f"mcp_servers.genesis.{field}=" + json.dumps(value)]
    return cmd, env


def validate_codex_tools(tools):
    ensure(type(tools) is list and 1 <= len(tools) <= len(LOCAL_DECLARATIONS) + 1)
    names = set()
    for obj in tools:
        ensure(type(obj) is dict and type(obj.get("name")) is str)
        name = obj["name"]
        ensure(name not in names, "duplicate tool")
        names.add(name)
        if name in LOCAL_DECLARATIONS:
            allowed = {
                "message_user": ["request_user_input"],
                "goals": ["create_goal", "get_goal", "update_goal"],
            }.get(name)
            if allowed:
                children = obj.get("tools")
                ensure(
                    obj.get("type") == "namespace"
                    and type(children) is list
                    and all(
                        type(t) is dict
                        and t.get("type") == "function"
                        and "tools" not in t
                        for t in children
                    )
                    and [t.get("name") for t in children] == allowed,
                    "changed built-in namespace",
                )
            else:
                ensure(
                    obj.get("type") == "function" and "tools" not in obj,
                    "changed built-in declaration",
                )
            continue
        ensure(
            name == NAMESPACE and obj.get("type") == "namespace", "unexpected namespace"
        )
        children = obj.get("tools")
        ensure(
            type(children) is list and len(children) == 1 and type(children[0]) is dict
        )
        fn = children[0]
        ensure(
            fn.get("type") == "function"
            and fn.get("name") == "step"
            and same_schema(
                fn.get("parameters"),
                dict(
                    type="object",
                    properties={"program": dict(type="string")},
                    required=["program"],
                    additionalProperties=False,
                ),
            ),
            "unexpected step declaration",
        )
    ensure(NAMESPACE in names, "missing MCP namespace")


def function_response(index, program, reply):
    chunks = []

    def send(kind, **fields):
        chunks.append(
            "event: "
            + kind
            + "\ndata: "
            + json.dumps(dict(type=kind, **fields))
            + "\n\n"
        )

    call = dict(
        type="function_call",
        id=f"fc_genesis_{index}",
        call_id=f"toolu_genesis_{index}",
        namespace=NAMESPACE,
        name="step",
        arguments="",
        status="in_progress",
    )
    resp: dict = dict(
        id=f"resp_genesis_{index}",
        object="response",
        status="in_progress",
        output=[],
        model="gpt-5.4",
    )
    send("response.created", response=resp)
    send("response.output_item.added", output_index=0, item=call)
    payload = json.dumps(dict(program=program))
    send(
        "response.function_call_arguments.delta",
        output_index=0,
        item_id=call["id"],
        delta=payload,
    )
    send(
        "response.function_call_arguments.done",
        output_index=0,
        item_id=call["id"],
        arguments=payload,
    )
    call.update(arguments=payload, status="completed")
    send("response.output_item.done", output_index=0, item=call)
    resp.update(
        status="completed",
        output=[call],
        usage=dict(
            input_tokens=reply["input"],
            output_tokens=reply["output"],
            total_tokens=reply["input"] + reply["output"],
        ),
    )
    send("response.completed", response=resp)
    return "text/event-stream", "".join(chunks).encode("ascii")


def codex_receipt(pair, index, identifier, program, receipt):
    call, out = pair
    ensure(type(call) is dict and type(out) is dict)
    ensure(
        call
        == dict(
            type="function_call",
            id=f"fc_genesis_{index}",
            call_id=identifier,
            name="step",
            namespace=NAMESPACE,
            status="completed",
            arguments=json.dumps(dict(program=program)),
        ),
        "unissued tool call",
    )
    ensure(
        out.get("type") == "function_call_output" and out.get("call_id") == identifier,
        "wrong call id",
    )
    parts = out.get("output")
    ensure(type(parts) is list and len(parts) == 2 and type(parts[0]) is dict)
    timing = parts[0].get("text")
    ensure(
        parts[0].get("type") == "input_text"
        and type(timing) is str
        and len(timing) <= 128
        and re.fullmatch(r"Wall time: [0-9]+(?:\.[0-9]+)? seconds\nOutput:", timing),
        "unexpected tool timing",
    )
    expected = json.dumps(receipt, separators=(",", ":"))
    ensure(
        parts[1] == dict(type="input_text", text=expected), "changed MCP observation"
    )
    return hashlib.sha256(expected.encode()).hexdigest()


class CodexTools(ToolExchange):
    protocol = "responses"
    routes = ("/v1/responses",)

    def validate_history(self, body):
        validate_codex_tools(body.get("tools"))
        rows = body.get("input")
        count = len(self.history)
        ensure(type(rows) is list and len(rows) > 2 * count, "incomplete history")
        prefix = rows[: len(rows) - 2 * count]
        ensure(
            all(
                type(r) is dict
                and r.get("type") == "message"
                and r.get("role") in ("developer", "system", "user")
                for r in prefix
            ),
            "extra client action",
        )
        task_match("responses", dict(input=prefix), self.task)
        digest = None
        for i, record in enumerate(self.history):
            offset = len(prefix) + 2 * i
            digest = codex_receipt(rows[offset : offset + 2], i + 1, *record)
        return digest

    def issue(self, index, reply):
        return function_response(index, self.program, reply)

    def result(self, style, data):
        ensure(self.done and not self.failed and style == "codex")
        rows = [parse_line(line) for line in data.splitlines() if line.strip()]
        fields = {
            "thread.started": {"type", "thread_id"},
            "turn.started": {"type"},
            "turn.completed": {"type", "usage"},
            "item.started": {"type", "item"},
            "item.completed": {"type", "item"},
        }
        ensure(
            all(
                type(r.get("type")) is str and set(r) == fields.get(r["type"])
                for r in rows
            ),
            "unexpected Codex event fields",
        )
        ensure(
            rows
            and rows[0]["type"] == "thread.started"
            and type(rows[0]["thread_id"]) is str
            and rows[0]["thread_id"]
        )
        ensure(rows[-1]["type"] == "turn.completed")
        usage = rows[-1]["usage"]
        ensure(
            type(usage) is dict
            and set(usage)
            == {
                "input_tokens",
                "output_tokens",
                "cached_input_tokens",
                "cache_write_input_tokens",
                "reasoning_output_tokens",
            }
            and all(type(n) is int and n >= 0 for n in usage.values()),
            "unexpected usage",
        )
        if len(rows) > 1 and rows[1].get("type") == "item.completed":
            item = rows.pop(1).get("item")
            ensure(
                type(item) is dict
                and set(item) == {"type", "message", "severity", "id"}
                and type(item["message"]) is str
                and type(item["id"]) is str
                and item.get("type") == "error"
                and item.get("severity") == "warning"
            )
        ensure(len(rows) == 4 + 2 * self.steps, "unexpected Codex event count")
        ids = set()
        for i, (_, program, receipt) in enumerate(self.history):
            start, end = rows[2 + 2 * i : 4 + 2 * i]
            ensure(
                start.get("type") == "item.started"
                and end.get("type") == "item.completed"
            )
            item = start.get("item")
            ensure(type(item) is dict)
            key = item.get("id")
            ensure(type(key) is str and key not in ids)
            ids.add(key)
            init = dict(
                type="mcp_tool_call",
                id=key,
                server="genesis",
                tool="step",
                arguments=dict(program=program),
                result=None,
                error=None,
                status="in_progress",
            )
            ensure(item == init, "unexpected Codex invocation")
            result = dict(
                content=[
                    dict(type="text", text=json.dumps(receipt, separators=(",", ":")))
                ],
                structured_content=None,
            )
            ensure(
                end.get("item")
                == init
                | dict(
                    status="completed" if receipt["ok"] else "failed", result=result
                ),
                "Codex event output mismatch",
            )
        final = rows[-2].get("item")
        ensure(
            type(final) is dict
            and set(final) == {"id", "text", "type"}
            and type(final["id"]) is str
            and final["id"] not in ids,
            "conflicting final item",
        )
        rest = b"\n".join(json.dumps(r).encode("ascii") for r in rows[:2] + rows[-2:])
        ensure(answer(style, rest) == ACK, "Codex acknowledgement mismatch")
        return dict(kind="done", steps=self.steps)
