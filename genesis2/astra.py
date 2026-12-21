"""Codex app-server adapter. No inherited instructions, environments or tools."""

import json
import os
import select
import shutil
import subprocess
import tempfile
import time

from .isolation import Refused, require
from .quarry_run import Project

MODEL = "gpt-6.3-astra"


class Throttle(Exception):
    pass


def complete(task, *, raw_c=False, timeout=280):
    exe = shutil.which("codex")
    require(exe, "Codex is unavailable")
    with tempfile.TemporaryDirectory() as cwd:
        env = {k: os.environ[k] for k in ("HOME", "USER", "LOGNAME") if k in os.environ}
        env.update(PATH="/usr/bin:/bin", LANG="en_US.UTF-8")
        with subprocess.Popen(
            [
                exe,
                "app-server",
                "--listen",
                "stdio://",
                "-c",
                'web_search="disabled"',
                "--disable",
                "plugins",
                "--disable",
                "apps",
                "--disable",
                "shell_tool",
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            cwd=cwd,
            env=env,
        ) as p:
            try:
                return respond(p, task, cwd, raw_c=raw_c, timeout=timeout)
            finally:
                p.stdin.close()
                try:
                    p.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    p.kill()


def respond(p, task, cwd, *, raw_c=False, timeout=280):
    deadline = time.monotonic() + timeout

    def send(method, params, i=None):
        msg = {"method": method, "params": params}
        if i is not None:
            msg["id"] = i
        p.stdin.write(json.dumps(msg).encode() + b"\n")
        p.stdin.flush()

    send(
        "initialize",
        {
            "clientInfo": {
                "name": "genesis_lab",
                "title": "Genesis",
                "version": "1.0.0",
            },
            "capabilities": {"experimentalApi": True},
        },
        1,
    )
    buf = b""
    result = None
    usage = {}
    verified = False
    while True:
        if b"\n" not in buf:
            if not select.select(
                [p.stdout], [], [], max(0, deadline - time.monotonic())
            )[0]:
                raise TimeoutError
            part = os.read(p.stdout.fileno(), 65536)
            require(part and len(buf) < 4 << 20, "Codex stream closed or oversized")
            buf += part
            continue
        raw, buf = buf.split(b"\n", 1)
        m = json.loads(raw)
        method = m.get("method")
        params = m.get("params") or {}
        i = m.get("id")
        if (
            "error" in m
            or method == "error"
            or (method == "turn/completed" and params["turn"]["status"] != "completed")
        ):
            if any(
                x in raw.lower()
                for x in [
                    b"usage limit",
                    b"ratelimit",
                    b"usage_limit",
                    b"rate limit",
                    b"usagelimit",
                ]
            ):
                raise Throttle
            raise Refused("Codex request failed at " + str(i or method))
        require(
            not (method and i is not None) and method != "model/rerouted",
            "Unexpected request or model change",
        )
        if i == 1:
            send("initialized", {})
            send(
                "thread/start",
                {
                    "model": MODEL,
                    "allowProviderModelFallback": False,
                    "cwd": cwd,
                    "ephemeral": True,
                    "approvalPolicy": "never",
                    "sandbox": "read-only",
                    "environments": [],
                    "isolatedDynamicTools": True,
                    "dynamicTools": [],
                    "baseInstructions": "Reply with one freestanding C17 source file only. No Markdown or JSON."
                    if raw_c
                    else "Reply with one raw executable Loom program only. No markdown or JSON.",
                    "developerInstructions": "Only the supplied assignment and machine state are available.",
                },
                2,
            )
        elif i == 2:
            r = m["result"]
            require(
                r["model"] == MODEL and r["modelProvider"] == "openai",
                "Unexpected Codex model or provider",
            )
            verified = True
            send(
                "turn/start",
                {
                    "threadId": r["thread"]["id"],
                    "effort": "medium",
                    "input": [{"type": "text", "text": task}],
                    "environments": [],
                },
                3,
            )
        elif method == "thread/tokenUsage/updated":
            usage = params["tokenUsage"]["last"]
        elif method in ("item/started", "item/completed"):
            item = params["item"]
            require(
                item["type"] in ("agentMessage", "userMessage", "reasoning"),
                "Non-text event " + item["type"],
            )
            if method == "item/completed" and item["type"] == "agentMessage":
                require(result is None, "Multiple replies")
                result = item["text"]
        elif method == "turn/completed":
            require(verified and result, "No verified model output")
            return {
                "program": result if raw_c else Project.convert(result),
                "input": usage.get("inputTokens", 0),
                "output": usage.get("outputTokens", 0),
            }
