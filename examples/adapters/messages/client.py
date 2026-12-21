#!/usr/local/bin/python3 -I
"""In-image wrapper example for the pinned Claude Code executable."""

import json
import os
import subprocess
import sys


relay = os.environ.get("GENESIS_MCP_COMMAND")
steps = int(os.environ.get("GENESIS_STEPS", "0"))
env = {k: os.environ[k] for k in ("HOME", "PATH", "TERM", "LANG")}
env.update(
    ANTHROPIC_API_KEY="isolated",
    ANTHROPIC_BASE_URL=os.environ["GENESIS_BASE_URL"],
    CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1",
    DISABLE_AUTOUPDATER="1",
    ENABLE_TOOL_SEARCH="false",
)
cmd = [
    "/usr/local/bin/claude",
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
    os.environ["GENESIS_MODEL"],
    "--max-turns",
    str(steps + 1),
    "--output-format",
    "json",
]
if relay:
    command, *args = json.loads(relay)
    config = dict(mcpServers=dict(genesis=dict(command=command, args=args)))
    cmd.extend(
        ["--mcp-config", json.dumps(config), "--allowedTools", "mcp__genesis__step"]
    )
task = sys.stdin.buffer.read(32769)
if not task or len(task) > 32768:
    raise ValueError("bad task")
with subprocess.Popen(
    cmd,
    env=env,
    stdin=subprocess.PIPE,
    stdout=subprocess.PIPE,
    stderr=subprocess.DEVNULL,
) as proc:
    try:
        assert proc.stdin and proc.stdout
        proc.stdin.write(task)
        proc.stdin.close()
        data = proc.stdout.read(1048577)
        if len(data) > 1048576 or proc.wait() != 0:
            raise ValueError("client failed")
    finally:
        if proc.poll() is None:
            proc.kill()
result = json.loads(data)
minimum = 2 if relay and os.environ.get("GENESIS_EARLY_ACK") == "1" else steps + 1
if (
    result["type"] != "result"
    or result["subtype"] != "success"
    or type(result["num_turns"]) is not int
    or not minimum <= result["num_turns"] <= steps + 1
    or result["is_error"] is not False
    or result["permission_denials"] != []
    or type(result["result"]) is not str
):
    raise ValueError("unexpected result")
print(json.dumps(dict(text=result["result"])))
