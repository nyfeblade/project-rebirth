"""Client wire contracts. Also loaded verbatim by the isolated Python driver."""

import json
import math
import re

if __package__:
    from .isolation import Refused
else:
    Refused = ValueError


def ensure(test, message="invalid client profile"):
    if not test:
        raise Refused(message)


MODELS = {"messages": "claude-sonnet-4-6", "responses": "gpt-5.4", "chat": "local"}
NATIVE = {"claude": "messages", "codex": "responses", "opencode": "chat"}


def builtin(name):
    ensure(type(name) is str and name in NATIVE)
    return dict(
        version=1,
        name=name,
        protocol=NATIVE[name],
        output=name,
        argv=["/usr/local/bin/" + name],
    )


def validate(obj):
    ensure(
        type(obj) is dict
        and type(obj.get("version")) is int
        and obj["version"] in (1, 2)
    )
    fields = {"version", "name", "protocol", "argv", "output"}
    if obj["version"] == 2:
        fields.add("tool_loop")
        ensure(
            obj.get("tool_loop")
            == ("step" if obj.get("protocol") == "stdio" else "mcp"),
            "tool protocol mismatch",
        )
    ensure(set(obj) == fields)
    name = obj["name"]
    ensure(type(name) is str and re.fullmatch("[a-z][a-z0-9_-]{0,39}", name))
    if name in NATIVE:
        ensure(obj == builtin(name), "reserved client profile")
        return obj
    ensure(obj["protocol"] in ("stdio", *MODELS) and obj["output"] in ("text", "json"))
    args = obj["argv"]
    ensure(type(args) is list and 1 <= len(args) <= 48)
    for word in args:
        ensure(
            type(word) is str
            and len(word) <= 512
            and word.isascii()
            and word.isprintable()
        )
    ensure(
        re.fullmatch(
            r"/(?:[A-Za-z0-9_-][A-Za-z0-9_.-]*/)*[A-Za-z0-9_-][A-Za-z0-9_.-]*", args[0]
        )
    )
    allowed = [[]]
    if obj["protocol"] != "stdio":
        allowed += [
            ["--base", "{endpoint}"],
            ["--base", "{endpoint}", "--model", "{model}"],
        ]
    ensure(args[1:] in allowed, "use a fixed in-image wrapper for client settings")
    return obj


def launch(profile, port):
    obj = validate(profile)
    name, protocol = obj["name"], obj["protocol"]
    cmd = list(obj["argv"])
    if protocol == "stdio":
        return cmd, {}
    ensure(type(port) is int and 1 <= port <= 65535)
    base = f"http://127.0.0.1:{port}"
    model = MODELS[protocol]
    endpoint = base if protocol == "messages" else base + "/v1"
    if name == "claude":
        env = dict(
            ANTHROPIC_API_KEY="isolated",
            ANTHROPIC_BASE_URL=base,
            CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1",
            DISABLE_AUTOUPDATER="1",
        )
        cmd += [
            "-p",
            "--bare",
            "--tools",
            "",
            "--no-session-persistence",
            "--strict-mcp-config",
            "--permission-mode",
            "dontAsk",
            "--permission-prompts",
            "none",
            "--system-prompt",
            "Return one Genesis action.",
            "--model",
            model,
            "--max-turns",
            "1",
            "--output-format",
            "json",
        ]
    elif name == "codex":
        env = dict(CODEX_HOME="/home/genesis/.codex")
        cmd += [
            "exec",
            "--ignore-user-config",
            "--skip-git-repo-check",
            "--ephemeral",
            "--sandbox",
            "read-only",
            "--no-subagents",
            "--json",
            "-m",
            model,
        ]
        settings = {
            "model_provider": "genesis",
            "model_providers.genesis.name": "Genesis",
            "model_providers.genesis.base_url": endpoint,
            "model_providers.genesis.wire_api": "responses",
            "model_providers.genesis.supports_websockets": False,
            "model_providers.genesis.request_max_retries": 0,
            "model_providers.genesis.stream_max_retries": 0,
            "features.shell_tool": False,
            "web_search": "disabled",
            "approval_policy": "never",
        }
        for k, v in settings.items():
            cmd += ["-c", k + "=" + json.dumps(v)]
        cmd.append("-")
    elif name == "opencode":
        config = {
            "permission": "deny",
            "enabled_providers": ["genesis"],
            "provider": {
                "genesis": {
                    "npm": "@ai-sdk/openai-compatible",
                    "name": "Genesis",
                    "options": {"baseURL": endpoint, "apiKey": "isolated"},
                    "models": {model: {"name": "Local"}},
                }
            },
        }
        env = dict(
            OPENCODE_DISABLE_AUTOUPDATE="1",
            OPENCODE_DISABLE_MODELS_FETCH="1",
            OPENCODE_DISABLE_DEFAULT_PLUGINS="1",
            OPENCODE_DISABLE_PROJECT_CONFIG="1",
            OPENCODE_CONFIG_CONTENT=json.dumps(config),
        )
        cmd += [
            "run",
            "--pure",
            "--format",
            "json",
            "--model",
            "genesis/" + model,
            "--title",
            "Genesis",
        ]
    else:
        cmd = [a.replace("{endpoint}", endpoint).replace("{model}", model) for a in cmd]
        env = dict(GENESIS_BASE_URL=endpoint, GENESIS_MODEL=model)
    return cmd, env


