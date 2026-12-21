# Harness expansion • decision log

2026-12-21 UTC. User correction to Full good-idea and good-build. Spend at least eight active hours iterating. Connect existing coding harnesses including Claude Code. Preserve access to model knowledge, exclude inherited software facilities. No questions or approval interruptions. Prior experiment is useful as an instrument and baseline. It does not satisfy this larger scope.

## 0 Discover
A working solution should make the same private world usable from different agent runtimes without giving the model a shortcut through any runtime. A genuine harness must receive the task, invoke a model, and carry the response or tool calls through its native protocol. Simulating only its name or asking a model to imagine a sandbox fails. The host must be able to tell which harness was used. A world should support a workload that needs persistent change management, and any surviving tool must come from agent actions.

## 1 Frame + scale
Full. Operator is a local researcher on macOS arm64 with OrbStack, local Ollama weights and no need to send data to commercial services. No changes to global harness configuration, credentials, unrelated Docker objects or user projects. No deployment. A harness is an untrusted client. The Docker engine, VM host, validated launcher, policy broker, executor and local inference backend form the trusted base. Separate operator-facing evidence and guest-facing capabilities. Require an explicit profile for each harness. Fail closed on missing protections. Support extensibility through documented protocols, without claiming untested clients work. Preserve the v1 CLI and evidence. Track active time separately from reproducible experiment metrics in work/v2 outside the distributable.

2026-12-21 · Builder · Accepted original text preview, specification and implementation plan. Probe findings in phase0.md. Native transport alone is inadequate. Strict broker and separate code/data interpreter required. Keep the host experimental controls inaccessible. Limit release claims to verified combinations, publish no binaries of third-party products. Retain private activity and research in work/v2.

2026-12-21 · Builder · Changed training display after an independent control reproduced every development training target with zero memory by echoing it. Hide those targets in v2. Show only evaluation examples and issue no feedback on hidden inputs. Account for calls on private inputs separately. The original v1 baseline remains unchanged. See worlds.md and development.md.

## Handoff
docs/v2/decisions.md · docs/v2/spec.md · docs/v2/trace.md · docs/v2/phase0.md · docs/v2/preview.py · docs/v2/build.md

## Release decisions · 2026-12-21

These choices complete the initial plan. They describe which comparisons the instrument supports and where interpretation stops.

| Question | Ruling and evidence |
| --- | --- |
| What is the core? | Keep model knowledge. The [integer machine](machine.md) exposes computation, vectors and 4,096 cells. Stored source occupies ordinary cells. No host programs, directory tree, repository or history service are provided to the model. History and naming are possible tasks. |
| How much of a harness is real? | Use [native client processes](clients.md) with a private broker, a fresh bounded guest and local weights. In text mode each client returns one answer. In tool mode a decision becomes one authorized program call and the client must return its receipt. The model sees a standardized task. Client product names do not identify model families. |
| Can another harness join? | Use [pack or register](pack.md) with a compatible Linux arm64 executable or image. The operator reviews contents and owns identity. The external [MCP interface](tools.md) isolates only the world. A client that needs its own account, host access or outside provider cannot qualify for supervised mode. |
| How are the safety assumptions checked? | See [operations](operations.md) and [model identity](weights.md). Pin the image and manifest, compare typed tool schemas, check runtime controls before authorization, and confirm removal. Reject duplicate scalar options and contradicting provider data. Recheck active evidence before spending. Local proofs are unsigned. No defense against a compromised host or inference server is claimed. |
| What survives a handoff? | Only [machine memory](series.md) crosses the client boundary. The operator tracks addresses, writes, unchanged calls and resource costs. Input-dependent lookups may succeed without invoking any inherited code. A program can run successfully and fail to deliver. The timeline samples a sorted writer ID. A [fresh challenge](challenge.md) labels the writer of the first source byte. |
| What counts as better? | Compare correct deliveries, failed jobs, tokens, fuel and decisions, including preparation. [Worlds](worlds.md), [projects](projects.md), [history assignments](histories.md) and [recurring work](workflows.md) serve different purposes. Open assignments are ungraded unless assessed independently. |
| Did humans tell it what to build? | [Streams](streams.md) distinguish direct requests, optional installation, explicit goals and a planning menu. [No-example trials](../../examples/bare/README.md) remove the demonstrations and strategy menu. [Repairs](../../examples/repairs/README.md) supply bounded public failure feedback. Report each condition separately. A successful prompted installation cannot establish spontaneous invention. |
| What is reproducible? | [Journal replay](inventory.md) verifies consistency, [reports](reports.md) support inspection, and [assessment](assessment.md) makes external answer sheets explicit. Historical runs keep their recorded driver digests when the launcher changes. Replay cannot authenticate a local operator or establish that a workflow beats Git. |

## Final verification

The [release guide](release.md) maps the results to each requirement. Freeze the benchmark implementation and record the study design before exposure. Keep the code for the machine, broker, supervisor, provider and evaluator unchanged after the study. Publish all three outcomes in the local distribution. The later portable examples exercise the existing client protocol. Their launchers run only in the guest and have no role in scoring those outcomes.
