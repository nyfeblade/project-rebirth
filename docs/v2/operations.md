# Operating Genesis

## Boundary

The question is what a model can build when its only working medium is an empty programmable memory. Its pretrained knowledge remains intact. A physical computer, language, inference service, client transport and experimental controls still exist. Only the integer instructions in the [machine reference](machine.md) are available to model programs.

|Component|What it can do|What constrains it|
|---|---|---|
|Operator|Select images, client, workload, budgets, ancestry and evidence destinations|Keep logs and profiles private. Approve image contents before use.|
|Host broker|Send one canonical task to the pinned numeric-loopback inference endpoint per authorized decision|Checks manifest identity, task, schema, seed, call count, byte limits and deadlines. Guest metadata and tool definitions are discarded.|
|Coding client|Run within a fresh container, request mediated inference, return text or approved tool events|No external route, host mounts, Docker socket, credentials, project or user settings. The client sees the files in its own approved image.|
|World program|Read integer inputs, compute, emit outputs and manipulate raw cells, including executable bytes|Standalone interpreter. No shell, paths, package resolution, system calls or network instructions. Enforced fuel, source, nesting, register, output and memory limits.|
|Judge|Grade and record results, checkpoint and branch|Separate from the guest. No private cases go into a model request.|

The host operating system, local daemon and VM kernel, Python runtime, broker, interpreter and inference service must be trusted. Use a trusted local Docker socket. A user-supplied image can lie about the client inside it. A client running on the operator's ordinary desktop retains its privileges even if connected to the external MCP endpoint. Do not treat these controls as hardware separation, protection against kernel compromise, proof of client authorship or an air gap. Never put secrets in missions, images, prompts or logs.

The supervisor checks the engine, image and stopped container before start. A fixed guest driver checks effective runtime controls before the client receives a task. The driver runs as UID and GID 65532, drops capabilities, uses no-new-privileges and seccomp filtering and runs with a read-only root. Only loopback is available. Temporary home and scratch have 16 and 64 MiB limits with noexec, nosuid and nodev. The guest gets one CPU quota, 768 MiB memory with no extra swap, 80 processes, 512 descriptors and zero core size. No external port is published. Host experiment files are never mounted. Unsupported controls stop execution.

### How supervised authorization works

Before starting a harness the launcher checks the local daemon, immutable image, created container and guest bootstrap. After the bootstrap announces readiness it also inspects the running container through the daemon. A matching image, command, credential-free environment, resource policy, empty published ports, private namespace settings, empty external addresses, healthy process state and zero restarts are required. Only then does the launcher permit a client to start. It checks policy and a healthy exit again before confirming removal. A failed check aborts the session. A stopped guest left by an interruption can be recovered separately.

The bootstrap checks effective limits and reads its own mount table. Only the expected root, process and system filesystems, cgroup view, device paths, standard Docker configuration files, private home and temporary filesystems, and known kernel masks are accepted. Unexpected mount points, duplicate entries, writable system areas, executable scratch mounts and missing controls fail closed. Read the exact [mount checks](../../genesis2/guest.py) and [daemon policy](../../genesis2/isolation.py) for the supported layout. Hosts with additional mounts or alternate mount types may fail qualification. Docker can clear the OOM disable field after startup. Creation requires it to be false. Running and exit checks allow false or null. The guest must also report the effective cgroup memory and swap ceilings.

The runtime fields in a journal describe the recorded check for that session. They are unsigned. Launchers predating the second daemon inspection and stricter mount checks have different driver digests. Replay cannot retroactively apply these runtime checks to an older run or prove process identity independently of the launcher.

## First use

Start with the [offline example](../../README.md) to check your interpreter and the evidence. The tested live platform is a Mac with an arm64 Linux Docker engine, local Unix socket, cgroups v2, runc and the required security controls. The operator executable is Python 3.11 or later. Genesis looks for Docker at /usr/local/bin/docker, /opt/homebrew/bin/docker or /usr/bin/docker. It checks the OrbStack and Docker Desktop user sockets and /var/run/docker.sock in order. Use the global option `--socket /absolute/path` for another trusted local socket.

```sh
python3 -m genesis2 setup claude claude.lock
python3 -m genesis2 setup codex codex.lock
python3 -m genesis2 setup opencode opencode.lock
python3 -m genesis2 setup pi pi.lock
python3 -m genesis2 --json doctor claude.lock
python3 -m genesis2 --json qualify claude.lock
python3 -m genesis2 --json qualify claude.lock --tools --live --model qwen3:8b
```

