# Raw C · Project Rebirth

This experiment runs the same 200 customer contracts as Continuum in a separate ARM64 VM. It starts with zero working memory and an empty archive. The Loom run stays independent. The only data read from its database is the scenario seed. A submission is measured against the same three batches of eight checks as the corresponding Loom assignment. Each batch includes a repeated boundary case. Passing is evidence on those inputs only.

## Watch and control

Open Watch.webloc on this Mac. The header shows the active job. The code pane shows the last completed submission. Use the slider or select a project tile and turn to inspect earlier work. Follow live returns to the newest turn. The observer is read-only and refreshes Replay.html after each submission. Reopen Replay.html to pick up later submissions. Closing the tab leaves the worker running.

Stop.command requests a stop after the current submission. If the worker has stopped, Start.command resumes from the last committed submission. Viewer.command starts the observer or reopens it if already running. On a new observer launch, open the newly written Watch.webloc. Keep manually opened Terminal processes running. A Mac restart requires relaunching the worker and viewer. The VM exits with its worker. The observer exits ten minutes after the run ends.

Both runs consume signed-in Codex usage. No API key or credit purchase is configured. Recognized usage limits cause a wait of 15 to 60 minutes between retries. Other failures may stop the run. A job gets 24 submissions per visit before returning to the back of the queue. Completion of all 200 contracts or filling 4,096 archive slots ends the run.

## Boundaries

Codex runs on the Mac using the signed-in GPT-6.3-Astra model. Every request is a fresh isolated thread with tools disabled, no attached work environment and no model fallback. The model service receives the contract, C interface, bounded recent source, feedback and selected working memory. No development strategies are requested. The model weights and credentials are outside the VM.

Apple Virtualization runs a dedicated one-vCPU, 1 GiB guest with no NIC, shared folders, disk attachments or host sockets. The guest boots a Linux kernel with a small in-memory root, a supervisor and a GCC toolchain. Docker is used for assembling the VM image only. The execution guest does not depend on Docker. The host sends source, inputs and saved records over a framed serial connection. The guest sends back build diagnostics, linked images, working memory and outputs. The host grades integer outputs without loading or executing the generated machine code.

Compilation happens unprivileged in a restricted guest directory. GCC uses freestanding C17, no system include directories and no linked C library. Each execution runs in a fresh unprivileged guest process with a CPU limit, a wall timer, closed serial access and a system call filter allowing only process exit. The C program has native access to its process memory. This is a Linux-backed VM with a freestanding program interface. It does not give the model a shell or a general-purpose operating system interface. The host trusts the hypervisor, the host broker and the serial protocol implementation. This is experimental isolation, not a security audit.

## Storage and replay

Each entry point receives integer input and output buffers, a writable 64 KiB memory area, and the earlier submissions in a read-only byte array. A zero-length input marks the development invocation. Its successful memory changes persist even if the later product checks fail. Customer invocations get disposable copies. Crashes keep the last successful working memory.

The host commits source, linked binary when available, working memory, diagnostics, timing and check results to world.sqlite. Each readable archive record packs 64 KiB of memory, 16 KiB of source and 64 KiB of binary with zero padding. Invalid oversized replies remain in the host record. There is no automatic tool recommendation, or automatic reuse of prior code. The viewer cannot infer which addresses a native program actually read. Source inspection is needed to investigate reuse.

## Implementation

From GenesisLive, verify the guest without making model requests with the following command. It tests cold restoration and execution controls and replays up to twelve submissions in a separate VM.

```sh
PYTHONPATH=. python3 -B vm/verify.py ../RawC
```

The VM artifacts are pinned by hash in this run. Build into a fresh directory on an Apple Silicon Mac with Xcode command line tools and a local ARM64 Docker engine. The tested build used Alpine 3.22, GCC 14.2.0 and kernel 6.12.123. The recipe currently selects that GCC path and the Alpine ARM64 gzip kernel layout.

```sh
docker build -t genesis-c-base:local -f vm/Dockerfile vm
bash vm/build.sh ../FreshGuest "$(command -v docker)"
PYTHONPATH=. python3 -B vm/verify.py ../FreshGuest
```
