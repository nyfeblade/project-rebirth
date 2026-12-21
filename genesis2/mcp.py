"""Small stdio MCP endpoint. This module also runs standalone in a guest."""

import json

VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
MAX_LINE = 65536
MAX_FRAMES = 2048


def tool():
    return dict(
        name="step",
        description="Run one transaction on the Genesis integer computer. Cells persist on success. Read output and error before the next step.",
        inputSchema=dict(
            type="object",
            properties=dict(program=dict(type="string", minLength=1, maxLength=4096)),
            required=["program"],
            additionalProperties=False,
        ),
    )


def failure(key, code, message):
    return dict(jsonrpc="2.0", id=key, error=dict(code=code, message=message))


def unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError()
        result[key] = value
    return result


def invalid(_):
    raise ValueError()


class Server:
    def __init__(self, handler, budget, instructions):
        if type(budget) is not int or not 1 <= budget <= 256:
            raise ValueError("use 1 through 256 steps")
        self.remaining = budget
        self.handler = handler
        self.instructions = instructions
        self.phase = "new"
        self.seen = set()

    def handle(self, request):
        if (
            type(request) is not dict
            or request.keys() - {"id", "jsonrpc", "method", "params"}
            or request.get("jsonrpc") != "2.0"
            or type(request.get("method")) is not str
        ):
            return failure(None, -32600, "Invalid request")
        method = request["method"]
        params = request.get("params", {})
        if "id" not in request:
            if (
                method == "notifications/initialized"
                and self.phase == "negotiated"
                and type(params) is dict
            ):
                self.phase = "ready"
            return None
        key = request["id"]
        if type(key) not in (int, str) or len(str(key)) > 128 or key in self.seen:
            return failure(None, -32600, "Invalid or duplicate id")
        if len(self.seen) >= MAX_FRAMES:
            return failure(key, -32000, "Request limit reached")
        self.seen.add(key)

        def reply(result):
            return dict(jsonrpc="2.0", id=key, result=result)

        bad = failure(key, -32602, "Invalid params")
        if type(params) is not dict or type(params.get("_meta", {})) is not dict:
            return bad
        if method == "ping":
            return reply({})
        if method == "initialize" and self.phase == "new":
            version = params.get("protocolVersion")
            info = params.get("clientInfo")
            if (
                type(version) is not str
                or type(params.get("capabilities")) is not dict
                or type(info) is not dict
                or any(type(info.get(k)) is not str for k in ("name", "version"))
            ):
                return bad
            self.phase = "negotiated"
            return reply(
                dict(
                    protocolVersion=version if version in VERSIONS else VERSIONS[0],
                    serverInfo=dict(name="genesis", version="2.0"),
                    capabilities=dict(tools={}),
                    instructions=self.instructions,
                )
            )
        if self.phase != "ready":
            return failure(key, -32002, "Initialize first")
        if method == "tools/list":
            return reply(dict(tools=[tool()]))
        if method != "tools/call":
            return failure(key, -32601, "Method not found")
        args = params.get("arguments")
        if (
            params.keys() - {"name", "arguments", "_meta"}
            or params.get("name") != "step"
            or type(args) is not dict
            or set(args) != {"program"}
        ):
            return bad
        program = args["program"]
        if (
            type(program) is not str
            or not 1 <= len(program) <= 4096
            or not program.isascii()
            or not program.isprintable()
        ):
            return bad
        if self.remaining == 0:
            return failure(key, -32000, "Transaction limit reached")
        self.remaining -= 1
        result = self.handler(program)
        return reply(
            dict(
                content=[
                    dict(
                        type="text",
                        text=json.dumps(result, allow_nan=False, separators=(",", ":")),
                    )
                ],
                isError=not result["ok"],
            )
        )

    def serve(self, source, sink):
        for _ in range(MAX_FRAMES):
            line = source.readline(MAX_LINE + 1)
            if len(line) > MAX_LINE or not line.endswith(b"\n"):
                return
            try:
                request = json.loads(
                    line.decode("utf-8"),
                    object_pairs_hook=unique,
                    parse_constant=invalid,
                    parse_float=invalid,
                )
            except (ValueError, RecursionError, OverflowError):
                response = failure(None, -32700, "Parse error")
            else:
                response = self.handle(request)
            if response is not None:
                data = (
                    json.dumps(
                        response, allow_nan=False, separators=(",", ":")
                    ).encode()
                    + b"\n"
                )
                if len(data) > MAX_LINE:
                    raise ValueError("MCP output cap")
                sink.write(data)
                sink.flush()
