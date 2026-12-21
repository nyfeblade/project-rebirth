# Two ways to use the step tool

## Supervised native clients

A supervised session starts a fresh approved client. Claude Code has no built-in tools enabled, no session persistence and one temporary MCP server. OpenCode denies every permission except genesis_step. Codex registers one required MCP namespace with step enabled. Its private request still contains local declarations such as view_image. Genesis rejects unexpected declarations and returns only the single approved call. The server lives in the same sealed container. It has no host file mounts and only communicates with the in-container bridge over loopback. The only action the broker authorizes is step, with one string argument named `program`. Claude Code identifies it as `mcp__genesis__step`. Maximum 10 actions, 900 seconds for the container. No client receives a model API key that could access an outside service.

By default the host assigns one objective and a fixed input vector. One real model call per action uses a broker-owned prompt. It includes the current memory view and a bounded summary of the last transaction. The model chooses its own program. A protocol adapter translates the model's JSON to the client’s wire protocol. The client itself dispatches the MCP request. The bridge checks the requested program against the approved one. The host independently checks the program and order before running the transaction. The result must travel through the tool and back in the client's next request before another inference. One synthetic final acknowledgement ends the client. This does not count as another model decision. These runs use the selected local weights. They do not measure Anthropic model behavior or autonomous tool selection among multiple tools.

A failed VM operation returns an error observation and rolls back writes. An invalid model envelope, non-printable program, duplicate dispatch, unsolicited tool or missing acknowledgement aborts the whole session. The journal remains incomplete. Replaying a completed journal checks the entire sequence from zero cells or an embedded checkpoint. There is no score. Local records are unsigned and the transport relies on the integrity of the approved client image and the driver. Runtime checks protect the host and constrain the world. A deliberately substituted client cannot be authenticated by a message transcript.

### Start without examples

```sh
python3 -m genesis2 tools claude.lock trial.jsonl --reference bare --steps 4 --goal "Emit the total of all inputs received so far." --input '[7]' --dry-run
```

Remove `--dry-run` for up to four real decisions. The [bare reference](../../genesis2/bare_reference.py) supplies the response format and symbolic instruction grammar. It gives no worked expressions, suggested storage locations or planning menu. The prompt still includes your objective, public inputs, the current memory view, action limits and feedback from the previous action. A directed session also explains when an assignment closes. A free-order session lists the public choices. Supplying a queue with examples or importing a checkpoint can introduce hints or code. For an empty machine omit `--source`.

This option is available for fixed, self-directed and free-order tools and [series](series.md). It changes model instructions only. Each action still needs a decision, and the client must still return its tool observation. To let a program answer subsequent requests by itself, use [stream](streams.md) with `--bare`. Supervised qualification is its own transport check. Claude Code's `--bare` process switch is independent.

Check `prompt_version` in the JSON plan and replay summary. Tool version 4 means bare. The default remains `original` (1). The earlier `sequence` (2) and `diagnostic` (3) references include examples. Graded world and project studies use their own instructions.

Run `python3 -m qa.tools LOCK` to exercise the maximum ten dispatches with scripted decisions through the actual client executable. This check uses no inference. It intentionally fails one transaction and verifies eight later calls to an earlier stored expression.

## Let the model decide how long to spend

`--self-directed` gives the model a single action budget. For example, the [independent queue](../../examples/independent.json) has three assignments. The operator supplies the work and up to ten actions. The model decides how many actions to spend on each. It can finish all three in as few as three calls or spend its whole budget on the first one. Cells persist across assignments.

```sh
python3 -m genesis2 tools claude.lock jobs.jsonl --self-directed --queue examples/independent.json --steps 10 --reference diagnostic --dry-run
python3 -m genesis2 tools claude.lock jobs.jsonl --self-directed --queue examples/independent.json --steps 10 --reference diagnostic
python3 -m genesis2 --json verify jobs.jsonl
python3 -m genesis2 report jobs.jsonl jobs.html
```

For a single assignment, replace `--queue examples/independent.json` with `--goal "..." --input '[3,5]'`. A shared budget must fit at least one action per assignment and cannot exceed ten. It defaults to ten. The same `--source`, `--world`, `--at` and `--parent` options below apply. Fixed mode is still the default without this flag.

