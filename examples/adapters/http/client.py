#!/usr/local/bin/python3 -I
"""Example for /opt/client only. Launch the separately packed /opt/harness."""

import json
import math
import os
import re
import subprocess
import sys


def require(condition):
    if not condition:
        raise ValueError("unexpected client configuration or event")


def configure(source):
    """Map portable inputs to pinned CLI flags. Never forward arbitrary settings."""
    base = source.get("GENESIS_BASE_URL", "")
    match = re.fullmatch(r"http://127\.0\.0\.1:([1-9][0-9]{0,4})/v1", base)
    if not match or int(match[1]) > 65535:
        raise ValueError("expected the bridge on loopback")
    model = source.get("GENESIS_MODEL")
    require(model in ("gpt-5.4", "local"))
    relay = None
    if "GENESIS_STEPS" in source or "GENESIS_MCP_COMMAND" in source:
        steps = source.get("GENESIS_STEPS", "")
        require(steps in {str(i) for i in range(1, 11)})
        relay = ["/usr/local/bin/python3", "-I", "/tmp/genesis.py", match[1], steps]
        require(json.loads(source.get("GENESIS_MCP_COMMAND", "")) == relay)
    if model == "gpt-5.4":
        return codex(base, model, relay)
    return opencode(base, model, relay)


def codex(base, model, relay):
    cmd = [
        "/opt/harness",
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
        "model_providers.genesis.base_url": base,
        "model_providers.genesis.wire_api": "responses",
        "model_providers.genesis.supports_websockets": False,
        "model_providers.genesis.request_max_retries": 0,
        "model_providers.genesis.stream_max_retries": 0,
        "features.shell_tool": False,
        "web_search": "disabled",
        "approval_policy": "never",
    }
    if relay:
        settings.update(
            {
                "mcp_servers.genesis.command": relay[0],
                "mcp_servers.genesis.args": relay[1:],
                "mcp_servers.genesis.enabled_tools": ["step"],
                "mcp_servers.genesis.required": True,
                "mcp_servers.genesis.default_tools_approval_mode": "approve",
            }
        )
    for key, value in settings.items():
        cmd.extend(["-c", key + "=" + json.dumps(value)])
    return [*cmd, "-"], {"CODEX_HOME": "/home/genesis/.codex"}


def opencode(base, model, relay):
    config = {
        "permission": "deny",
        "enabled_providers": ["genesis"],
        "provider": {
            "genesis": {
                "npm": "@ai-sdk/openai-compatible",
                "name": "Genesis",
                "options": {"baseURL": base, "apiKey": "isolated"},
                "models": {model: {"name": "Local"}},
            }
        },
    }
    if relay:
        config["permission"] = {"*": "deny", "genesis_step": "allow"}
        config["mcp"] = {
            "genesis": {"type": "local", "command": relay, "enabled": True}
        }
    cmd = [
        "/opt/harness",
        "run",
        "--pure",
        "--format",
        "json",
        "--model",
        "genesis/" + model,
        "--title",
        "Genesis",
    ]
    return cmd, {
        "OPENCODE_DISABLE_AUTOUPDATE": "1",
        "OPENCODE_DISABLE_MODELS_FETCH": "1",
        "OPENCODE_DISABLE_DEFAULT_PLUGINS": "1",
        "OPENCODE_DISABLE_PROJECT_CONFIG": "1",
        "OPENCODE_CONFIG_CONTENT": json.dumps(config),
    }


def codex_reply(rows):
    require(len(rows) >= 4)
    require(
        rows[0]["type"] == "thread.started" and rows[-1]["type"] == "turn.completed"
    )
    if rows[1]["type"] == "item.completed":
        warning = rows[1]["item"]
        require(warning["type"] == "error" and warning["severity"] == "warning")
        rows = [rows[0], *rows[2:]]
    require(rows[1]["type"] == "turn.started" and rows[-2]["type"] == "item.completed")
    require(rows[-2]["item"]["type"] == "agent_message")
    pairs = rows[2:-2]
    require(len(pairs) % 2 == 0)
    ids = set()
    for first, last in zip(pairs[::2], pairs[1::2], strict=True):
        require(first["type"] == "item.started" and last["type"] == "item.completed")
        for item in (first["item"], last["item"]):
            require(
                item["type"] == "mcp_tool_call"
                and item["server"] == "genesis"
                and item["tool"] == "step"
            )
        key = first["item"]["id"]
        require(
            type(key) is str and key and key not in ids and key == last["item"]["id"]
        )
        require(
            first["item"]["status"] == "in_progress"
            and last["item"]["status"] in ("completed", "failed")
        )
        ids.add(key)
    return len(ids), rows[-2]["item"]["text"]


def chat_reply(rows):
    require(len(rows) >= 3 and len(rows) % 3 == 0)
    for i in range(0, len(rows), 3):
        first, event, last = rows[i : i + 3]
        require(first["type"] == "step_start" and last["type"] == "step_finish")
        if i == len(rows) - 3:
            require(event["type"] == "text" and last["part"]["reason"] == "stop")
        else:
            require(
                event["type"] == "tool_use" and event["part"]["tool"] == "genesis_step"
            )
            require(event["part"]["state"]["status"] in ("completed", "error"))
            require(last["part"]["reason"] == "tool-calls")
    return len(rows) // 3 - 1, rows[-2]["part"]["text"]


def reply(model, rows, limit, early):
    # The bridge separately verifies the actual calls and returned observations.
    require(model in ("gpt-5.4", "local"))
    require(all(type(row) is dict and "error" not in row for row in rows))
    try:
        count, text = (codex_reply if model == "gpt-5.4" else chat_reply)(rows)
    except (KeyError, TypeError, IndexError) as exc:
        raise ValueError("unexpected client event") from exc
    minimum = 1 if early and limit else limit
    require(minimum <= count <= limit and type(text) is str)
    return text


def fields(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs))
    return result


def finite(raw):
    number = float(raw)
    require(math.isfinite(number))
    return number


def main():
    require(
        sys.platform == "linux" and __file__ == "/opt/client" and os.getuid() == 65532
    )
    cmd, settings = configure(os.environ)
    env = {key: os.environ[key] for key in ("HOME", "PATH", "TERM", "LANG")}
    require(env["HOME"] == "/home/genesis")
    if "CODEX_HOME" in settings:
        os.mkdir(settings["CODEX_HOME"], 0o700)
    task = sys.stdin.buffer.read(32769)
    require(0 < len(task) <= 32768)
    with subprocess.Popen(
        cmd,
        env=env | settings,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as proc:
        try:
            assert proc.stdin and proc.stdout
            proc.stdin.write(task)
            proc.stdin.close()
            data = proc.stdout.read(1048577)
            require(len(data) <= 1048576 and proc.wait() == 0)
        finally:
            if proc.poll() is None:
                proc.kill()
    rows = [
        json.loads(
            line.decode("utf-8"),
            object_pairs_hook=fields,
            parse_constant=finite,
            parse_float=finite,
        )
        for line in data.splitlines()
        if line.strip()
    ]
    text = reply(
        os.environ["GENESIS_MODEL"],
        rows,
        int(os.environ.get("GENESIS_STEPS", "0")),
        os.environ.get("GENESIS_EARLY_ACK") == "1",
    )
    print(json.dumps({"text": text}))


if __name__ == "__main__":
    main()
