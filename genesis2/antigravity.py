"""Antigravity CLI transport for a freestanding C submission."""

import json
import os
import subprocess
import tempfile
from pathlib import Path

from .astra import Throttle
from .isolation import Refused, require

MODEL = "gemini-4-neon-high"
CLIENT = "Antigravity"
EXE = "/Applications/Gemini.app/Contents/Helpers/agy"
PROFILE = """---
name: genesis-raw
description: Genesis C response
tools: []
excludeDefaultComponents: true
---
Reply with one freestanding C17 source file only. No Markdown or JSON.
"""
SETTINGS = {
    "toolPermission": "strict",
    "useG1Credits": False,
    "allowNonWorkspaceAccess": False,
    "permissions": {
        "allow": [],
        "deny": [
            k + "(*)"
            for k in (
                "command",
                "read_file",
                "write_file",
                "read_url",
                "execute_url",
                "mcp",
            )
        ],
    },
}


def parse(stream):
    conversation = None
    final = None
    for line in stream.splitlines():
        d = json.loads(line)
        kind = d["event"]
        require(final is None, "Trailing Antigravity event")
        if kind == "init":
            h = d["init"]
            require(
                conversation is None
                and h.get("permission_mode") == "strict"
                and h.get("agent") == "genesis-raw"
                and h.get("model") == MODEL,
                "Unexpected Antigravity configuration",
            )
            conversation = d["conversation_id"]
            continue
        require(
            kind in ("step_update", "result")
            and conversation
            and d[kind].get("conversation_id") == conversation,
            "Unexpected Antigravity event",
        )
        if kind == "step_update":
            step = d[kind]
            require(
                step.get("step_type") in ("user_input", "agent_response", "checkpoint")
                and not step.get("tool_name")
                and not step.get("tool_info"),
                "Rejected non-text Antigravity step",
            )
        else:
            final = d[kind]
    require(
        final
        and final.get("status") == "SUCCESS"
        and final.get("num_turns") == 1
        and isinstance(final.get("response"), str)
        and final["response"].strip(),
        "Missing single-turn Antigravity reply",
    )
    u = final["usage"]
    return {
        "program": final["response"],
        "input": u["input_tokens"],
        "output": u["output_tokens"],
    }


def complete(task, *, raw_c, timeout=280):
    require(raw_c, "Antigravity requires the C interface")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / ".agents/agents/genesis-raw.md"
        path.parent.mkdir(parents=True)
        path.write_text(PROFILE)
        env = {k: os.environ[k] for k in ("HOME", "USER", "LOGNAME") if k in os.environ}
        env["PATH"] = "/usr/bin:/bin"
        p = subprocess.run(
            [
                EXE,
                "--settings",
                json.dumps(SETTINGS),
                "--agent",
                "genesis-raw",
                "--model",
                MODEL,
                "--disable-slash-commands",
                "--sandbox",
                "--output-format",
                "stream-json",
                "--print-timeout",
                f"{timeout - 30}s",
                "-p",
                task,
            ],
            cwd=tmp,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=False,
            timeout=timeout,
        )
        if p.returncode:
            if any(
                t in (p.stderr + p.stdout).lower()
                for t in (
                    b"rate limit",
                    b"quota exceeded",
                    b"resource_exhausted",
                    b"usage limit",
                )
            ):
                raise Throttle
            raise Refused("Antigravity CLI request failed")
        require(len(p.stdout) < 4 << 20, "Oversized Antigravity stream")
        return parse(p.stdout)