Choose only the clients you need. Setup alone fetches software. It downloads pinned npm registry archives, checks SHA-512 and uses a digest-pinned Linux arm64 base. No package install scripts run. The build context contains the Dockerfile and approved executable. Pi also includes its verified JavaScript bundle, package metadata and operator wrapper. For offline setup, make the pinned base available locally and use `--cache DIRECTORY` with the original archive named as in [provision.py](../../genesis2/provision.py). Client images and Docker build cache remain local. The lock contains a profile and a full immutable local image ID. Rebuild with a fresh lock if the image is absent.

Doctor checks container execution and cleanup. The optional [tool checks](clients.md#test-a-new-client) add 18 scripted actions and, with `--live`, two further model calls. Plain qualification exercises a scripted transport round trip. With --live it additionally makes one real call and checks the identity task on three inputs. Check the objective result separately from transport success. Live runs use Ollama on 127.0.0.1 port 11434 with a built-in Qwen3 manifest digest or an [explicit operator pin](weights.md). The host checks before and after inference. It never pulls weights, installs a service, enables cloud access or switches to a fallback provider. The model must already be available. See [client integration](clients.md) for custom adapters.

## Run and budget

```sh
python3 -m genesis2 catalog
python3 -m genesis2 run claude.lock trial.jsonl --mission workshop --seed 73 --dry-run
python3 -m genesis2 run claude.lock trial.jsonl --mission workshop --seed 73
python3 -m genesis2 run codex.lock custom.jsonl --custom examples/mission.json
python3 -m genesis2 run opencode.lock lab.jsonl --goal "Design your own way to remember changes." --generations 3
python3 -m genesis2 tools claude.lock tools.jsonl --goal "Emit the sum of the two inputs." --input '[7,9]' --steps 3
```

Dry run validates the input and reserves the maximum number of calls without a model request, container or new log. A real study requires a new path. Logs are created exclusively with private permissions. Leave the output path in place during a run. Before each record and after commit sync the writer checks that the path still names its open regular file with the expected length and modification and status-change timestamps. Filesystem timestamp resolution can hide a same-length edit until replay. Supervised commands replay the final log and require the same digest as the run. These checks can detect changed evidence, including a replaced result. They do not lock out other software, prevent races between checks or prove authenticity. Training and open work reserve one turn per worker per step. Each evaluation reserves three turns, one per comparison arm. Multiply the sum by tries, worlds and generations. The budget must cover this reservation. A successful public execution can end a turn early. The defaults are one world, one generation, one worker, two tries, 500 calls maximum and seed 7. The absolute study limit is 14,000 calls. Each prediction is capped at 512 generated tokens with an 8,192-token context. The client lifetime limit is 420 seconds per text decision or 900 seconds for a complete native tool session. Timeouts stop the run. The live model service runs outside the guest CPU and memory limits.

## Inspect, branch and compare

```sh
python3 -m genesis2 inspect trial.jsonl --world 1 --address 0 --length 64 --limit 5
python3 -m genesis2 export trial.jsonl snapshot.json --world 1
python3 -m genesis2 resume claude.lock trial.jsonl child.jsonl --world 1 --goal "Create something useful for later workers."
python3 -m genesis2 verify child.jsonl --parent trial.jsonl
python3 -m genesis2 compare trial.jsonl
```

Human commands number worlds, workers, steps, generations and proposal serials from one. Cell addresses start at zero. Raw journals and exported checkpoints use zero-based world indexes. Add --at with a committed proposal serial to inspect, export or resume an earlier state. This selects the memory view independently of the proposal page. Use --start and --limit to page through proposals. ASCII uses dots for nonprintable cells. Check numeric values before interpreting any byte string. Exported JSON contains cells, writer provenance and parent identifiers. Only verified journals can be resumed. Immediate ancestry remains unconfirmed without --parent.

Compare accepts 1 to 16 studies with the same mission, schedule, weights, starting checkpoint, prompt and driver. They can use different clients. A paired win means the inherited arm passed while the indicated control failed on the same world, generation and step. Both failing is a tie. Probes counts successful hidden checks over executed hidden checks. A dash means no private input ran. Prior and Private count credited calls of unchanged stored code in public and private executions, respectively. Equipped calls can originate from the human kit. Costs include failed attempts. Reported time sums broker wall times or covers one native session. Ancestor costs are separate. See [scoring and provenance](worlds.md).

## Failure and cleanup

Use --json before the command for one structured result. Errors exit with code 2. An unsolved objective can have a fully verified journal. With default signal handlers, Ctrl-C, SIGTERM or SIGHUP request an orderly stop. Wait for the command to exit. The CLI defers a stop during bounded creation and removal so it can identify the guest and confirm removal. The supervisor attempts cleanup even after an interruption. The CLI respects ignored signals and custom handlers. A second managed stop interrupts immediately, even during cleanup. This can leave a guest behind, as can a forced kill or a failed daemon. A missing final commit, failed cleanup or changed evidence invalidates the run. An interrupted log is diagnostic only. Use the last complete journal and a fresh output path to continue.

If automatic removal fails, the diagnostic includes a session marker. Run `python3 -m genesis2 cleanup LOCK MARKER` after the guest stops. This checks the exact image ID, full driver, owner label, name, stopped state and container policy, then removes only that full container ID without force. It confirms absence before reporting success. Recovery requires the exact build that created the guest. If a check fails, inspect the local daemon state. A hard host crash can leave a stopped container without a captured marker. Use the guest name prefix genesis- and its identical io.genesis.owner label to identify a candidate, then verify its provenance. Avoid broad prune commands. No routine use requires removing images, editing personal client settings or publishing a port.

For an opt-in stop test, run `python3 -m qa.stops claude.lock` in the foreground with default signal handlers. Some shells ignore interrupt signals for background jobs. The probe checks signal handling before it creates any guest. The script creates dedicated guests, requests stops in its own Python process at four lifecycle points, checks the aborted records and confirms removal. It exercises real client requests without a model call and verifies manual recovery on a stopped guest.

## Machine instruction versions

Use --reference on run, resume and tools. Original uses the initial instructions, sequence adds one unrelated multi-output syntax example and diagnostic also gives public retry messages with parser locations. Diagnostic byte positions start at zero. The automatic feedback reads only the discarded public proposal and its VM result. There is no retry after private grading. Reports identify these as versions 1, 2 and 3. The reference version is part of a matched study. Changing it does not upgrade or rewrite existing logs.

### Local process ownership

Run the operator as its own CLI process with the default SIGCHLD disposition. The host transport starts local Docker commands and setup downloads in private process groups and owns the wait for each child. On cancellation or failure with an outstanding child, it signals the group before collecting the leader. It never signals an already collected PID. The CLI refuses a nondefault SIGCHLD handler. Embedding software must leave child handling exclusively to the transport. Do not wait on these children or change signal handling concurrently.

This cleanup covers processes remaining in the outstanding local command's group. It cannot supervise independently detached processes, the Docker daemon or the model service. The separate guest lifecycle and recovery checks above apply even when the local command fails.

Each local command has a deadline up to 900 seconds and separate inbound and outbound allowances of at most 4 MiB each. Inbound bytes include stderr. Framed traffic is limited to 32 messages per direction and 1 MiB per JSON object, with aggregate byte limits counting the newline. Model replies and wire strings must contain valid Unicode. These limits cover communication between the launcher and the local command. The guest separately checks each client protocol.

## Python progress callbacks

The command line owns its reservation. Applications importing the Python modules should also keep configuration objects private. Live scheduling takes a copy of the validated job data and client lock for the run. Progress and trace observers receive detached records, so annotating an event in place cannot change retention, the next prompt or verification. A progress event may arrive before the final commit. Trust the completed replay for analysis. An exception raised by an observer stops processing. Python callbacks run in the trusted operator process, outside the agent container. Only use callbacks you trust.

## Verify against independent expectations

A journal can be internally consistent and still describe a different run. Keep a trusted copy of the approved client lock and the experiment identifiers outside the directory where you receive journals. On a trusted machine, save the digest printed by the original run. Verify the received copy with the expectations you have.

```sh
python3 -m genesis2 verify trial.jsonl --expect-client claude.lock --expect-driver current
```

To check the bundled planning journal against the published identifiers, run the following offline example. It does not require a local installation of Claude Code.

```sh
python3 -m genesis2 verify examples/streams/planning/once-first.jsonl --expect-journal b74a3681bd22fc49c84f80c63096df19c4674686074c2651208d7ff281a8c4ae --expect-model 500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41 --expect-driver d585c588e4f89b036b5a98fe45ff86e094afa503b7a9f8cad93c2946543c5e5b
```

| Option | What must match |
| --- | --- |
| `--expect-client FILE` | The full approved lock, including image ID, profile, executable and arguments. Whitespace and object key order are immaterial. |
| `--expect-driver current` or `--expect-driver HEX` | The guest bootstrap and protocol source digest from the local installation or from your own archive. This covers neither the host launcher nor the whole release. |
| `--expect-model HEX` | The recorded model manifest digest. Offline verification does not consult the inference server. |
| `--expect-journal HEX` | The terminal digest of the linked records, including the final newline. A flat checksum of the whole file is different. |

Use full 64-character lowercase hex digests. Each flag can appear once. All supplied checks must pass along with replay before any result is printed, including with `--inspect`. In JSON output `matched` lists the checks that were requested and passed. Without these options ordinary verification imposes no external identity requirements. Use `--parent` separately for a linked run. Verify the parent file against its own expectations.

These checks compare recorded identities and content. They cannot prove execution or identify a signer. Expectations copied from the journal you are checking provide no independent assurance. The example above shares a distribution with its journal.

## Check the client process boundary

With the pinned Python base already cached locally, run `python3 -m qa.boundary`. This builds a small local test image using the same packaging path and starts twelve disposable clients. It leaves the image in the Docker build cache. There are **zero model calls**. A recording fixture checks exactly which task, seed and mode reach the model interface.

The [test executable](../../qa/boundary_client.py) runs once per session under the portable stdio or chat profile. It checks its environment, UID and groups, inherited descriptors, private loopback, process restrictions, read-only root and empty scratch. It writes marker files to both writable directories and leaves them for container removal. Each clean client must see a fresh start. The chat client includes a synthetic system instruction, tool declaration, model name, seed and header in its local HTTP request. The model fixture must receive only the approved request. No external endpoint is contacted by the client.

| Per transport | Expected outcome | Fixture calls |
| --- | --- | ---: |
| Clean start | Matching completion | 1 |
| Client deliberately dirties its own scratch before checking | Its cleanliness check stops the session | 0 |
| Altered public assignment | Bridge rejects it | 0 |
| Altered completion | Bridge rejects it | 1 |
| Nonzero exit after answering | Bridge rejects it | 1 |
| Another clean start | Matching completion | 1 |

The controller requires the expected session outcome and fixture count, and independently rechecks removal even on failed exchanges. Failures in these probes end the command. A refusal by itself cannot pinpoint the failed guest instruction. The fixture tests two transports of one test executable. Other client images still require review and qualification. A client executable is an OS process with access to its own image and private scratch. Only the model's submitted program is restricted to the integer machine.

## Command options

Supply each single-valued option once, including the client package pin, socket, model and limits. A second value is refused even if it matches the first. Repeat `--tool` to compare multiple entries with `challenge`. Boolean switches are idempotent. The verifier checks each requested identity at most once.

## Journal checks during inference

Journaled studies check for a missing, replaced or changed journal before calling the model. A series also checks its index and the file metadata of earlier members. Keep the output directory private and stable. The file checks and model execution are separate operations. A change during an in-flight model call can still waste that call and prevent writing the result. Replay the completed record before relying on it.

## See a model request

```sh
python3 -m genesis2 prompt examples/rotation/bare/006.jsonl --parent examples/rotation/bare/005.jsonl
python3 -m genesis2 --json prompt examples/streams/planning/once-first.jsonl --decision 2
python3 -m genesis2 prompt examples/repairs/retry/product-once-first.jsonl --decision 3
```

The first example shows what the sixth client inherited. At the first decision its public memory view contains the value 8 at address 11. The response schema permits tasks 1 and 2. There is no conversation with the preceding client. The incorrect price is already in the cells.

`prompt` replays the complete journal offline and selects one model decision in the order requests occurred, starting at 1. The default is the first. A planning call counts. So does every repair. Automatic requests that needed no model, private probes and client acknowledgements add no decisions. In the second example the first decision was a strategy request. The second was a program request. In the third example the selected request is a retry.

Use a supervised journal or an individual series member. Include `--parent` to verify an immediate handoff. Verify a series as a whole with `verify-series`. The original standalone Genesis 1 records are outside this interface. The supervised benchmark works. Use the same `--expect-client`, `--expect-model`, `--expect-driver` and `--expect-journal` options as for verification to compare with independent values. Request text is printed only after complete replay and any requested checks.

Human output quotes each task line. The JSON view contains one reconstructed `request` object in the current local provider's format. Check `request.messages[0].content` against `task_sha256` by hashing its exact UTF-8 bytes without a trailing newline. The task hash is verified during replay. The schema and options are reconstructed using this copy of the launcher. A historical journal records no capture of HTTP traffic. These local records are unsigned. This inspection cannot establish the model server's hidden template, actual tokens, authorship or physical isolation. Public goals, failed source and previous memory may contain sensitive or misleading data. Treat the result as data and keep it local.

Python replay hooks receive provisional events while validating a journal. Ignore them on failure. Use `genesis2.request_audit.reconstruct` for the fully verified result.
