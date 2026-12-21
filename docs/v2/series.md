# Following an artifact through fresh clients

Use a series when a single [tool session](tools.md) is too short or when you want to see whether a new worker can use another worker's tools. You specify the work, allowed number of actions and participating clients. The first worker sees zero memory. The next worker receives the final machine memory, including whatever programs, data or conventions its predecessor managed to leave there. No new machine instruction is added.

Each session starts in a fresh supervised container. A worker receives its own assignments, the machine reference, a limited view of the shared cells and feedback within that session. Previous conversations, working directories, host evidence, future sessions and client identity rotation stay outside the model prompt. Cells can encode instructions or misleading content. Rotate only within the same trust group. Run unrelated work in separate series.

Use `--reference bare` for a series without built-in examples or assigned addresses. Every session uses the same [reference policy](tools.md#start-without-examples). The first starts at zero. Later clients can see previous work in the cells. A supplied task can itself include instructions, so review your plan before attributing a convention to the agent.

## Replay two finished examples offline

From the project root, use Python 3.11 or newer. No Docker, inference or setup is needed for replay.

```sh
python3 -m genesis2 verify-series examples/series/explicit
python3 -m genesis2 verify-series examples/series/free
python3 -m genesis2 report examples/series/explicit/002.jsonl codex.html --parent examples/series/explicit/001.jsonl
```

The first [plan](../../examples/series/explicit.json) requested an executable for reversing three integers, then requested its use. The [second](../../examples/series/free.json) described the work and left preparation to the model. Subsequent jobs in the second plan requested results without specifying an implementation. These are public development trials, with different prompts and no hidden grader. Both used the same six client paths and local Qwen3 8B weights. The two wrappers are reference integrations. The four coding clients were Claude Code, Codex, OpenCode and Pi.

|Observation|Explicit installation|Free implementation|
|---|---:|---:|
|Correct outputs for the seven customer triples|7|7|
|Decisions including setup|10|8|
|Input and generated tokens|6,132|4,431|
|Machine fuel|1,182|80|
|Calls to previously written code|7|0|
|Of those, calls across sessions|5|0|

The first worker in the installation run wrote code at 100, made a malformed proposal, then wrote the code again. The five later workers each ran `(call 100)` once. The source traces back to the first journal's third action. The free implementation used inline operations in every session and left memory empty. Neither the customer totals nor declaration counts establish generality. The two plans change the work instructions as well as the availability of stored code. For matched evaluations, use [controlled workflows](workflows.md).

## Launch a rotation

Use [setup and qualification](operations.md) first. Each supplied lock must support supervised tool use. Test a plan without contacting Docker or a model, then launch it to a new directory.

```sh
python3 -m genesis2 series examples/series/free.json trial claude.lock codex.lock --reference diagnostic --seed 1551 --dry-run
python3 -m genesis2 series examples/series/free.json trial claude.lock codex.lock --reference diagnostic --seed 1551
python3 -m genesis2 --json verify-series trial
```

With those two locks Claude Code handles sessions 1, 3 and 5. Codex handles sessions 2, 4 and 6. Supply one lock to start the same client fresh every time. The published runs used six locks. Launch is explicit and stays in the foreground. There is no background process scheduling future runs. The model selection and reference are fixed across the series. The default seed is 7 and the default reference is original. The next seed advances by the number of **reserved** actions, even after early completion.

## Describe your own work

Save a JSON object like this as a plan. Each session has its own action ceiling and task list. The operator selects locks and paths separately.

```json
{
  "version": 1,
  "sessions": [
    {
      "mode": "directed",
      "steps": 4,
      "tasks": [
        {"goal": "A customer opens an account with this balance. Emit it. Further transactions will arrive.", "input": [81]}
      ]
    },
    {
      "mode": "choice",
      "steps": 6,
      "tasks": [
        {"goal": "Apply this customer payment once. Emit the balance after this update.", "input": [14]},
        {"goal": "Apply this debit once. Emit the balance after this update.", "input": [-6]}
      ]
    },
    {
      "mode": "fixed",
      "steps": 1,
      "tasks": [
        {"goal": "Emit the customer's final balance.", "input": []}
      ]
    }
  ]
}
```

- Each file and its compact plan must fit 65,536 bytes. Include 2 through 64 sessions and supply 1 through 8 locks, at most one lock per session position in the first rotation.
- Each task uses the existing [queue grammar](tools.md). A session reserves 1 through 10 actions. Fixed mode takes one action per task in order. Directed mode lets the worker declare each task done in order. Choice mode shows every current task at once and allows switching. Choice needs at least two tasks and a combined numbered list within 1,800 bytes. Reserve at least one action per task.
- At most 640 model calls, 327,680 generated tokens and 64 separate supervised sessions. The ordinary per-session 900 second guest timeout and per-call limits apply. These are ceilings. Actual calls and measured costs appear in verified output. Operators should budget for a long foreground job.
- Each successful machine action commits immediately. A VM fault consumes one action and rolls back its own writes. The next client starts from the final retained memory even if the last worker ran out of actions. Review the declarations and individual outputs. No automatic score, recovery turn or hidden retry is added.

## Evidence and interruption

The private directory contains an exclusive index named `series.jsonl` and ordinary [tool journals](tools.md) numbered `001.jsonl` onward. Each file is created with owner-only permissions. A complete index binds the plan, locks, driver, model, seeds and member digests. Only numbered files derived from the plan and the index are read. Additional files do not enter verification. Keep the entire directory together.

The launcher takes a private copy of the plan, checks the open index and earlier file identities before each dispatch, and verifies each finished member before starting the next and replays the full series at completion. Offline verification reconstructs the expected session identities and exact parent cells and writers in sequence. The local records are unsigned. Verification checks internal consistency and cannot authenticate a substituted set of records or independently attest the host.

**Prior** counts successful invocations of previously written code whose bytes and terminator were untouched from the start of this committed action up to the invocation. **Earlier session** counts the subset with an earlier worker's contribution to at least one source cell or terminator. Mixed authorship counts once per invocation. A rewrite in the current worker can eliminate credit for a previous one even when the bytes match. Neither number measures benefit.

If a client fails, the launcher stops. Keep the failed directory for diagnosis. The index cannot verify as a finished series. You can still inspect a completed member, check its immediate parent with `verify --parent`, or explicitly start an independent continuation using `tools --source`. Use a fresh path for every attempt. A continuation does not repair or complete an interrupted series. See [recovery instructions](operations.md) if the launcher could not confirm guest removal.
