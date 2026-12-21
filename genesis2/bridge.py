"""Minimal private native-client bridge embedded into the disposable container."""

import hashlib
import http.server
import json
from pathlib import Path
from subprocess import Popen, DEVNULL, PIPE
import threading

if __package__:
    from .portable import adapter, command_for, stream_tools
    from .openwire import OpenTools, open_command
    from .codexwire import CodexTools, codex_command
    from .toolwire import ToolExchange, tool_command, write_relay
    from .profiles import (
        answer,
        ensure,
        launch,
        parse_line,
        render,
        task_match,
        validate,
    )

ROUTES = {
    "chat": ("/v1/chat/completions",),
    "messages": ("/v1/messages", "/v1/messages?beta=true"),
    "responses": ("/v1/responses",),
}
BOUND = 1 << 20


class Exchange:
    """Bind this client's only inference to a broker-authorized turn."""

    def __init__(self, protocol, task, send, receive):
        self.protocol = protocol
        self.task = task
        self.send = send
        self.receive = receive
        self.failed = False
        self.raw = None

    def infer(self, client_tools):
        ensure(not self.failed and self.raw is None, "unexpected extra request")
        self.send(
            dict(
                kind="inference",
                task_sha256=hashlib.sha256(self.task.encode()).hexdigest(),
                client_tools=client_tools,
            )
        )
        reply = self.receive()
        ensure(
            reply.get("kind") == "completion"
            and type(reply.get("raw")) is str
            and 0 < len(reply["raw"]) <= 65536,
            "invalid completion",
        )
        self.raw = reply["raw"]
        return reply

    def post(self, path, body):
        try:
            ensure(path in ROUTES[self.protocol], "unsupported provider request")
            tools = task_match(self.protocol, body, self.task)
            stream = body.get("stream", False)
            ensure(type(stream) is bool)
            reply = self.infer(tools)
            return render(
                self.protocol, reply["raw"], stream, reply["input"], reply["output"]
            )
        except Exception:
            self.failed = True
            raise

    def result(self, style, data):
        ensure(not self.failed and self.raw is not None, "missing approved completion")
        text = answer(style, data)
        ensure(text == self.raw, "client result differs from issued completion")
        return dict(kind="result", text=text)


def private_server(exchange):
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def send_error(self, *args, **kwargs):
            exchange.failed = True
            self.close_connection = True
            self.send_response(400)
            self.end_headers()

        def do_POST(self):
            try:
                lengths = self.headers.get_all("Content-Length", [])
                ensure(
                    len(lengths) == 1 and lengths[0].isascii() and lengths[0].isdigit()
                )
                ensure(
                    "Transfer-Encoding" not in self.headers
                    and "Content-Encoding" not in self.headers
                )
                n = int(lengths[0])
                ensure(0 < n <= BOUND)
                data = self.rfile.read(n)
                ensure(len(data) == n)
                mime, payload = exchange.post(self.path, parse_line(data))
                self.send_response(200)
                self.send_header("Content-Type", mime)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
            except Exception:
                self.send_error(400)

    class Server(http.server.HTTPServer):
        def handle_error(self, request, client_address):
            exchange.failed = True

        def get_request(self):
            sock, addr = super().get_request()
            sock.settimeout(20)
            return sock, addr

    return Server(("127.0.0.1", 0), Handler)


def finish_command(proc, profile, exchange):
    data = proc.stdout.read(BOUND + 1)
    ensure(len(data) <= BOUND, "client output limit")
    ensure(proc.wait() == 0, "client exited unsuccessfully")
    return exchange.result(profile["output"], data)


def stdio(proc, profile, exchange):
    def send(item):
        proc.stdin.write(json.dumps(item).encode("ascii") + b"\n")
        proc.stdin.flush()

    send(dict(type="task", text=exchange.task))
    raw = proc.stdout.readline(BOUND + 1)
    ensure(len(raw) <= BOUND and raw.endswith(b"\n"))
    ensure(
        parse_line(raw) == dict(type="infer", text=exchange.task), "stdio task mismatch"
    )
    result = exchange.infer(0)
    send(dict(type="completion", text=result["raw"]))
    proc.stdin.close()
    return finish_command(proc, profile, exchange)


def invoke(body, send, receive):
    tools = body.get("op") in ("tools", "directed")
    ensure(
        set(body) == {"op", "profile", "task", "steps"}
        if tools
        else set(body) == {"op", "profile", "task"} and body["op"] == "run"
    )
    profile = validate(body["profile"])
    task = body["task"]
    ensure(type(task) is str and 0 < len(task.encode()) <= 32768 and "\0" not in task)
    if tools:
        adapters = {
            "claude": (tool_command, ToolExchange),
            "codex": (codex_command, CodexTools),
            "opencode": (open_command, OpenTools),
        }
        if profile["version"] == 2:
            adapters[profile["name"]] = (command_for, adapter(profile["protocol"]))
        ensure(profile["name"] in adapters, "unsupported tool client")
        command, exchange_type = adapters[profile["name"]]
        command(profile, 1, body["steps"])
        if profile["protocol"] != "stdio":
            write_relay()
        exchange = exchange_type(task, body["steps"], send, receive)
    else:
        exchange = Exchange(profile["protocol"], task, send, receive)
    server = None
    port = 0
    if exchange.protocol != "stdio":
        server = private_server(exchange)
        port = server.server_port
        worker = threading.Thread(
            target=server.serve_forever, args=(0.05,), daemon=True
        )
        worker.start()
    try:
        cmd, extra = (
            command(profile, port, body["steps"]) if tools else launch(profile, port)
        )
        if body["op"] == "directed" and profile["version"] == 2:
            extra["GENESIS_EARLY_ACK"] = "1"
        if profile["name"] == "codex":
            Path(extra["CODEX_HOME"]).mkdir(mode=0o700)
        env = (
            dict(
                HOME="/home/genesis",
                PATH="/usr/local/bin:/usr/bin:/bin",
                TERM="dumb",
                LANG="C.UTF-8",
            )
            | extra
        )
        with Popen(
            cmd, env=env, stdin=PIPE, stdout=PIPE, stderr=DEVNULL, close_fds=True
        ) as proc:
            try:
                if server is None:
                    result = (
                        stream_tools(proc, profile, exchange)
                        if tools
                        else stdio(proc, profile, exchange)
                    )
                else:
                    assert proc.stdin is not None
                    proc.stdin.write(task.encode("utf-8"))
                    proc.stdin.close()
                    result = finish_command(proc, profile, exchange)
            finally:
                if proc.poll() is None:
                    proc.kill()
    finally:
        if server is not None:
            server.shutdown()
            server.server_close()
    ensure(not exchange.failed, "unexpected client traffic")
    send(result)