Every model decision includes one program and a boolean finish field. Only the program reaches the machine. The broker enforces the declared budget and order. A valid transaction with finish false commits and stays on the current assignment. With finish true it also advances the queue. A VM fault rolls back that action and ignores the finish signal. Malformed responses and transport errors abort the session. The agent sees its current assignment, input, remaining allowance through the action index, memory and bounded recent feedback. When it advances, the broker omits the previous response and outputs. Future objectives and their data are withheld until needed. A single real client handles the session. A new assignment within it does not restart the client process.

A declaration can be wrong. This mode is ungraded. For the independent queue, check whether customer output is [-27] followed on the final job by [48,46]. The [installation queue](../../examples/installation.json) explicitly prescribes storage and invocation as a control. Check for [-27] and [48] and inspect the origin of each invocation. For hidden-input evaluation use a [workflow](workflows.md) or [project](projects.md).

New self-directed journals use genesis-tools-v3. Inspect `session.reason` in the verification JSON. A value of declared means every assignment received an accepted finish signal. A value of limit means the budget ran out first. A verified limit record can have unfinished work and even unstarted assignments. Inspect `session.declared`, `session.unstarted` and the individual finish and advanced flags. The last observation must return through the harness, the client must acknowledge the stop and the container must exit and be removed. The offline verifier reconstructs each decision, assignment, state change and stop point. A missing suffix cannot be a successful early stop.

## Let the model choose the order

Use `--choose-order` with a public queue when the agent may work on several jobs at once. This mode shows **every goal and input from the start**. Use the ordered mode above when later jobs should remain unknown. The two flags are mutually exclusive.

```sh
python3 -m genesis2 tools claude.lock shop.jsonl --choose-order --queue examples/tickets.json --steps 6 --seed 991 --reference diagnostic --dry-run
python3 -m genesis2 tools claude.lock shop.jsonl --choose-order --queue examples/tickets.json --steps 6 --seed 991 --reference diagnostic
python3 -m genesis2 verify shop.jsonl
python3 -m genesis2 report shop.jsonl shop.html
```

The model selects a task number, a program and a finish flag on every action. It can spend time preparing shared memory or switch between open tasks. Only the chosen task supplies the input vector. Only the program reaches the interpreter. A successful action commits its writes. A true finish flag on that action closes the chosen task. An execution fault rolls back writes and leaves the task open. An unknown, malformed or already closed selection stops the session before dispatch. A new client never inherits the private conversation.

Task numbers start at one, following the original file order. They stay fixed when another job closes. The session ends when all tasks are declared done or the action budget runs out. The report shows the order, unfinished jobs and each task's local action number. Filter the action list by goal to inspect work across switches. Raw event step numbers are zero-based. The summary's order, completed and pending lists are one-based.

Supply 2 to 10 tasks using the [same public queue schema](../../examples/tickets.json). Each has a printable ASCII goal of up to 768 characters and up to 32 signed input integers. The complete list, rendered as compact JSON objects with task, goal and input fields inside an array, must fit 1,800 bytes. This leaves room for the machine description, memory view and a bounded recent result. Use dry run to check the size. The shared action ceiling defaults to ten and must allow at least one action per task. The agent can still spend it all on one task. Source checkpoints and offline reports work as in the ordered mode. The evidence format is `genesis-tools-v4`.

These are ungraded public requests. Compare the emitted vectors to what each customer asked for, even when the model declares every task done. A returned value alone sends nothing to a customer. Use `python3 -m qa.choice LOCK` for a separate scripted, zero-inference client test that switches jobs, preserves a stored program across a failed write and exercises early and exhausted sessions.


## Continuing another worker's work

A new client can inherit memory from an earlier tool session, project or world. This example starts Codex from the first successful construction by Claude Code. It requests two products with new inputs, then adds a fee requirement. Both client profiles use local weights. Use a [qualified lock](clients.md) and a new log path.

```sh
python3 -m genesis2 tools codex.lock handoff.jsonl --queue examples/queue.json --source examples/native/creation-claude.jsonl --at 1 --dry-run
python3 -m genesis2 tools codex.lock handoff.jsonl --queue examples/queue.json --source examples/native/creation-claude.jsonl --at 1
python3 -m genesis2 verify handoff.jsonl --parent examples/native/creation-claude.jsonl
python3 -m genesis2 inspect handoff.jsonl --address 100 --length 65
```

