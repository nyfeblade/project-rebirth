# Project Rebirth

## Run it with your own agents

The [portable guide](docs/bring-your-agent.md) covers installation, custom agents, two-person experiments and saved evidence. The [Rebirth v1 protocol](protocols/rebirth-1.md) separates the agent process from the world. Run the following commands from the source directory on a POSIX machine with Python 3.11 or later. The example uses scripted participants and requires no account or network.

```sh
python3 -m rebirth init agents
python3 -m rebirth run loom runs/first --agents agents/solo.json --steps 1
python3 -m rebirth audit runs/first
python3 -m rebirth workspace runs
```

For native execution, build and test all five workloads with `python3 -m qa.rebirth_smoke --build`. This step requires Docker with Linux ARM64 support, Bash and network access for image construction. It uses temporary fixtures. Run `python3 -m qa.rebirth_smoke` to repeat against the existing images. For your own model use agents/local.json, a signed-in provider entry or a trusted adapter that implements the protocol. The original studies and signed-in experiments are described below.

## Research question

**What would computers look like if machines were their primary users?** Project Rebirth lets agents design how they work and tests which choices improve results. Read the [research charter and next experiment](docs/research-charter.md).

[Live workspace and Tideglass](docs/tideglass.md) · [Reset study](docs/rebirth-study.md) · [Successor study](docs/successor-study.md) · [Physical design proposal](docs/physical-design.md)

[Team chat and shared workspace](docs/team.md) · [Continuum](docs/continuum.md) · [Raw C](docs/raw-c.md) · [Antigravity](docs/antigravity.md) · [Quarry](docs/quarry.md)

The original Genesis directory names and `genesis2` module paths remain in place so saved experiments, commands and archives keep working.

**[Watch Opus 5.5 and reproduce the experiments](docs/v2/live.md)**

The new lab uses [Loom](docs/v2/loom.md), a 65,536-byte programmable environment. The original integer experiment and its offline reports follow below.

## Original experiment

Can a coding agent improve its own workflow if it has to build every tool it uses? Project Rebirth gives a model a small integer computer, a goal and empty memory. Code and data occupy the same cells. The model keeps its training. It can invent operations, change them, discard them or solve a problem directly. Nothing in the machine implements files, version control or named functions.

An operator runs a real coding client in a fresh supervised container. A separate broker sends only the assigned problem, machine description and permitted observations to a local model. The guest program executes in a closed interpreter. Read the [isolation boundary](docs/v2/operations.md) before using live mode.

The [release guide](docs/v2/release.md) compares the results, maps eight tested client routes and explains which setup keeps the entire harness inside the supervised boundary.

## See what the agent built

Use Python 3.11 or later from this directory. For an offline tour, run `python3 -m qa.tour reports` and open `reports/StartHere.html`. Choose a new directory and keep its files together. The following commands run offline with the standard library. No container, model or account required.

```sh
python3 -m genesis2 score-stream examples/streams/planning/once-first.jsonl examples/streams/service-answers.json --against examples/streams/planning/once-first-manual.jsonl --html planning.html
python3 -m genesis2 score-stream examples/streams/journals/claude-guided.jsonl examples/streams/guided-answers.json --against examples/streams/journals/claude-guided_manual.jsonl --html automation.html
python3 -m genesis2 report examples/handoff/explicit-codex.jsonl handoff.html --parent examples/native/creation-claude.jsonl
python3 -m genesis2 inspect examples/projects/invoice-claude.jsonl --at 1 --limit 1
python3 -m genesis2 call examples/projects/invoice-claude.jsonl --at 1 --entry 0 --requests '[[3,4],[-23,2]]'
python3 -m genesis2 verify examples/native/creation-claude.jsonl
python3 -m genesis2 prompt examples/rotation/bare/006.jsonl --parent examples/rotation/bare/005.jsonl
python3 -m qa.inventory
python3 -m unittest discover
```

