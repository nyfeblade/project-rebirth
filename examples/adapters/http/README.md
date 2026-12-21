# Adapting a Responses or Chat Completions client

For ordinary use, choose `setup codex` or `setup opencode`. This example shows a harness author how to connect the same two clients using the **portable** interface with no change to Genesis. The operator supplies a profile, the [launcher](client.py) and one separately reviewed Linux arm64 executable. The launcher only runs inside the guest. It needs no account or host configuration.

| Profile | Binary for this example | Private endpoint | Native event stream |
| --- | --- | --- | --- |
| [via_responses](responses.json) | Codex 0.179.0 | Responses | Thread, turn, items |
| [via_chat](chat.json) | OpenCode 1.19.6 | Chat Completions | Steps, tools, text |

## What to adapt

1. Select the protocol. The guest supplies a local base URL and a synthetic model name. This launcher uses the two pinned model labels to choose CLI flags. The broker chooses the actual model. A new wrapper can handle just one CLI.
2. Map the task on stdin to a single isolated client session. Use a fixed argument list, an empty client home and a minimal environment. Disable extra network services, built-in tools, auto-updates, project discovery and additional agents. A task is data. Never interpolate it into shell commands.
3. For a tool session, the bridge supplies one MCP command, the maximum number of actions and an optional early completion flag. Permit only the supplied tool. Let the real client exchange calls and observations. A rejected action can be a normal observation in a continuing session.
4. Translate the final native text result to one JSON object with a single string field `text`. Refuse unexpected events, count mismatches, process failures and missing replies. The broker independently checks the controlled requests, observed actions and replies. The portable path cannot authenticate an arbitrary wrapper's internals.

The launcher checks a Linux guest path and UID to catch accidental invocation from a checkout. These checks cannot secure a host. The [supervisor and interpreter](../../../docs/v2/operations.md) enforce the boundary. Keep the same controls when adapting a client.

## Review and build

Start at the repository root. Have the pinned base image available locally. These commands assume you have already obtained the two original npm archives in a trusted `cache` directory. Their expected file names are `codex-0.179.0-linux-arm64.tgz` and `opencode-linux-arm64-1.19.6.tgz`. Both binaries stay outside the distribution. Choose fresh local names and keep these files private. The command uses the [provisioning code](../../../genesis2/provision.py) to verify SHA-512 and copy the single approved archive member for each client.

```sh
python3 - <<'PY'
from pathlib import Path
from genesis2.provision import PACKAGES, context
for name in ("codex", "opencode"):
    package = PACKAGES[name]
    context(Path(name + "-files"), package, Path("cache") / package.filename)
PY
adapter=examples/adapters/http
python3 -m genesis2 pack "$adapter/responses.json" "$adapter/client.py" responses.lock --binary codex-files/client --dry-run
python3 -m genesis2 pack "$adapter/chat.json" "$adapter/client.py" chat.lock --binary opencode-files/client --dry-run
```

Review the exact profile, code, executable origin, hashes and recipe. The generated Dockerfiles beside the extracted binaries are unused here. Only the files selected by `pack` enter the image. If the pins match the reviewed inputs, these commands build local images and run the scripted qualification suite.

```sh
python3 -m genesis2 pack "$adapter/responses.json" "$adapter/client.py" responses.lock --binary codex-files/client --pin 5fb83088b57c8711a7bbf6e79eaf820995359f8902acc119fd7012913128891e
python3 -m genesis2 pack "$adapter/chat.json" "$adapter/client.py" chat.lock --binary opencode-files/client --pin 57caee95851f19d56ee1abf3fc894793de1739d9d495636942b0db7b7f42383c
```

## Live check

The following optional commands require a ready local inference server with approved weights. Each can spend three model calls. An offline operator can run `python3 -m unittest test_http_examples` to check the example settings against the built-in profiles.

```sh
python3 -m genesis2 --json qualify responses.lock --tools --live
python3 -m genesis2 --json qualify chat.lock --tools --live
```

Inspect `live.objective_passed` and both `live_tools.matches` values. See [qualification](../../../docs/v2/clients.md) for the difference between successful transport and correct work. See [packaging](../../../docs/v2/pack.md) for the complete operator contract.
