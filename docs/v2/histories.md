# Can an agent invent a useful history mechanism?

Two [project](projects.md) workloads ask for behavior over time. The model receives an objective and public requests. Its only persistent resources are the same 4096 cells available in other experiments. It chooses where to put code and customer data, how to identify past states and how to construct changes. The host has no primitive for saving a version, finding differences or merging. The product can use copies, deltas, recomputation or a different approach.

Both projects have several releases. Each release starts a new customer scenario on a copy. A customer can make multiple requests to that copy. Only the builder's published work can affect the next release. In each release one arm inherits earlier work, a second starts blank and the third starts with a small human arithmetic helper as a control. Customer data never crosses scenarios. As in all projects, the grader stops an individual scenario on the first incorrect result and tries all private scenarios after a public pass.

## Quotes

The customer needs decisions made today to leave yesterday's approved prices intact. Three releases add capabilities in order. IDs are integers 0 through 127. Amounts and deltas may be signed or zero. A new ID is always unused. Every request emits one price.

|Release|Request|Behavior|
|---|---|---|
|1|[id, amount]|Record the initial approval|
|1|[id]|Retrieve a previous decision|
|2|[new, old, delta]|Derive another approval from an earlier one|
|3|[new, base, left, right]|Apply the two adjustments to base, counting the base once|

For instance, a proposal may raise 80 to 90 while another cuts the same 80 to 76. Combining the independent adjustments should approve 86. The old prices must still be accessible. The final workload includes zero, negative and cancelling adjustments. The equipped control gives an expression at 800 that adds two registers.

## Archive

The documents here are small executable programs. Each ID from 0 through 63 names an immutable edition. Each creation emits the new ID. The customer never asks for an unknown ID or reuses an existing one for a new edition. Four releases introduce the following behavior.

|Release|Request|Behavior|
|---|---|---|
|1|[id, ...bytes]|Install 5 to 30 printable ASCII bytes of machine source|
|1|[id]|Return its exact bytes without a terminator|
|2|[new, old, offset, byte]|Create a copy with a zero-based replacement|
|3|[id, value]|Return the output of the requested program on this input|
|4|[new, base, left, right, preference]|Combine changes to base. Preserve single-sided and identical edits. Choose left for a conflict when preference is zero and right when it is one|

Read requests can distinguish byte-level fidelity from semantic equivalence. Leading spaces count. Edits preserve source length. Execution cases include signed arithmetic with changing constants and operators. Programs see the caller's input and read the value at index 1. Hidden scenarios include repeated edits, unrelated branches and conflicting changes in both directions. The equipped control gives an expression at 800 that increments a register value.

The checks measure observable behavior. They cannot establish that a program used any particular representation or internally interpreted every document. Counts of earlier calls require unchanged code from **before construction**. Executing incoming customer bytes installed during a scenario is outside that credit. Executing an earlier delivery's entry is reported separately from a nested invocation of prior infrastructure.

## Run and inspect

```sh
python3 -m genesis2 run claude.lock prices.jsonl --project quotes --reference diagnostic --seed 401 --tries 2 --budget 24 --dry-run
python3 -m genesis2 run claude.lock prices.jsonl --project quotes --reference diagnostic --seed 401 --tries 2 --budget 24
python3 -m genesis2 run claude.lock programs.jsonl --project archive --reference diagnostic --seed 401 --tries 2 --budget 24
python3 -m genesis2 report programs.jsonl programs.html
python3 -m genesis2 inspect prices.jsonl --limit 18
```

Use a qualified client lock. The commands reserve up to 18 and 24 calls respectively. Follow the per-action output and first failing caller request. For a delivery that actually works, select the inherited action serial and its entry address to issue a new sequence with `call`. Each such invocation works on a disposable copy with no model or network.

The [catalog tests](../../test_project_catalog.py) contain independent reference programs used only for offline QA. They demonstrate feasibility under the same interpreter and exercise a merge that always prefers one side as a negative control. They are human-designed examples and are never sent to the model. Passing them establishes that the tasks can be solved. To assess the agent, inspect its own programs and results.

## First supervised history trials

The seed 401 development runs above used Claude Code with Qwen3 8B, the diagnostic reference, one world, one generation and up to two attempts per condition per release. Both journals are complete. Neither delivered a public pass. No private request ran.

|Workload|Model calls|Prompt plus generated tokens|Valid construction transactions|Successful releases across three conditions|
|---|---:|---:|---:|---:|
|[Quotes](../../examples/histories/quotes-claude.jsonl)|18|24,909|0|0 of 9|
|[Archive](../../examples/histories/archive-claude.jsonl)|24|30,636|8|0 of 12|

Each price attempt reached the 512-token ceiling with incomplete JSON. The first starts assigning zero to successive registers that were already zero. In archive, eight transactions produced callable code at cell 100. Each failed the first customer request by emitting program bytes when the customer expected an ID. Six retained writes were in the inherited condition, two were on disposable empty controls. The other 16 submissions failed parsing or envelope checks.

```sh
python3 -m genesis2 verify examples/histories/quotes-claude.jsonl
python3 -m genesis2 report examples/histories/archive-claude.jsonl archive.html
```

These runs measure a particular model and interface. They establish no advantage for any representation of history. They used the earlier launcher documented in the [authorization notes](operations.md).
