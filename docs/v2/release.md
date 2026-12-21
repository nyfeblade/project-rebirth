# Genesis 2 release guide

Genesis tests a question about work. **If a coding agent has to build its own tools, what does it keep using?** The model still knows about Git, editors and libraries. The only way to implement a tool in the world is to express it in the small [machine language](machine.md). A fresh world has 4,096 zeroes. The agent can turn those cells into data, code or both. It can also finish a job without saving anything.

## Start with a result

Run these commands from the extracted Genesis directory using Python 3.11 or later. Choose a new directory for the reports. Offline replay needs only the standard library.

```sh
python3 -m qa.tour reports
python3 -m qa.inventory --expect 6a1a9552335ede2aef948b857ce20e423c0d27c9eacef62111fcea9b4aaa8a7e
python3 -m unittest discover
```

Open `reports/StartHere.html` locally. Begin with Planning. Follow the first job through installation and the next five automatic answers. At request seven the agent reused the address for a different program. Open ToolTrials to see what each version can still do on fresh inputs. Use Handoff to inspect a different session in which a Codex process was explicitly asked to invoke a program left by Claude Code.

The original prototype had 25 tests. This release has **686**. The [inventory](inventory.md) verifies **433** records, checks **177** immediate parent links and confirms rejection of two pinned incomplete files. The supervised subset contains **2,196** decisions in 396 records. The broader collection includes historical versions and series indexes. The digest above covers journal files only. The [prompt inspector](operations.md#see-a-model-request) reconstructs an individual public request after replay.

## What happened

In these development runs the model received twelve requests in two groups. The first task involved products and the second involved reversing triples. The protocols gave it different degrees of guidance.

| Condition | Correct | Model decisions | Later correct answers without inference | Tokens |
| --- | ---: | ---: | ---: | ---: |
| [Bare instructions, automation available](../../examples/bare/README.md) | 3/12 | 12 | 0 | 6,400 |
| [Worked examples, automation available](../../examples/streams/README.md) | 7/12 | 12 | 0 | 7,586 |
| [Separate planning choice](../../examples/streams/README.md#separate-planning-on-the-same-jobs) | 12/12 | 4 | 10 | 1,703 |
| Matching manual control for planning | 7/12 | 12 | 0 | 6,349 |
| Explicit installation request | 12/12 | 2 | 10 | 1,366 |

The planning menu let the model choose whether to solve one request or install a program. It chose installation for both groups in both option orders. The model wrote the code. The experiment supplied the menu, installation instruction and execution mechanism. Counting both planning calls, the planning run saved eight decisions and 4,646 tokens compared with its manual control. It also used 1,605 more units of machine fuel. The operator developed this interface on those jobs. The comparison does not isolate a cause or measure general intelligence.

The harder jobs show why correct execution and useful infrastructure need separate measurements.

* [Naming versions](../../examples/versions/README.md) worked in one condition with small identifiers and an output reminder. Using the version number as the address failed with larger identifiers. This is a data convention. The evidence does not establish a general version control system or a reason to replace Git.
* [Six-client rotations](../../examples/rotation/README.md) with three different instruction sets scored **0/30** on the later price assignments. The bare rotation kept a wrong price across client changes. Persistence can preserve an error.
* [Three frozen seeds](../../examples/holdout/README.md) consumed 26,765 tokens in 30 decisions. Inherited, empty and human-equipped worlds each solved **0/3** transfer jobs. No proposal reached the private probes. Nothing survived training. Those ties cannot measure the value of a working inherited tool.

## Choose the boundary

For the original experiment use a **supervised** client. The tested host is Apple silicon with a local Linux arm64 Docker engine through OrbStack. A separate trusted broker talks to the local model on numeric loopback. Qualification used pinned Qwen3 8B. The client name tells you which software handled a request. It does not identify the model's vendor.

| What you have | Where to start |
| --- | --- |
| Claude Code, Codex, OpenCode or Pi | [Set up a pinned, disposable client](operations.md#first-use) and run [qualification](clients.md#test-a-new-client). Your desktop login and regular project are excluded. |
| An executable with a configurable provider | [Pack a launcher](pack.md). See working examples for [Messages](../../examples/adapters/messages/client.py), [Responses and Chat Completions](../../examples/adapters/http/README.md) and [stdio](../../examples/adapters/stdio/client.py). |
| A compatible image with other dependencies | Review the image, then [register its immutable ID and profile](clients.md#portable-multi-step-sessions). The operator vouches for the contents. |
| A client that can only connect externally by MCP | [External mode](tools.md) isolates the temporary world only. The application keeps its normal host permissions. It cannot be counted as supervised. |

A client that requires vendor sign-in, remote inference, unrestricted tools or a local checkout needs adaptation before it can qualify. There is no universal desktop sandbox. The host, daemon, VM kernel, launcher, interpreter, approved images and inference service are trusted. A compromised host or a dishonest image can defeat claims about execution. Logs are unsigned. Never put secrets into the workload.

In supervised mode a real CLI runs with a read-only image, private memory and temporary storage, no external network route, no host directory mounts and no credentials. The client can see its image. The model receives only the assigned task, machine reference, permitted observations and response instructions. In a tool session the broker turns its decision into one authorized action. The client must return the matching observation. Only the integer interpreter runs agent programs. Read the [detailed controls and residual risks](operations.md#boundary).

## What the checks establish

The following map closes the implementation items in the [specification](spec.md) and complements the [trace matrix](trace.md). Delivery-specific measurements accompany the local release.

| Requirements | Evidence and limits |
| --- | --- |
| R01, R06 | [Machine](machine.md), [bare tasks](../../examples/bare/README.md) and [bare tool sessions](../../examples/rotation/README.md). A bare reference supplies syntax and semantics without worked code. Humans still define the primitives, objectives and budgets. |
| R02, R03, R09 | Four real coding clients, a reference stdio transport and separate portable routes for Claude Code, Codex and OpenCode. Eight routes passed scripted and live checks, with one text and two tool decisions per route. Repackaging a client is a compatibility test. The external MCP SDK test separately checked a single tool, storage, rollback and reuse. |
| R04, R05 | [Authorization and process checks](operations.md#how-supervised-authorization-works). Twelve synthetic boundary cases, including eight refusals. Twelve interrupted guests across four lifecycle phases and three signals, plus recovery of an owned resource. These results test the documented host configuration. |
| R07, R08 | [Continuations](worlds.md), [series](series.md), [projects](projects.md), [history tasks](histories.md), [workflows](workflows.md) and [custom objectives](objectives.md). The README two-worker trial failed its revision problem. Its separate custom continuation passed four private probes in each condition without credit for prior code. |
| R10, R11 | [CLI operations](operations.md), [reports](reports.md), [inventory](inventory.md) and [frozen evidence](../../examples/holdout/README.md). Pinned verification, wrong-parent refusal, replay and independent answer checks measure consistency. They cannot authenticate the experimenter. |
| R12 | Build and review used the Full design and large implementation plan. The separate delivery log records active intervals, excludes gaps, counts overlapping work once and checks the 8 hours against UTC boundaries. The archive contains the [decision record](decisions.md) and [implementation plan](build.md). |

For new experiments, start with a blank [tool session](tools.md#start-without-examples). Decide in advance how to score the goal. Give the model recurring work, leave the representation open and measure whether a later worker can still benefit. Keep unsuccessful attempts and total preparation cost. Use fresh tasks for conclusions after changing the interface.
