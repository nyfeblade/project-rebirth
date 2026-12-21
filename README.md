# Genesis

Can a coding agent improve its own workflow if it has to build every tool it uses? Genesis gives a model a small integer computer, a goal and empty memory. Code and data occupy the same cells. The model keeps its training. It can invent operations, change them, discard them or solve a problem directly. Nothing in the machine implements files, version control or named functions.

An operator runs a real coding client in a fresh supervised container. A separate broker sends only the assigned problem, machine description and permitted observations to a local model. The guest program executes in a closed interpreter. Read the [isolation boundary](docs/v2/operations.md) before using live mode.

## See what the agent built

Use Python 3.11 or later from this directory. The following commands run offline with the standard library. No container, model or account required.

```sh
python3 -m genesis2 inspect examples/workshop/branch.jsonl --parent examples/workshop/claude.jsonl --address 100 --length 18
python3 -m genesis2 compare examples/workshop/claude.jsonl examples/workshop/codex.jsonl examples/workshop/opencode.jsonl
python3 -m unittest discover
```

The branch contains `(+ (in 0) (in 1))` at address 100. The model saved this expression when asked to leave something for another worker. It never invoked it. The three earlier workshop runs all solved both training problems without saving code. All failed the combined evaluation, including the arms that received human tools. They used the same local Qwen3 8B weights and deterministic settings. This is a negative development result. It gives us no reason to claim agent-authored workflows outperform human ones.

## Start a supervised session

The tested setup is Apple silicon with a local Linux arm64 Docker engine via OrbStack. Setup obtains a pinned Python base and the specific Linux CLI package. It verifies package integrity, builds a local image, checks process controls and qualifies the transport. For live work the host also needs an already running local Ollama with one of the [pinned models](provider.py). No paid API or personal client configuration is needed. Every output path must be new.

```sh
python3 -m genesis2 setup claude claude.lock
python3 -m genesis2 doctor claude.lock
python3 -m genesis2 qualify claude.lock --live
python3 -m genesis2 tools claude.lock session.jsonl --steps 4 --goal "Keep a running total of the first input across actions. Emit the total each time." --input '[7]'
python3 -m genesis2 inspect session.jsonl
```

The tools command uses the selected client's native MCP dispatch. It supports the bundled Claude Code, Codex and OpenCode profiles. The local model chooses a program and an adapter translates that decision to a tool call. The client must call the single authorized tool and return the actual result. An executable program can still fail the objective. These sessions are ungraded.

## Run a controlled study

Use `setup codex codex.lock` or `setup opencode opencode.lock` to switch clients. Each fresh worker makes a single native text round trip per attempt. All three clients use the same broker policy. Here the model is free to leave useful infrastructure in memory as the task changes.

```sh
python3 -m genesis2 run claude.lock study.jsonl --mission revisions --workers 2 --dry-run
python3 -m genesis2 run claude.lock study.jsonl --mission revisions --workers 2
python3 -m genesis2 verify study.jsonl
python3 -m genesis2 resume claude.lock study.jsonl next.jsonl --custom examples/mission.json
python3 -m genesis2 verify next.jsonl --parent study.jsonl
```

A test runs with the inherited memory, a blank machine and an operator-provided kit. Each evaluation starts from an independent copy. The grader uses cases the agent cannot see. Review scores alongside tokens, fuel, failures and evidence of actual reuse. A branch never mutates the source. Use `--json` before the command for machine-readable output.

## Choose a path

- [Operate and troubleshoot](docs/v2/operations.md) or [connect a different harness](docs/v2/clients.md).
- [Use MCP](docs/v2/tools.md) from an external client. This isolates only the temporary world. An external client retains its ordinary permissions and does not qualify as supervised.
- [Explore the machine](docs/v2/machine.md), [design an objective](docs/v2/objectives.md) and [interpret results](docs/v2/worlds.md).
- Read the [development evidence](docs/v2/development.md), [decision log](docs/v2/decisions.md), [specification](docs/v2/spec.md) and [verification map](docs/v2/trace.md).
- The [first experiment](GENESIS-1.md) remains available through `python3 genesis.py`. It uses an earlier expression table. Its original logs have a separate format.
