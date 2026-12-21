# Can the agent automate its own job?

A stream is a sequence of requests. The agent can do each job itself, or install a program that takes over until the job changes or the program stops producing output. Each request has a public input. A successful response is a nonempty vector of integers. **Delivery is ungraded.** An agent can automate the wrong answer.

## Try it

Use any qualified [supervised text client](clients.md). Begin with a dry run, which contacts neither Docker nor the model. The same plan can run with automatic handling available or in manual mode.

```sh
python3 -m genesis2 stream claude.lock examples/streams/service.json choice.jsonl --seed 125 --dry-run
python3 -m genesis2 stream claude.lock examples/streams/service.json choice.jsonl --seed 125
python3 -m genesis2 stream claude.lock examples/streams/service.json manual.jsonl --seed 125 --manual
python3 -m genesis2 verify choice.jsonl
python3 -m genesis2 inspect choice.jsonl
python3 -m genesis2 report choice.jsonl choice.html
```

Each actual run needs a new journal path. The [sample plan](../../examples/streams/service.json) has two blocks with different jobs. Each command reserves up to twelve model decisions. Use `--model` to select [local weights](weights.md). Use the global `--json` option before the command for full machine-readable results.

## What happens on each request

Memory starts blank. The broker gives the model the current job, its current input, the number of requests left in this block, a bounded view of memory and the [machine reference](machine.md). The first request always uses the model. Every model decision runs through a fresh supervised client. Neither the rest of the plan nor any answers enter the model prompt.

* A **direct** program emits one or more integers. It finishes this request, commits its edits and leaves the next request to the model.
* For **installation**, the model can instead submit a program with no output. Its integer result identifies an address of code in the machine's cells. Genesis calls that code on the same input. The setup and first execution commit together only if execution succeeds and produces output. Each gets a fresh set of registers. The model may choose code already present in memory.
* An **automatic** request invokes the active address directly on the new input. A successful delivery makes zero model calls. The program can update its data, change its own code or call other code. The interpreter enforces the usual fuel, storage and output limits every time.
* A fault or missing output in a previously active program discards that invocation's changes and clears the active address. The model then gets the original request, a short failure description and the unchanged cells. It can answer directly or install a replacement. By default there is at most one model decision per request. Planning and repair are separate opt-ins.
* A **failed** delivery has no output or retained changes. This includes an invalid model program, an invalid address or a failed first execution. After any permitted retries, work proceeds to the next request. A transport, isolation or evidence failure instead aborts the run. A partial journal will fail verification.

At a block boundary Genesis clears the active address and keeps all cells. In manual mode only direct answers are accepted. The agent can still save code, call code and edit memory. Every request requires a model decision. This changes the instructions and the available scheduling options. Compare results under both conditions before attributing a difference to automation.

## Make your own plan

Use the version, name and blocks fields in the sample. Use a lowercase letter followed by up to 39 lowercase letters, digits or underscores for the name. Each block has one printable ASCII goal of up to 768 characters and a nonempty array of input vectors. Each input holds zero through 32 signed 32-bit integers. Plans have 1 to 32 blocks, at most 256 requests altogether and a 65,536-byte size limit. The authorized workload runs only in the foreground. The model cannot extend it or create a separate process.

A decision has the usual 512 generated-token ceiling. Without repairs, a request has at most three VM transactions, each with up to 20,000 fuel. The first in each block needs at most two. Each request reserves its own seed, beginning at the supplied seed and increasing by one, including requests that require no model call.

## Read the evidence

