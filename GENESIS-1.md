# Genesis

A local experiment in whether a frozen model benefits from the tools it builds. Each world starts with an empty table. The model can write expressions, execute them on examples and see the outcome. Each new worker gets a clean context and sees the surviving definitions. It can change them, delete them or invent new ones.

## Start here

Use Python 3.11 or later from this directory. No package installation. The saved Qwen run works offline.

```sh
python3 genesis.py report examples/qwen.jsonl --inspect
python3 genesis.py verify examples/qwen.jsonl
python3 genesis.py demo demo.jsonl --worlds 3 --workers 2 --select
python3 -m unittest
```

The demo uses a handwritten policy that knows the solutions. It tests the apparatus. Use a fresh output name each time. For live experiments start the local Ollama service with the pinned qwen3:8b or qwen3:4b weights in provider.py. The builder verified both tags on this Mac. The CLI never pulls models.

```sh
python3 genesis.py run first.jsonl --worlds 1 --generations 5 --budget 40
python3 genesis.py report first.jsonl --inspect
python3 genesis.py run --help
```

The default two worlds, three generations, one worker and two tries reserve at most 48 calls. Maximum calls equal worlds × generations × (workers + 3) × tries. The cap is checked up front. Each prediction is limited to 512 tokens. Each of the two manifest checks and chat request has its own 120 second deadline. Ctrl-C stops the run. A partial file preserves previously flushed events for diagnosis. Use a new file to restart. A missing service, changed digest or malformed response ends the run. There is no automatic fallback.

## Reading a trial

1. Training rotates through total, reversal, rejection of zero changes, joining interleaved histories and undoing two changes. Workers act sequentially. Four public examples decide whether each proposed transaction commits. A passing expression can overfit. The next worker can overwrite a useful tool.
2. After the last worker of each generation a new agent receives a related task. It must double the total or append the total to a list transformation. Each arm sees identical examples and seed. The first proposal passing public examples is locked. Twelve fresh lists of lengths 6 through 17 decide the score. All evaluation changes are discarded. No hidden feedback goes to the model.
3. Inherit gets the world's definitions. Empty removes the entire bank. Equipped gets five human functions. A paired win means inherit alone passed against that control. Costs include failed attempts. Fuel counts visited expression nodes, including each slice. Model seconds include local request overhead. Token counts come from Ollama. Reuse counts attempts that called at least one unchanged binding, even on failures. Inspect raw proposals and used names to tell an unchanged rewrite from a direct call.
4. Optional --select copies the higher training score's table into its paired neighbor after evaluation. Ties and an unpaired final world survive unchanged. Parent indices in logs start at zero. Temperature zero can produce identical behavior across worlds. Example variation helps but cannot ensure diversity. Descendants share ancestry.

## What is isolated

The guest receives only the text assembled in engine.prompt. Its sole action is JSON. A private interpreter walks an allowlisted expression tree. It has no host-language evaluation, shell, filesystem, package system, network operation, agent tools or hidden oracle access. Guest data consists of bounded integers and flat lists. A stored function can also return a constant. The host owns the log, budgets, reference answers and selection. The model has its pretrained knowledge. The syntax and iteration limits are human choices.

Isolation applies to guest operations. The Python process, parser, local Ollama service and operator remain trusted. This does not attest OS or hardware isolation. Use a dedicated offline host for sensitive experiments. No confidential data is needed. Scripts are local and unpublished.

## Evidence and further work

JSONL stores the header, each attempt, optional ancestry events and completion marker. Replay reruns the grader and state transitions and checks ordering and results. It trusts the recorded live responses and usage. It cannot prove authorship, detect every coherent rewrite or reproduce model sampling. Keep the matching source revision. The first 500 characters of a proposal appear in inspect mode. The full response remains in the log.

See [pilot](docs/pilot.md), [experiment roadmap](docs/plans/roadmap.md), [spec](docs/spec/spec.md), [traceability](docs/spec/trace.md), [decisions](docs/decisions.md), [phase zero](docs/spec/phase0-findings.md) and [build contract](docs/plans/build.md).

The [second live record](examples/workers.jsonl) shows two workers sharing definitions across generations. See the [pilot notes](docs/pilot.md) for results and limitations.