A [queue](../../examples/queue.json) is a version 1 object with 1 to 10 tasks. Each task specifies exactly a goal of 1 to 768 printable ASCII characters and an input vector of up to 32 signed integers. Supply the queue in place of `--goal`, `--input` and `--steps`. There is one program per task. VM faults consume that action and roll back its writes. The next task proceeds. No automated score or retry is involved.

The client starts with the first task and a fixed total number of actions. The broker constructs the next model prompt only after the previous result comes back. The model sees the current assignment, visible cells and a bounded summary of the preceding transaction. Future goals and input vectors stay outside the client's initial prompt. All assignments are visible to the operator in the resulting journal. A queue alone starts empty.

Use `--source` with either a queue or a repeated goal. A source undergoes full replay before any model call. Select a world with `--world` (default 1) and optionally a retained transaction serial with `--at` (default final memory). Only cells transfer to the new agent. The host records original authors using the source journal digest. The fresh client receives no prior conversation, credentials or hidden grader fields. It may see anything the earlier worker wrote into those cells.

Fixed queues and fixed continuations use genesis-tools-v2. An independent session with a single goal retains the original format. Replay checks the embedded state and events. Supply `--parent` to verify the immediate source against the original file. Earlier ancestry requires a separate check at each link.

## Existing external clients

For an external client, configure a stdio MCP server with the project as working directory and a Python 3.11+ interpreter as the command. Supply the following arguments as separate strings.

```json
["-m","genesis2","mcp","--input","[7,9]","--steps","32"]
```

To omit worked examples from the server's initialization instructions, append `"--reference","bare"` to the argument array. This sends the same symbolic grammar as the supervised bare reference with the external tool's input and step budget. Omitting the option keeps the original reference. The external client can still add its own examples, context and tools.

Only the ephemeral world is isolated here. The external application retains its ordinary privileges, context and other tools. It can ignore this server entirely. Use supervised mode for an isolation experiment. No automatic installation, registry edit, model use or durable storage takes place in the external endpoint.

The server accepts newline-delimited UTF-8 JSON-RPC over stdio. It negotiates one of the declared protocol versions, accepts initialized, ping, tools/list and tools/call, and exposes only step. Requests require distinct integer or string IDs. Every input line consumes one of 2,048 frames, including notifications and invalid lines. A line can contain at most 65,536 bytes including the newline. Overlong or incomplete input closes the session. Default 32 transactions, maximum 256. Each transaction receives the same vector of up to 32 signed integers. The result contains ok, error, output, value, fuel and a capped memory view. EOF discards the world. Two clients in separate processes have separate worlds.

Interoperability was exercised with the [official Python SDK](https://github.com/modelcontextprotocol/python-sdk) 1.30.0 and Claude Code 2.1.353. The SDK negotiated protocol 2025-11-25. Genesis implements a small server subset. See the [MCP lifecycle](https://modelcontextprotocol.io/specification/2025-11-25/basic/lifecycle) and [tool protocol](https://modelcontextprotocol.io/specification/2025-11-25/server/tools).


## Compatibility notes for pinned builds

|Client|Wire action|Extra evidence checked|
|---|---|---|
|Claude Code|Messages tool_use with mcp__genesis__step|Receipt in next user block, matching final turn count and empty denial list|
|Codex|Responses function_call with namespace mcp__genesis and name step|Output text after the timing block and paired started/completed events for each call, including failures|
|OpenCode|Chat Completions tool_calls with genesis_step|Actual tool content, call IDs, step phases, status and truncation flag|

These wire shapes are observations on pinned executable versions. A new version can require a different adapter. Use the [Codex configuration reference](https://developers.openai.com/codex/config-reference/) and [OpenCode MCP guide](https://opencode.ai/docs/mcp-servers/) when investigating client changes. The bundled OpenCode 1.19.6 uses the older direct MCP map. The configuration in this project applies only inside the disposable guest. Never install it over a personal configuration.

## Reading completion claims

[Two complete choice panels](../../examples/agenda/README.md) show why it helps to inspect the output of each program. The report distinguishes the value of the last expression from the integers explicitly sent with `out`. Filter the reversal session by assignment two to see a correct answer left open and a later incorrect answer declared done.