def no_duplicates(pairs):
    obj = dict(pairs)
    ensure(len(obj) == len(pairs), "duplicate member")
    return obj


def finite_number(raw):
    number = float(raw)
    ensure(math.isfinite(number), "non-finite number")
    return number


def parse_line(raw):
    try:
        obj = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=no_duplicates,
            parse_float=finite_number,
            parse_constant=finite_number,
        )
    except (ValueError, RecursionError):
        raise Refused("invalid client JSON") from None
    ensure(type(obj) is dict, "invalid client event")
    return obj


def answer(style, raw, *, turns=1):
    if style == "text":
        return raw.decode("utf-8").removesuffix("\n")
    rows = [parse_line(line) for line in raw.splitlines() if line.strip()]
    ensure(rows, "missing client result")
    if style == "json":
        ensure(len(rows) == 1 and set(rows[0]) == {"text"})
        text = rows[0]["text"]
    elif style == "claude":
        row = rows[0]
        ensure(
            len(rows) == 1
            and row.get("type") == "result"
            and row.get("subtype") == "success"
            and row.get("is_error") is False
            and type(row.get("num_turns")) is int
            and row.get("num_turns") == turns
            and row.get("permission_denials") == [],
            "invalid Claude result",
        )
        text = row.get("result")
    elif style == "codex":
        # Codex emits a metadata warning for custom local models.
        items = []
        for row in rows:
            if row.get("type") == "item.completed":
                item = row.get("item")
                ensure(type(item) is dict)
                if item.get("type") == "error" and item.get("severity") == "warning":
                    continue
                ensure(item.get("type") == "agent_message", "unexpected Codex action")
            items.append(row)
        ensure(
            [r.get("type") for r in items]
            == ["thread.started", "turn.started", "item.completed", "turn.completed"],
            "invalid Codex turn",
        )
        text = items[2]["item"].get("text")
    elif style == "opencode":
        ensure(
            [r.get("type") for r in rows] == ["step_start", "text", "step_finish"]
            and all(type(r.get("part")) is dict for r in rows[1:])
            and rows[-1]["part"].get("reason") == "stop",
            "invalid OpenCode turn",
        )
        text = rows[1].get("part", {}).get("text")
    else:
        raise Refused("unknown output convention")
    ensure(type(text) is str and len(text) <= 65536, "invalid client output")
    return text


