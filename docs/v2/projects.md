# Deliver software that outlasts a session

An agent gets a specification, a public example and a machine. Its deliverable must keep working after the agent leaves. You can act as a new customer of an existing program right now.

```sh
python3 -m genesis2 inspect examples/projects/invoice-claude.jsonl --at 1 --limit 1
python3 -m genesis2 call examples/projects/invoice-claude.jsonl --at 1 --entry 0 --requests '[[3,4],[-23,2]]'
```

The real Claude Code session with local Qwen3 8B stored a price calculator at cell 0. Those two calls emit 12 and −46. No live model, container or network is involved in replay. Try different inputs. Add an empty request to see a runtime fault.

## What the agent gets

Construction runs once with empty input on the [integer machine](machine.md). Every valid write survives within this worker's attempts. A fault rolls back the current transaction. Printing during construction gives the agent scratch feedback and leaves the program unpublished. Returning an address from 0 through 4095 without emitting anything offers the executable there for use. The store instruction returns its address. The agent may instead synthesize bytes, reuse a previous address or implement any other convention internally.

For each scenario an external caller starts with a fresh copy of the delivery. Each request invokes the entry address with a new input vector, zero registers, empty output and a new 20,000 fuel allowance. Cells persist between requests in that scenario. The first wrong emitted vector or VM fault ends that scenario. No customer writes flow back into construction. This lets a program track changes or evolve its own code. It also lets a customer damage its own copy.

Each public failure can get another attempt within the configured limit. The worker sees memory, the public scenario, the first failing request or construction error, and bounded previous output. Public success locks the submission immediately. All private scenarios then run independently. Scores and inputs stay out of subsequent prompts, selection and retry decisions. The operator can read them in the journal. These cases are private from the agent and public to anyone who has the file.

## Run a project

After [setup](operations.md), choose one of these projects.

| Project | Changes over time |
| --- | --- |
| invoice | Deliver a product calculation, handle a fee as a second result, then restore the earlier contract. |
| counter | Accumulate signed changes over repeated requests, then add the previous balance to every response. |
| edits | Write four-byte files, fork two proposals, merge conflicting edits and withdraw either side or both. |

The file and history operations in edits are customer requirements. The machine provides none of them. A test-only implementation in [test_project_catalog.py](../../test_project_catalog.py) demonstrates feasibility under the same limits. It stays outside the worker.

```sh
python3 -m genesis2 run claude.lock new.jsonl --project edits --workers 2 --tries 3 --budget 30 --dry-run
python3 -m genesis2 run claude.lock new.jsonl --project edits --workers 2 --tries 3 --budget 30
python3 -m genesis2 inspect new.jsonl
python3 -m genesis2 resume claude.lock new.jsonl delay.jsonl --custom examples/project.json
python3 -m genesis2 verify delay.jsonl --parent new.jsonl
```

A **build** step has only a public example. Each worker in order inherits the preceding worker's memory. A **release** step uses one worker per condition. They start from the ongoing world, zero memory and a separate human kit respectively. Their order rotates and they get paired seeds and equal limits. Each attempt uses a fresh client. The continuing world keeps all valid construction edits from build and inherit, including partial work that fails to publish or fails private grading. The two controls are disposable. Each control starts fresh at every release. A poorly designed edit can break subsequent work. Use resume to explore alternatives from retained points.

## Read the results

- A commit is a valid construction transaction, including no-ops and local control edits. Only **retained** transactions can be selected with `--at`. Use the serial printed by inspect. World numbers start at 1.
- Solved counts require every scenario. A build pass has no private tests. Probes count private scenarios. A request count is the number actually run, including the first failure within each scenario. Fuel includes construction and all executed requests. The token total with training includes build and inherit in that journal. Budget counts model calls.
- Prior counts refer to calls during construction. Private entry calls measure reuse of a delivered entry point. Private nested calls count invocations made inside it. Both private measures require an entirely passing delivery. Source and terminator must have survived untouched since before the worker's first attempt through the instant of invocation. Identical rewrites still disqualify them. Code supplied to a human control is attributed to the kit. The JSON field `reuse_transactions` counts construction or private nested reuse and excludes entry-only reuse. Calls show execution, with no claim of causal benefit.
- `call` uses one disposable copy of a verified retained checkpoint and allows 1 to 16 input vectors with up to 32 signed 32-bit integers apiece. It works with other world and tool journals too. It stops on the first fault. With `--json`, check `completed` for guest execution and `ok` for the command. Each response includes outputs, changed cells, fuel and recorded calls. It never updates the source. These manual requests are ungraded.

## Write a custom project

Start with [examples/project.json](../../examples/project.json). Use version 2, a lowercase name starting with a letter and containing at most 40 letters, digits or underscores, a kit expression or empty string, and 1 to 32 steps. A nonempty kit must run on blank memory. Only the equipped control gets that setup.

Each step contains exactly role, objective, public and checks. Use 1 to 768 printable ASCII characters with some nonspace text. Public is one scenario. Use an empty checks list for build or 2 to 8 private scenarios for release. Each scenario lists 1 to 16 requests with input and expected vectors, each up to 32 signed 32-bit integers. Public scenarios are limited to 1,152 compact JSON bytes including their public key and outer braces. Allow at most 64 private requests in one release. The compact full specification must fit 64 KiB.

Private input sequences must be unique across the project and distinct from every complete public sequence. Individual requests may recur because the preceding state can change the answer. Include at least two distinct expected output sequences per release. The operator owns the oracle. A schema check cannot decide whether the answers are correct or the test set is representative. Do not include hidden answers in public text or an inherited snapshot.

For a longer history of immutable approvals or a service that must preserve and combine changes to executable source, see [Quotes and Archive](histories.md).