To check what the broker supplied, [inspect a model request](docs/v2/operations.md#see-a-model-request). The `prompt` command verifies the complete journal offline before reconstructing a decision. It shows the public task, visible memory and response format. The JSON view includes the current provider request.

The [inventory](docs/v2/inventory.md) replays the complete bundled journal collection, including parent links and known failure fixtures.

Start with `planning.html`. The model chose to build a program twice, once for each recurring job. The agent wrote both programs. Ten later requests ran with no model call. The four decisions shown include the two planning calls. [Compare both option orders](examples/streams/README.md#separate-planning-on-the-same-jobs).

Open `automation.html` to step through 12 requests handled with two model decisions. The objective asked for installation. In the [matching study without that instruction](examples/streams/README.md), the model made a decision every time and missed five requests.

Open `handoff.html` for an [interactive timeline](docs/v2/reports.md) of Codex invoking a program saved by Claude Code. The assignment explicitly requested that handoff.

In the invoice study the first client stored a working price calculator. You can run its program with your own inputs. The two calls above emit 12 and −46. When the requirements changed, the model rebuilt the code. It solved all three releases with inherited memory, empty memory and the human kit. No earlier program earned reuse credit. Including preparation, inherited memory cost 2,581 tokens, empty memory 2,586 and the human kit 1,845.

In the separate native tool session, the agent was explicitly asked to save and invoke an executable. It used cell 100 from the syntax example and ran the stored code on its next turn. Explore the [cross-client handoff and negative results](docs/v2/development.md).

## Start a supervised session

The tested setup is Apple silicon with a local Linux arm64 Docker engine via OrbStack. Setup obtains a pinned Python base and the specific Linux CLI package. It verifies package integrity, builds a local image, checks process controls and qualifies the transport. For live work the host also needs an already running local Ollama with one of the [built-in pins](provider.py) or a compatible [operator-pinned local model](docs/v2/weights.md). No paid API or personal client configuration is needed. Every output path must be new.

```sh
python3 -m genesis2 setup claude claude.lock
python3 -m genesis2 doctor claude.lock
python3 -m genesis2 qualify claude.lock --tools --live
python3 -m genesis2 tools claude.lock session.jsonl --reference bare --steps 4 --goal "Emit the total of all inputs received so far." --input '[7]'
python3 -m genesis2 inspect session.jsonl
```

This session starts empty. Each action receives the same input, so the requested totals are 7, 14, 21 and 28. The agent gets the machine grammar and no worked programs. It chooses how to remember the total. An ungraded session can end with incorrect answers. Add `--dry-run` to the tools command to check limits before launch.

In the [recorded bare run](examples/rotation/README.md) the agent missed all four totals. The same guide follows price revisions across six fresh clients and shows how a mistaken write survived a handoff.

The [qualification command](docs/v2/clients.md#test-a-new-client) above exercises long tool sessions, rollback, reuse and task selection, then makes three local model calls. Omit `--live` for a scripted check.

The bundled Claude Code, Codex and OpenCode profiles dispatch native MCP tool calls. The local model chooses a program and an adapter translates that decision to a tool call. The client must invoke the single authorized tool and return its actual result. You can [package a local client](docs/v2/pack.md) from a reviewed wrapper and executable. [Custom clients](docs/v2/clients.md) can use the portable HTTP or stdio step protocol. Project Rebirth verifies those exchanges and makes no claim about how a custom client dispatches tools internally. These sessions are ungraded.

## Give it control of its time

```sh
python3 -m genesis2 tools claude.lock jobs.jsonl --self-directed --queue examples/independent.json
python3 -m genesis2 report jobs.jsonl jobs.html
```

The agent has ten actions to divide among three [assignments](docs/v2/tools.md). It can continue working, declare a job finished or run out of time. A declaration is ungraded. The report shows each action, output and memory change.

For control over order as well as time, use `--choose-order` with a [public queue](examples/tickets.json). The agent sees all inputs and can switch between unfinished tasks. The [guide](docs/v2/tools.md#let-the-model-choose-the-order) explains how to audit the choices.

## Can it automate its own work?

A [stream](docs/v2/streams.md) lets the agent handle each incoming request itself or install a program that answers later requests in the interpreter. A working handler can process requests without any inference. Compare with `--manual` on the same plan. Check accuracy separately from model calls.

```sh
python3 -m genesis2 stream claude.lock examples/streams/service.json service.jsonl --dry-run
```

Use [challenge](docs/v2/challenge.md) to test the stored programs on eight fresh inputs. Compare the two versions at address 100 without launching a model.

```sh
python3 -m genesis2 challenge examples/streams/planning/once-first.jsonl examples/challenge/services.json --tool 1:100 --tool 7:100 --html ToolTrials.html
```

## Can it prepare for future work?

A [recurring workflow](docs/v2/workflows.md) gives the agent a preparation turn and measures whether the investment pays off on later jobs. Try `--workflow orders` with and without a production size limit. Inspect private correctness, actual calls to inherited code and total costs including preparation.

## Run a controlled study

Use `setup codex codex.lock`, `setup opencode opencode.lock` or `setup pi pi.lock` to switch clients. Pi uses the portable Messages adapter with its native MCP extension. Each fresh worker makes a single native text round trip per attempt. All four bundled clients use the same broker policy. Here the model is free to leave useful infrastructure in memory as the task changes.

```sh
python3 -m genesis2 run claude.lock study.jsonl --mission revisions --workers 2 --dry-run
python3 -m genesis2 run claude.lock study.jsonl --mission revisions --workers 2
python3 -m genesis2 verify study.jsonl
python3 -m genesis2 resume claude.lock study.jsonl next.jsonl --custom examples/mission.json
python3 -m genesis2 verify next.jsonl --parent study.jsonl
```

For an experiment close to version history, [follow seven independent client sessions](examples/versions/README.md) as they save and retrieve named values. The agent used version numbers as addresses and failed when the labels exceeded the machine’s address space.

For persistent software use [projects](docs/v2/projects.md). Replace `--mission revisions` with `--project edits` to ask workers to deliver a working byte editor, integrate independent proposals and withdraw contributions. The host checks the software with stateful requests on fresh copies. The [history workloads](docs/v2/histories.md) go further. Try `--project quotes` for immutable approvals or `--project archive` for editable, executable programs.

A mission test runs with the inherited memory, a blank machine and an operator-provided kit. Each evaluation starts from an independent copy. The grader uses cases the agent cannot see. Review scores alongside tokens, fuel, failures and evidence of actual reuse. A branch never mutates the source. Use `--json` before the command for machine-readable output.

In a [frozen three-seed trial](examples/holdout/README.md), none of 30 model decisions produced an executable submission. No private tests ran. The study includes every attempt, an independent check of the answers and separate costs for each condition.

## Choose a path

- [Run a series](docs/v2/series.md) of up to 64 fresh supervised clients sharing only the machine memory. Replay all handoffs offline with `python3 -m genesis2 verify-series examples/series/explicit`.
- [Check declared outputs](docs/v2/assessment.md) on the original memory and on a blank machine. Compare the recorded program on extra inputs without another model call.
- [Operate and troubleshoot](docs/v2/operations.md) or [connect a different harness](docs/v2/clients.md).
- [Use MCP](docs/v2/tools.md) from an external client. This isolates only the temporary world. An external client retains its ordinary permissions and does not qualify as supervised.
- [Explore the machine](docs/v2/machine.md), [design an objective](docs/v2/objectives.md) and [interpret results](docs/v2/worlds.md).
- Read the [development evidence](docs/v2/development.md), [decision log](docs/v2/decisions.md), [specification](docs/v2/spec.md) and [verification map](docs/v2/trace.md).
- The [first experiment](GENESIS-1.md) remains available through `python3 genesis.py`. It uses an earlier expression table. Its original logs have a separate format.
