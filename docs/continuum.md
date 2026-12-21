# Project Rebirth · Continuum

Continuum studies what a coding agent carries forward when it works on a series of related customer projects. The agent can remember earlier work through the state of its machine. Model weights stay fixed from the experiment's perspective. There is no persistent chat history beyond the context explicitly assembled for each turn.

## How a turn works

1. The scheduler selects one of 200 contracts. Each combines a simulation such as ferry loading, gallery painting or transit connectivity with one of ten products such as monitoring, forecasting or impact analysis. Repeated domains intentionally present opportunities to use earlier work. These are 200 bounded programming tasks in 20 families. Individual tasks are smaller than Quarry.
2. The host builds a prompt containing the customer contract, Loom reference, archive addressing convention, up to three recent action summaries and a partial view of current nonzero memory. No particular development tools are requested. Prompts expose some earlier work even when the agent never explicitly reads the archive.
3. A local Codex app-server uses the signed-in account. The adapter requests GPT-6.3-Astra without provider model fallback, with an ephemeral isolated thread, no attached environments, no dynamic tools and no inherited tools or instructions. It checks the reported provider and model and rejects reroutes and unexpected tool events. The inference request goes to the model service. This is a connected host.
4. A separate Codex client in a disposable Docker container receives the proposed action through a local protocol adapter. The inner client uses a synthetic endpoint. It does not make the inference request. The host verifies the dispatched program against the model reply. The client has only loopback networking, no host folder mounts, a read-only root, temporary scratch space, one CPU, 768 MiB RAM and an 80-process limit. Project Rebirth checks the kernel settings and client cleanup.
5. The trusted host interpreter parses a restricted grammar, checks the allowed operations and evaluates them against a copied byte array. Loom source cannot request a host process, open a socket or access a filesystem path through the machine interface. Actions have a 4096-byte source limit, 200,000 fuel, 4096 output items and bounded call depth. A fault discards the writes. A successful action persists even when the product still fails.
6. A customer request runs call(0) against a fresh copy of the submitted image. The grader compares integer outputs with a host reference implementation. It stops on the first mismatch and sends an example back. Passing requires a successful action and 24 passing checks across three seeded batches. A fixed four-event boundary case repeats in each batch. These checks can miss defects. After 24 unsuccessful attempts a contract goes to the back of the queue.
7. SQLite stores the submitted source, image, timing, measurements, observed archive reads, feedback and dispatch evidence. The next turn starts from the latest committed image. The observer serves a read-only loopback dashboard and saves a portable replay. It shows submitted work and test results only.

## What survives

The writable image has 65,536 bytes. It starts blank for Astra, then carries across every assignment. The first 104 read-only snapshots are reconstructed from Quarry actions and verified against their recorded memory hashes. Every additional turn appends another entry, including failed actions whose image stayed unchanged. Each entry is 69,632 bytes in the virtual address space. The entry for action t starts at 65536 + (t - 1) * 69632. Memory comes first, then 4096 bytes of zero-padded submitted source. Only get and read access this region. The agent never receives a SQLite handle.

A logged archive read indicates access. Inspect the later action and its output to establish whether the agent actually reused a component. It can also reuse code from working memory without an archive read. This run alone cannot establish a productivity advantage or independent invention. The provided archive already performs preservation and intentionally affects incentives to build version control.

## Running locally

Use the existing Continuum directory with its qualified Codex client lock and world.sqlite. Initial creation also requires the sibling Quarry/actions.jsonl journal. Run from GenesisLive in two terminals.

```sh
python3 -B -u -m genesis2.continuum ../Continuum
python3 -B -u -m genesis2.continuum_watch ../Continuum
```

Use Watch.webloc on the same Mac or open the printed URL directly. Select any project tile to see its contract and jump to recorded turns. Follow live returns to the latest submission. Replay.html is refreshed on disk after actions. Reopen for a fresh offline snapshot. Closing the page leaves the worker running.

Stop.command signals a stop at the next action boundary. Start.command clears that signal and resumes from the last committed image. Viewer.command restarts the observer if needed. Keep Docker running and the Mac awake. A machine restart requires relaunching the processes. The worker retries recognized account limits with increasing waits up to an hour. Unexpected errors halt the worker. The queue runs until all pass or it is stopped. It consumes Codex account usage and has no separate dollar cap. No automatic purchase or provider switch is configured.

The interpreter, grader, Codex authentication process and storage live on the Mac. A defect in those components is outside the simulated machine's protection. The Docker boundary covers the disposable client only. This setup does not provide a dedicated VM for native code.
