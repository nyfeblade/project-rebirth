# Project Rebirth · Quarry

Quarry gives a signed-in Opus 5.5 instance a continuing engineering job in Loom. Its only durable workspace is a zero-initialized 64 KiB image. The agent owns the schema implementation, algorithms, tools, notes and address layout. Project Rebirth supplies a SQL contract, native dispatch verification and feedback on disposable clones. See the exact contract in `genesis2/quarry.py`.

Start with a qualified Claude Code lock from the lab. Put it at `../ClaudeCode.lock` and use a new private directory for each experiment. Running the worker consumes subscription usage. Its $25 threshold is based on CLI estimates and cannot control account charges.

```sh
mkdir -m 700 ../Quarry
python3 -B -u -m genesis2.quarry_run ../Quarry
```

In another terminal after the worker starts, launch the local read-only viewer and open the printed URL directly on this machine.

```sh
python3 -B -u -m genesis2.quarry_watch ../Quarry
```

Create an empty file named STOP in the run directory for an orderly stop. Keep the viewer running to produce Replay.html and validation.json. The live endpoint shuts down five minutes after the worker finishes. Test a disposable copy with `python3 -B -m genesis2.quarry_console ../Quarry/best.bin`. Enter one SQL statement per line.

The test oracle uses only locally generated SQL statements. It never evaluates model-provided SQL on the host. The outside observer can read submitted programs and results. No inference is needed to use a finished image. A score measures the tested subset of behavior. It says nothing about whether the agent invented better tools. Inspect the action history for actual reuse.