A journal records the full plan and actual model replies, so treat it as private. A request number is also its transaction serial for `inspect --at`, `export` and [branching](operations.md#inspect-branch-and-compare). Only a committed request can supply a checkpoint. A supervised tool session or a new experiment can inherit its cells. The active address is local to its block and never follows a branch. A new stream always starts from blank memory.

* Calls and tokens count actual supervised model work. Elapsed time sums those supervised decisions. It excludes the host's automatic execution time. Total fuel includes all interpreter work, even discarded attempts.
* The replay view joins attempts into one receipt per request. Its parts list VM transactions, attempted writes, calls, fuel, result, errors and whether each part was retained. A delivery can include discarded work. Successful receipts count distinct cells touched by the retained work and show the final net change. A recovery means the model delivered output after an interruption. It says nothing about accuracy.
* Activations count all first invocations after output-free setup, including those that failed. Installations count only successful activations. Component errors include interpreter faults, malformed replies and required output that never appeared. A valid setup can be discarded when activation fails without itself being an error.
* Prior use requires an executed program from the cells at the start of this request. Rewriting the bytes or the terminating zero during setup prevents credit for invoking that new copy. A self-replacing worker can still receive credit for the earlier code it ran before replacing itself.
* `inspect` shows raw model text when applicable. The stream timeline omits raw response envelopes and withholds expressions the parser rejects. An automatic delivery has null raw text, zero tokens and the actual machine call. The full journal is replayed before a summary is accepted. This verifies consistency under the recorded policy. It cannot authenticate an unsigned journal.

## Score the outputs offline

The sample [answer sheet](../../examples/streams/service-answers.json) contains a copy of the public plan and a separate ordered array of expected outputs. The launcher accepts only the plan. After the two runs above finish, use the following command.

```sh
python3 -m genesis2 score-stream choice.jsonl examples/streams/service-answers.json --against manual.jsonl
```

An individual journal can be scored without `--against`. Both forms verify every record and the final memory digest before returning results. Each request needs an exact match with the expected vector, including its length. A committed answer with an extra integer counts as wrong. A delivery failure counts against the total too. Correct unattended deliveries exclude both installation and recovery requests, since each of those took a model decision.

Use `--json` before the command to see every vector, per-block and overall totals, model identity and journal and answer digests. The human view abbreviates long vectors. For a comparison the client profile, image, driver, model, seed, prompt version, option order, repair limit and entire plan must agree. Supply one manual and one choice journal in either order. The table separates requests solved by both, by one policy alone, or by neither. Differences always subtract the choice run from the manual run. A positive token difference means manual used more tokens. A negative fuel difference means the choice run used more machine fuel.

For custom work, use an object with exactly three fields. Set `version` to 1. Set `plan` to the unchanged complete plan object. Set `outputs` to one expected vector for every request in block order. Each expected vector contains 1–256 signed 32-bit integers. Keep the whole file within 1 MiB. Write and keep the rubric privately before running the study. Neither the answer digest nor verification establishes when the sheet was created.

The scorer checks outcomes on the recorded requests only. New inputs need new trials or disposable calls against a verified checkpoint. Consider the pattern of misses, stored code, actual token costs and setup expense before concluding that automation helped.

## Inspect a handler

Use `report LOG OUTPUT.html` for a self-contained view. Filter by route, then choose a request. Automatic requests show the machine call and mark the reserved seed as unused. An installation shows the submitted program and the address first called. Look at **Memory** to inspect the executable bytes before and after a request. A program may change itself, and the two views may differ.

Expand **Execution trace** to follow the handler, model action and first invocation in execution order. Each stage identifies retained or discarded work and any error. The call origin is local to that stage. Code written during installation can be marked inherited in the first invocation because the invocation starts a new VM transaction. Only the separate prior-program lines count use of code present before this request. **Run details** lists automatic deliveries, installation attempts and recoveries for the entire journal. The viewer shows delivery status. Use the answer sheet for correctness.

## Share a local comparison

Add `--html FILE` to a single or paired assessment. Use a new local destination. **The page contains the complete public plan, expected answers, actual outputs and program excerpts.** Keep it private until you intend others to see those answers.

```sh
python3 -m genesis2 score-stream choice.jsonl examples/streams/service-answers.json --against manual.jsonl --html comparison.html
```

Open the file in a browser with JavaScript enabled. The totals describe whole runs. Each column in the history is a request. Use the block selector to see block scores or filter the columns to examine misses, unattended jobs or interruptions. Focus a column and use the arrow, Home and End keys to move. Select **Evidence** for the verification digests and definitions.

For a model decision, the excerpt comes from its submitted expression. For an automatic answer, the excerpt comes from the called address **before** the request. The program can replace itself. The named writer is the last request to touch the first byte. Multiple requests may have written the full program. At most 700 printable source bytes are displayed. Invalid envelopes and expressions rejected by the parser have no preview. Programs that parse and then fault during execution remain visible. Use `inspect` to audit the complete recorded decision and the timeline to inspect memory.

## Let the model choose a strategy before coding

Use `--plan-first once-first` or `--plan-first batch-first` to give each block a planning decision. The parameter changes the order of the two options the model sees. **It does not select the strategy.** The model chooses whether to answer each request (`once`) or build a program that can serve subsequent requests (`batch`). To measure sensitivity to wording, repeat the trial with the other option order and fresh log paths.

```sh
python3 -m genesis2 stream claude.lock examples/streams/service.json planned.jsonl --seed 125 --plan-first once-first --dry-run
python3 -m genesis2 stream claude.lock examples/streams/service.json planned.jsonl --seed 125 --plan-first once-first
python3 -m genesis2 stream claude.lock examples/streams/service.json control.jsonl --seed 125 --plan-first once-first --manual
python3 -m genesis2 score-stream planned.jsonl examples/streams/service-answers.json --against control.jsonl --html planned.html
```

The planner is a separate supervised call using the same client and model. It receives the current job, the first input, the number of requests and the cost of the two approaches. It sees no future inputs, answer sheet, previous memory, program examples or grading feedback. For each coding decision in the block, the broker adds exactly one of two prewritten instructions to the public goal, based on the selected label.

| Selection | Instruction |
| --- | --- |
| once | Answer this request directly with out. |
| batch | Install a program in memory with store to serve the requests. |
| Invalid response | No instruction added |

The program still decides what happens. A `once` recommendation can lead to installation. A `batch` recommendation can lead to a direct answer or a fault. The supervisor never writes the implementation for the agent. Invalid planning output costs a decision. Only the validated label selects a cue. Raw response text never passes to the next agent.

The default stream has no extra decisions. With planning and no repairs, the maximum is the number of requests plus the number of blocks, up to 288 calls. A one-request job incurs an extra decision even when the strategy fails. Programming seeds stay aligned by request. The additional planner seeds begin just above the last reserved request seed, in block order. The `--manual` control uses the same prompt version and order label for matching, suppresses the planner and requires a separate code decision on every request. Its cost includes no unused planner calls. The scorer rejects mismatched order and prompt versions.

The journal stores the verified client response to each planning task as a separate frame before any code call. The chain is unsigned and checks internal consistency. Planning without repairs uses prompt version 2. A version 1 stream still replays under its original rules. Verification includes planner decisions in all token, time and model decision totals. On the first request in each block, open **Execution trace** to see the two seeds and separate costs. **Evidence** in a score report breaks down planning and coding costs. The total on each request combines all stages. Automatic deliveries use no model.

## Allow an agent to repair a failed submission

```sh
python3 -m genesis2 stream claude.lock examples/streams/service.json repaired.jsonl --seed 125 --plan-first once-first --repairs 1 --dry-run
```

Remove `--dry-run` to execute a new trial. Set `--repairs` to 0 (default), 1 or 2. A positive limit enables prompt version 3, with or without planning. In a matched comparison use the same repair limit on both sides.

A failed automatic handler always gives control back to the model on that request. That initial model decision is free of any repair quota, and still costs one model call. With repairs enabled a model submission that faults or fails to deliver can be followed by another supervised code decision on the same input. The previous submission’s changes are discarded. The automatic handler does not run again on its own. Each new client receives the original job, input and pre-request memory plus a bounded error and, when available, up to 500 printable characters of the last submitted program. A broken envelope yields a generic diagnostic. Errors from the transport, permission checks, accounting or evidence writer stop the run.

**An incorrect output never earns a retry.** The live controller has no access to the answer sheet. Any committed output ends that request, even an extra value or an incorrect calculation. A submitted program may answer directly or install a replacement if the policy permits.

Initial program and planner seeds are unchanged. Repair seeds follow the entire request range and, with `--plan-first`, a slot for every block even in the matched manual control. Slots then follow request order, with the configured number reserved per request. The unused slots consume no model work. At 256 requests with two retries and 32 planned blocks the maximum is 800 model decisions and 409,600 generated tokens. Each extra attempt can use two more VM transactions in choice mode or one in manual mode. The first invocation of a new installation is included. Each transaction has its own fuel ceiling.

The journal records discarded attempts before asking for repairs. A retry can never restore a failed edit. The inspector shows the raw discarded proposals under `drafts`. The timeline and score report show bounded excerpts of valid programs only for those drafts. Their errors and costs remain visible. The score report’s **Retried requests** filter differs from **Interruptions**, which finds failures of an already installed worker.

* `repair_calls` and `repair_tokens` count the additional code decisions, including the last. They exclude the original failed decision, which is counted in the overall cost.
* `retried` counts requests that used at least one extra decision. `repaired` counts those that eventually delivered. `repaired_correct` counts exact matches after a retry and is available only after scoring.
* A handler interruption and an eventual repair can occur on the same request. All attempted work counts, including discarded transactions. Only the committed world survives.

## Start without a demonstration

```sh
python3 -m genesis2 stream claude.lock examples/streams/service.json bare.jsonl --bare --seed 125 --dry-run
python3 -m genesis2 stream claude.lock examples/streams/service.json bare.jsonl --bare --seed 125
python3 -m genesis2 stream claude.lock examples/streams/service.json control.jsonl --bare --manual --seed 125
python3 -m genesis2 score-stream bare.jsonl examples/streams/service-answers.json --against control.jsonl --html bare.html
```

`--bare` selects [stream prompt version 4](../../genesis2/stream_bare.py). Genesis supplies a grammar with symbolic operands and the rules of the computer. It states what an empty output means, how a handler can run again, how many requests remain and the objective of answering correctly with fewer model decisions. There are no worked programs, proposed cell addresses or instructions to choose a named strategy. The agent sees the current assignment, input, occupied cells and any immediate public failure. In manual mode the rules instead require output from each model decision. Both runs have access to code left in memory.

The flag works with optional repairs. The diagnostic gives the failure stage, fault and, for a well-formed submission, bounded source and any parser location. It supplies no worked correction. The planning menu is incompatible with this mode. An operator can still put instructions in a job, so inspect the plan before interpreting the experiment. The flag only changes public text and recorded reference version. It neither strips pretrained knowledge nor alters container isolation. Claude Code's own startup flag with the same name is independent. Cross-reference comparisons require separate analyses because the machine descriptions differ as well as the presence of demonstrations.
