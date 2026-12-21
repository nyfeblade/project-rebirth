# Project Rebirth · What survives a reset?

**An offline replication kit for a retrospective study of two Astra 6.3 runs.** Open [the interactive report](index.html) in a browser to explore the original decisions, including the one rejected action. This directory contains saved public source, test inputs and measurements. No model account is needed. The report works without a server.

## The finding

The same model completed the same 200 specifications in each of two environments. We took each submitted action exactly as written, cleared any earlier working memory and removed earlier submissions from the runtime. We ran the action, then tested the product it created. All 400 originally accepted submissions still passed.

| Measurement | Loom | Freestanding C |
| --- | ---: | ---: |
| Actions including retries | 201 | 200 |
| Accepted submissions | 200 | 200 |
| Actions that changed persistent bytes | 201 | 0 |
| Accepted submissions passing from blank state | 200 | 200 |
| Additional cases passed from blank state | 3,232 | 3,232 |
| Reported input and output tokens in the original runs | 447,163 | 441,335 |

This is a result about the dependencies of **fixed programs**. The original prompts included earlier source and observations. The model could have learned from them, copied them, or recovered from an earlier error. Removing runtime state after generation leaves all of those pathways intact. The evidence cannot establish whether the model would have generated equally good software from a blank prompt. There are two trajectories and 200 paired specifications in 20 families. Treating the 400 accepted programs as independent replications would exaggerate the evidence.

## A concrete example of the confound

We reconstructed every original user prompt from the saved events, immediately preceding memory image and prompt templates. Of the 399 prompts after the first action of each run, 378 contained the entire preceding source as an exact substring. The breakdown was 179 of 200 Loom prompts and 199 of 199 C prompts. This measures exposure. It cannot establish copying or a causal effect on the model.

Loom action 225 recorded the Ferry queue only after departures. The checker found a case where swapping an arrival and a departure changes the first measurement. The retry prompt included both the prior program and that counterexample. Action 226 moved the recording line outside the departure condition and adjusted the comparison loop. That submission passed from blank memory. Replaying a finished fix leaves its author’s access to debugging information untested.

## Reproduce the central check

From the extracted Rebirth directory, using Python 3.11 or later, run the following command. Only the standard library is required.

```sh
python3 -B -m genesis2.rebirth_evidence records.json
```

The default command replays all 201 Loom actions in the restricted interpreter. It rebuilds expected answers from the specification code, checks the earlier failed attempt and verifies all 200 successes. The C sources are available for inspection. The optional C replay requires the matching trusted Apple Silicon RawC guest, kernel and initial filesystem from the experiment. These binaries are excluded from the portable kit. Only use a guest that you trust independently.

```sh
python3 -B -m genesis2.rebirth_evidence records.json --c-vm /absolute/path/to/RawC
```

The full lab also checks the original, unmodified history against the saved artifacts. From GenesisLive, with the two completed experiment databases next to it, use new output paths.

```sh
python3 -B -m genesis2.state_replay loom ../Continuum loom-reproduction.json
python3 -B -m genesis2.state_replay c ../RawC c-reproduction.json
python3 -B -m unittest test_state_replay
```

## Method and limitations

- The original check used 24 examples per accepted program. A fixed boundary example recurs in the three batches. The extra tests came after the runs. They use six repeated boundary sequences and a mixed sequence at every permitted length. They share the original reference implementation. Passing provides limited coverage and cannot rule out a shared grading bug.
- The first run uses Loom, an interpreted language with a 64 KiB image. The original runtime could read 104 earlier Quarry snapshots and preceding Loom actions. In the reset condition the action starts with zeroed bytes and no archive. Its own installation writes are retained for the customer calls. Zero archive accesses were observed during full replay.
- The C run uses freestanding compilation and execution in an offline virtual machine. The baseline reinstalls earlier records in order. The second guest never receives a record. The verifier checks that startup leaves all 65,536 persistent bytes zero before reusing that guest. This test establishes that earlier C records were unnecessary on the exercised cases. It cannot count native reads.
- The replay verifies the original Loom memory images and native image digests. The full test suite includes a deliberately dependent Loom program that fails after a reset. This positive control demonstrates sensitivity to at least one true dependency.
- The single failed attempt on Ferry / Stability is in the record. The next action fixed it. The original inference settings, memory interfaces, client paths and prompts differed between runs. Avoid rankings based on token totals or task counts.
- These were exploratory development tasks. Their included inputs are now public to anyone with this kit. Keep them separate from new evaluation material.

The [successor study](protocol.md) describes a prospective test of whether a future team can use what earlier teams leave behind. No results from that proposed study are claimed.
