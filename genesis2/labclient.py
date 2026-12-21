"""A signed-in CLI may act as a trusted, tool-free inference process on the host."""

import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from .broker import text_id, validate_lock
from .evidence import digest
from .interactive import expect, require_tools
from .isolation import Refused, require
from .labspace import payload
from .supervisor import session
from .transport import decode, encode

MODEL = "claude-opus-5-5"


def parse(text):
    value = decode(text.encode())
    require(set(value) == {"program"}, "expected program JSON")
    payload(value["program"])
    return value["program"]


def cli_program(text):
    """An invalid model proposal consumes its turn. Never run partially parsed output."""
    if type(text) is not str:
        return "!invalid-response"
    block = re.fullmatch(r"```(?:json)?\s*\n(.*)\n```", text.strip(), re.S)
    try:
        return parse(block[1] if block else text)
    except (ValueError, TypeError):
        return "!invalid-response"


class Subscription:
    """Meter Claude's retail estimates. Subscription credits are controlled by Anthropic."""

    instruction = "Output exactly one JSON object with one field program (a string). No markdown. No tools."
    effort = "medium"
    output_limit = "4096"
    request_timeout = 200
    convert = staticmethod(cli_program)

    def __init__(self, limit, calls):
        require(
            type(limit) in (int, float)
            and 0.01 <= limit <= 10000
            and type(calls) is int
            and 1 <= calls <= 65530,
            "invalid subscription limits",
        )
        self.remaining_usd = limit
        self.calls = calls
        self.exe = shutil.which("claude")
        require(self.exe, "Claude Code missing")

    def complete(self, task):
        require(
            self.calls > 0 and self.remaining_usd >= 0.01, "CLI estimate limit reached"
        )
        self.calls -= 1
        env = dict(
            HOME=str(Path.home()),
            USER=os.environ.get("USER", ""),
            LOGNAME=os.environ.get("LOGNAME", ""),
            LANG="en_US.UTF-8",
            PATH="/usr/bin:/bin",
            CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1",
            DISABLE_AUTOUPDATER="1",
            CLAUDE_CODE_DISABLE_BUNDLED_SKILLS="1",
            CLAUDE_CODE_MAX_OUTPUT_TOKENS=self.output_limit,
        )
        args = [
            "-p",
            "--safe-mode",
            "--tools",
            "",
            "--strict-mcp-config",
            "--setting-sources",
            "",
            "--no-session-persistence",
            "--permission-mode",
            "dontAsk",
            "--permission-prompts",
            "none",
            "--system-prompt",
            self.instruction,
            "--model",
            MODEL,
            "--effort",
            self.effort,
            "--max-turns",
            "1",
            "--output-format",
            "json",
            "--max-budget-usd",
            f"{self.remaining_usd:.6f}",
        ]
        with tempfile.TemporaryDirectory() as cwd:

            def invoke(argv, body, timeout):
                assert self.exe is not None
                p = subprocess.run(
                    [self.exe, *argv],
                    input=body,
                    capture_output=True,
                    check=False,
                    cwd=cwd,
                    timeout=timeout,
                    env=env,
                )
                if p.returncode and argv[0] == "-p":
                    message = (p.stdout + p.stderr).lower()
                    for fragment, explanation in (
                        (b"rate_limit", "Provider rate limit"),
                        (b"hit your", "Claude subscription limit"),
                        (b"usage limit", "Claude subscription limit"),
                        (b"overloaded", "Provider overloaded"),
                        (b"timed out", "Provider timed out"),
                        (b"connection", "Provider connection error"),
                        (b"max_output_tokens", "Response exceeded output token cap"),
                        (b"authentication", "Provider authentication error"),
                        (b"api error", "Provider API error"),
                    ):
                        if fragment in message:
                            raise Refused(explanation)
                require(
                    len(p.stdout) <= 1 << 20 and p.returncode == 0,
                    "Signed-in Claude request failed. Check model access and plan limits.",
                )
                return decode(p.stdout)

            status = invoke(["auth", "status", "--json"], b"", 15)
            require(
                status.get("loggedIn") is True
                and status.get("authMethod") == "claude.ai",
                "A Claude subscription login is required",
            )
            r = invoke(args, task.encode(), self.request_timeout)
        if r.get("subtype") == "error_max_turns":
            raise Refused("Claude reached the single turn limit")
        if r.get("subtype") == "error_max_budget_usd":
            raise Refused("Claude reached the estimate limit")
        if r.get("num_turns") != 1:
            raise Refused("Unexpected Claude turn count")
        require(
            r.get("type") == "result"
            and r.get("subtype") == "success"
            and r.get("is_error") is False
            and r.get("num_turns") == 1
            and set(r.get("modelUsage", {})) == {MODEL},
            "Unexpected Claude response or model identity",
        )
        tokens = r["modelUsage"][MODEL]
        require(
            not tokens.get("webSearchRequests") and not r.get("permission_denials"),
            "unexpected tool",
        )
        cost = r["total_cost_usd"]
        require(
            type(cost) in (int, float) and 0 < cost <= self.remaining_usd,
            "CLI estimate limit exceeded",
        )
        self.remaining_usd -= cost
        return dict(
            program=self.convert(r["result"]),
            input=sum(
                tokens.get(k, 0)
                for k in [
                    "inputTokens",
                    "cacheReadInputTokens",
                    "cacheCreationInputTokens",
                ]
            ),
            output=tokens["outputTokens"],
            usd=cost,
        )


def exchange(docker, lock, task, decide, apply):
    """Match the native client request, MCP echo, observation and final proof."""
    validate_lock(lock)
    require_tools(lock)
    with session(docker, lock["image"], timeout=420) as client:
        wire = client.wire
        wire.send(dict(op="tools", profile=lock["profile"], task=task, steps=1))
        expect(wire, kind="infer", index=1, task=text_id(task))
        answer = decide()
        program = payload(answer["program"])
        wire.send(
            dict(
                kind="dispatch",
                index=1,
                program=program,
                input=answer["input"],
                output=answer["output"],
            )
        )
        expect(wire, kind="call", index=1, program=program)
        row = apply(answer)
        receipt = dict(
            ok=row["ok"],
            error=row["error"],
            output=row["output"][:128],
            changed=row["changed"],
            fuel=row["fuel"],
        )
        wire.send(dict(kind="observation", value=receipt))
        expect(wire, kind="returned", index=1, sha256=digest(encode(receipt)))
        expect(wire, kind="done", steps=1)
    return row, client.proof()