def task_match(protocol, body, task):
    ensure(protocol in MODELS and type(body) is dict)
    turns = body.get("input" if protocol == "responses" else "messages")
    tools = body.get("tools", [])
    ensure(type(tools) is list and len(tools) <= 256)
    if type(turns) is str and protocol == "responses":
        ensure(turns == task)
    else:
        ensure(type(turns) is list and turns and type(turns[-1]) is dict)
        ensure(turns[-1].get("role") == "user", "missing user turn")
        parts = turns[-1].get("content")
        if type(parts) is str:
            ensure(parts == task, "task mismatch")
        else:
            ensure(
                type(parts) is list
                and len(parts) == 1
                and type(parts[0]) is dict
                and parts[0].get("type") in ("text", "input_text")
                and parts[0].get("text") == task,
                "task mismatch",
            )
    return len(tools)


def render(protocol, text, stream, prompt_tokens, output_tokens, *, tool_use=None):
    """Translate an approved answer. Only the guest can receive a step dispatch."""
    ensure(protocol in MODELS)
    chunks = []

    def event(kind, **fields):
        chunks.append(
            "event: "
            + kind
            + "\ndata: "
            + json.dumps(dict(type=kind, **fields))
            + "\n\n"
        )

    usage = dict(input_tokens=prompt_tokens, output_tokens=output_tokens)
    model = MODELS[protocol]
    if protocol == "messages":
        msg = dict(
            id="msg_genesis",
            type="message",
            role="assistant",
            model=model,
            content=[],
            stop_reason=None,
            stop_sequence=None,
            usage=usage,
        )
        if tool_use:
            ensure(stream)
            msg["id"] = "msg_" + tool_use[1]
        event("message_start", message=msg | dict(usage=usage | {"output_tokens": 0}))
        if tool_use:
            event(
                "content_block_start",
                index=0,
                content_block=dict(
                    type="tool_use", name=tool_use[0], id=tool_use[1], input={}
                ),
            )
            event(
                "content_block_delta",
                index=0,
                delta=dict(
                    type="input_json_delta", partial_json=json.dumps(dict(program=text))
                ),
            )
        else:
            event(
                "content_block_start", index=0, content_block=dict(type="text", text="")
            )
            event(
                "content_block_delta", index=0, delta=dict(type="text_delta", text=text)
            )
        event("content_block_stop", index=0)
        event(
            "message_delta",
            delta=dict(
                stop_reason="tool_use" if tool_use else "end_turn", stop_sequence=None
            ),
            usage=dict(output_tokens=output_tokens),
        )
        event("message_stop")
        body = msg | dict(
            content=[dict(type="text", text=text)], stop_reason="end_turn"
        )
    elif protocol == "responses":
        msg = dict(id="msg_genesis", type="message", role="assistant", content=[])
        resp = dict(
            id="resp_genesis",
            object="response",
            status="in_progress",
            output=[],
            model=model,
        )
        event("response.created", response=resp)
        event("response.output_item.added", output_index=0, item=msg)
        event(
            "response.output_text.delta",
            output_index=0,
            content_index=0,
            item_id=msg["id"],
            delta=text,
        )
        msg.update(
            content=[dict(type="output_text", text=text, annotations=[])],
            status="completed",
        )
        event("response.output_item.done", output_index=0, item=msg)
        body = resp | dict(
            status="completed",
            output=[msg],
            usage=usage | dict(total_tokens=sum(usage.values())),
        )
        event("response.completed", response=body)
    else:
        base = dict(id="chatcmpl-genesis", created=1, model=model)
        msg = dict(role="assistant", content=text)
        totals = dict(
            prompt_tokens=prompt_tokens,
            completion_tokens=output_tokens,
            total_tokens=sum(usage.values()),
        )
        body = base | dict(
            object="chat.completion",
            choices=[dict(index=0, message=msg, finish_reason="stop")],
            usage=totals,
        )
        for delta, stop in ((msg, None), ({}, "stop")):
            chunk: dict = base | dict(
                object="chat.completion.chunk",
                choices=[dict(index=0, delta=delta, finish_reason=stop)],
            )
            if stop:
                chunk["usage"] = totals
            chunks.append("data: " + json.dumps(chunk) + "\n\n")
        chunks.append("data: [DONE]\n\n")
    if stream:
        return "text/event-stream", "".join(chunks).encode("ascii")
    return "application/json", json.dumps(body).encode("ascii")
