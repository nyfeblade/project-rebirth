#!/usr/local/bin/python3 -I
"""Launch the bundled Pi executable in the already isolated guest."""

import json
import os
from pathlib import Path


def main():
    private = Path("/tmp/pi-agent")
    private.mkdir(mode=0o700)
    env = {key: os.environ[key] for key in ("HOME", "PATH", "TERM", "LANG")}
    env.update(NODE_DISABLE_COMPILE_CACHE="1", PI_OFFLINE="1")
    model = os.environ["GENESIS_MODEL"]
    provider = dict(
        baseUrl=os.environ["GENESIS_BASE_URL"],
        api="anthropic-messages",
        apiKey="isolated",
        models=[dict(id=model, contextWindow=8192, maxTokens=512)],
    )
    (private / "models.json").write_text(
        json.dumps(dict(providers=dict(genesis=provider)))
    )
    # The broker requires every prior tool call and receipt in the native history.
    # A second request to summarize a long session cannot be authorized.
    (private / "settings.json").write_text(
        json.dumps(dict(compaction=dict(enabled=False)))
    )
    command = [
        "/usr/local/bin/node",
        "/opt/pi/dist/bundle/cli.js",
        "--agent-dir",
        str(private),
        "--offline",
        "--no-approve",
        "--no-session",
        "--no-skills",
        "--no-extensions",
        "--no-themes",
        "--no-context-files",
        "--no-prompt-templates",
        "--print",
        "--provider",
        "genesis",
        "--model",
        model,
        "--thinking",
        "off",
    ]
    relay = os.environ.get("GENESIS_MCP_COMMAND")
    if relay:
        executable, *args = json.loads(relay)
        server = dict(command=executable, args=args, exposure="direct")
        (private / "mcp.json").write_text(
            json.dumps(dict(mcpServers=dict(genesis=server)))
        )
        command += ["-e", "builtin:mcp", "--tools", "mcp__genesis__step"]
    else:
        command += ["--no-tools", "--no-mcp"]
    os.execve(command[0], command, env)


if __name__ == "__main__":
    main()
