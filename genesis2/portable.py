"""Tool-capable wrappers inside qualified images. Never launch a host adapter."""

import hashlib
import json

if __package__:
    from .profiles import answer, ensure, launch, parse_line
    from .toolwire import ACK, RELAY, ToolExchange
    from .codexwire import CodexTools
    from .openwire import OpenTools


def command_for(profile, port, steps):
    ensure(profile.get("version") == 2 and type(steps) is int and 1 <= steps <= 10)
    cmd, env = launch(profile, port)
    if profile["protocol"] != "stdio":
        env.update(
            GENESIS_MCP_COMMAND=json.dumps(
                ["/usr/local/bin/python3", "-I", RELAY, str(port), str(steps)]
            ),
            GENESIS_STEPS=str(steps),
        )
    return cmd, env


class PortableResult:
    done: bool
    failed: bool
    steps: int

    def result(self, style, data):
        ensure(self.done and not self.failed and style in ("text", "json"))
        if style == "json":
            ensure(len(data.splitlines()) == 1, "expected one final record")
        ensure(answer(style, data) == ACK, "client acknowledgement mismatch")
        return dict(kind="done", steps=self.steps)


class MessagesWrapper(PortableResult, ToolExchange):
    pass


class ResponsesWrapper(PortableResult, CodexTools):
    pass


class ChatWrapper(PortableResult, OpenTools):
    pass


class StreamWrapper(PortableResult, ToolExchange):
    protocol = "stdio"
    routes = ()


def adapter(protocol):
    choices = {
        "messages": MessagesWrapper,
        "responses": ResponsesWrapper,
        "chat": ChatWrapper,
        "stdio": StreamWrapper,
    }
    ensure(protocol in choices)
    return choices[protocol]


def stream_tools(proc, profile, exchange):
    """Ordered stdio handshake. This transport needs no HTTP or MCP server."""

    def send(obj):
        proc.stdin.write(json.dumps(obj).encode("ascii") + b"\n")
        proc.stdin.flush()

    def expect_record(obj):
        raw = proc.stdout.readline(65537)
        ensure(
            len(raw) <= 65536 and raw.endswith(b"\n"),
            "truncated or oversized stdio record",
        )
        ensure(
            json.dumps(parse_line(raw), sort_keys=True)
            == json.dumps(obj, sort_keys=True),
            "unexpected stdio record",
        )

    send(dict(type="session", steps=exchange.steps, text=exchange.task))
    expect_record(dict(type="infer", text=exchange.task))
    for index in range(1, exchange.steps + 1):
        exchange.approve(index)
        program = exchange.program
        send(dict(type="action", index=index, program=program))
        expect_record(dict(type="step", index=index, program=program))
        exchange.dispatch(dict(program=program))
        value = exchange.history[-1][2]
        send(dict(type="result", index=index, value=value))
        expect_record(dict(type="observed", index=index, value=value))
        digest = hashlib.sha256(
            json.dumps(value, separators=(",", ":")).encode()
        ).hexdigest()
        exchange.send(dict(kind="returned", index=index, sha256=digest))
        if index == exchange.steps:
            break
    send(dict(type="completion", text=ACK))
    proc.stdin.close()
    data = proc.stdout.read(65537)
    ensure(len(data) <= 65536 and proc.wait() == 0, "bad adapter termination")
    exchange.done = True
    return exchange.result(profile["output"], data)
