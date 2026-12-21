# Project Rebirth · Bring your own agent

Start in the extracted source directory. Use Python 3.11 or later on a POSIX machine with file locking and process groups. The reference code uses the Python standard library. The live lab and QEMU builds have been exercised on an Apple Silicon Mac. Linux and WSL2 are intended targets and still need independent verification. Native Windows execution is unsupported.

## First run without a provider

```sh
python3 -m rebirth init agents
python3 -m rebirth doctor --agents agents/solo.json
python3 -m rebirth run loom runs/first --agents agents/solo.json --steps 1
python3 -m rebirth audit runs/first
python3 -m rebirth workspace runs
```

Open the printed loopback link. Stop the observer with Control-C. A standalone report is in runs/first/Replay.html. The included North and South programs are deterministic integration fixtures. The first Loom program is supposed to pass 24 checks. They are not models and their results carry no research weight. The fixtures never become part of a real agent's assignment. Use a separate directory for every independent run.

## Connect real agents

**Local model.** If a local Ollama server already has the exact model configured in agents/local.json, run the following command. The example targets qwen3:8b. To change it, edit the last argument. The kit does not install or download models. For a local chat-completions endpoint, append the arguments `"--format","chat","--port","8000"` and use the exact model name returned by the server.

```sh
python3 -m rebirth run loom runs/local --agents agents/local.json --steps 1
```

**Signed-in clients.** Create a separate JSON file with one or two entries. Supported bridge names are codex, claude and antigravity. Replace the placeholders with available exact model identifiers. The operator must install the relevant clients and authenticate locally. The Antigravity adapter uses agy on PATH or the historical Mac app location. The signed-in adapters enforce the result identities the existing client integrations report. CLI changes, model aliases and unsupported tool events can make a turn fail. The Claude bridge sets a per-call CLI estimate of one US dollar. This is not an account spending guarantee. Every real model request, including a quick reply, can consume quota.

```json
{
  "protocol":"rebirth/1",
  "agents":[
    {"name":"North","provider":"codex","model":"EXACT_CODEX_MODEL"},
    {"name":"South","provider":"claude","model":"EXACT_CLAUDE_MODEL"}
  ]
}
```

**Other agents.** Use an argv entry to launch a trusted adapter. The [protocol](../protocols/rebirth-1.md) is one JSON request and one JSON response over standard input and output. Replace the function in a copy of [example.py](../rebirth/example.py) with the call to your harness. A wrapper must be able to return final text with external development tools disabled. The runner never asks for private reasoning. Signed-in clients and custom adapters run on the host. The supplied C program runs only inside a VM. These are separate trust boundaries. See the [historical supervised routes](v2/clients.md) for the stricter containerized client experiments.

## Build the C machines

Use Bash, Python and a local Docker daemon that can build and run Linux ARM64 images. A non-ARM host may need ARM64 container emulation. Building downloads Alpine packages and uses local disk. Both guests require an ARM64 Linux kernel and compiler. The final runtime uses QEMU in a container without network or host mounts. Each build boots a real guest and checks the binary protocol. The C check exercises archive persistence. The Tideglass check exercises persistent frames and reset.

```sh
python3 -m rebirth build all
python3 -m rebirth doctor --experiment tideglass --agents agents/pair.json
python3 -m rebirth run tideglass runs/world --agents agents/pair.json --steps 1
python3 -m rebirth watch runs/world
```

The last two commands use the scripted pair. For live research replace agents/pair.json with your own file and choose a fresh output directory. To watch while they work, run watch in a second terminal once the first status or session file exists. Select Team chat in the world view. A Tideglass run can begin with an empty workspace. Use `--from-pilot runs/pilot` only to inherit the finished files and public conversation of the same two names after a successful team pilot. There is no dependency on the original author's accounts, files or prior sessions.

The optional `--docker /absolute/path/to/docker` argument selects an executable for build, doctor, native runs, native audit and play. Use a local daemon under your control. The image ID is recorded and checked on resume. Building from a moving base repository can produce a new image ID. Keep the original images if exact resumption matters.

## Workloads

| Experiment | Participants | Execution | Budget unit |
| --- | ---: | --- | --- |
| loom | 1 | Restricted interpreter, 200 assignments, initially blank writable memory and archive | Action |
| quarry | 1 | Restricted interpreter, maintain an embedded SQL database | Action |
| raw-c | 1 | ARM64 VM, same 200 assignments as Loom | Action |
| team | 2 | ARM64 VM, 12 cumulative services with simultaneous file replacement | Round, maximum 12 |
| tideglass | 2 | ARM64 VM, eight cumulative interactive world milestones | Round, maximum 48 |

The solo ceiling is 4,096 actions. A team round has up to two build requests. In Tideglass one additional optional reply per participant can run during a round. The direct channel delivers replies to the next build. The delayed comparison holds short replies for one extra round. The next-round condition uses no extra reply calls. Set `--channel direct`, `--channel delayed` or `--channel next-round` when starting Tideglass. Message delivery does not interrupt an active generation. An interrupted request can consume quota again when retried.

## Repeat, stop and inspect

```sh
python3 -m rebirth stop runs/world
python3 -m rebirth resume tideglass runs/world --agents agents/pair.json --steps 2
python3 -m rebirth export runs/world
python3 -m rebirth run raw-c runs/native --agents agents/solo.json --steps 1 --seed example-17
python3 -m rebirth audit runs/native
```

Steps are the cumulative ceiling, including already committed work. A stop requests the next action or round boundary. The resume command checks the configuration file digest, seat names and machine image. It does not verify external executable contents, weights or upstream behavior. Use identical seed strings on matched Loom and raw C runs to pair the original grader inputs. Different inference results remain possible. Audit re-executes stored submissions with and without prior runtime state and reports retained, lost and rescued successes. It does not generate new responses. The study-specific full archive reproduction is documented in [the reset study](rebirth-study.md).

Each run owns a manifest, current status and SQLite history or team checkpoint. The replay is generated on exit or by export. Tideglass also saves Submissions.html. The workspace index watches child directories. Select an entry to inspect a snapshot, or use watch for the live per-run feed. An observer never starts an inference call. The **manifest and history are private working records**. Review reports before sharing them. They include public messages, submitted code, failures and task context. Keep the generated materials out of subsequent model requests.

## Repeatable operator check

```sh
python3 -m unittest test_rebirth test_team_mail test_state_replay test_studio
python3 -m unittest discover
```

The first command covers the portable interface, isolation of adapter environment variables, interrupted jobs, delivery, reset controls and viewer routes. The second includes historical experiments. For a full native check, use `python3 -m qa.rebirth_smoke --build`. It uses scripted fixtures and your local Docker daemon. Never run unreviewed adapter commands. The agent's host process is trusted and can access resources available to the operator.
