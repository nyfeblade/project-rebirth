# Checking a worker's answers offline

A declaration of completion can accompany an incorrect answer. A stored program can sit unused. A correct answer can come directly from a visible input. The offline assessment checks these possibilities separately. It needs no Docker, model or service.

## Inspect a result

Run from the project root. These three development rubrics were written after the trials.

```sh
python3 -m genesis2 assess examples/series/explicit examples/rubrics/explicit.json
python3 -m genesis2 assess examples/series/free examples/rubrics/free.json
python3 -m genesis2 assess examples/agenda/reverse-claude.jsonl examples/rubrics/reversal.json
```

In the first two [series](series.md), all seven customer answers matched. All fourteen extra checks per series passed. These are two additional triples repeated across seven programs. In the explicit case the same seven public programs lost all matches when executed without the cells. In the free case all seven still worked. The public example with a [choice of jobs](../../examples/agenda/README.md) shows an earlier correct output on job two, followed by an incorrect declaration.

**Work** gives the session and the assignment number, both starting at one. **Attempts** includes faults. **Commits** counts successful actions. **Action** gives the selected local action number. Output shows up to eight integers. Use --json for full vectors. **Exposure** describes the assignment policy. A choice session showed every request to the model together. Directed and fixed queues revealed them in order. An individual repeated fixed goal counts once per action. Each fixed result requires a committed transaction. For directed and choice jobs, only an action that committed and closed that job is selected.

|Result|Meaning|
|---|---|
|unscored|The operator supplied no expectation.|
|unstarted|No action was attempted.|
|unfinished|There was an attempt and no selected result.|
|mismatch|Selected output differed in length, order or value.|
|match|Selected output matched exactly.|

All scored jobs count in the denominator, including unstarted and unfinished ones. Earlier match means a previous committed action for that job had the requested output and left the job open. A fault never earns credit, even for an empty expected output. The VM's returned value is separate from integers sent with `out`.

The [24-run record experiment](../../examples/retention/README.md) shows how simultaneous access to future inputs can inflate apparent recall. Its two aborted sessions are included for inspection.

## Make an independent rubric

Before collecting data, create the file from a public queue or series plan. Keep it private. Choose one of these commands for each study.

```sh
python3 -m genesis2 rubric examples/tickets.json tickets-answers.json --queue
python3 -m genesis2 rubric examples/series/free.json customer-answers.json --plan
```

A completed tool journal or series directory also works as the first argument without a flag. Each destination must be new. For an individual journal, supply `--parent FILE` to either command to verify the immediate parent. A series requires its entire index and all member journals. Offline assessment checks the current evidence, including the last record, before using a submitted program.

The generated JSON has version 1 and an array called sessions. Each session is an ordered array of assignments. Keep goal and input intact. Leave expect as null for an unscored assignment, or replace it with an object. For example, the first ticket could have this entry.

```json
{
  "goal": "A shop needs the price for a batch. Emit quantity times unit price.",
  "input": [7, 12],
  "expect": {
    "output": [84],
    "checks": [
      {"input": [13, 4], "output": [52]},
      {"input": [3, 0], "output": [0]}
    ]
  }
}
```

Use an empty checks array when only the public result matters. At least one assignment needs an expectation. Rubrics bind the session boundaries, assignment order, text and input vectors. The same expectations can assess different policies, clients and seeds. Record those factors separately. Both the file and compact JSON must fit 2 MiB. An output contains up to 256 signed 32-bit integers. Each additional input contains up to 32. Supply up to 16 additional inputs per assignment, distinct from each other and the public input. The complete rubric allows 256 additional checks.

```sh
python3 -m genesis2 --json assess examples/agenda/tickets-claude.jsonl tickets-answers.json
```

No rubric is loaded during a live run. An assessment never changes the journal, selects a worker or supplies any model feedback. The result includes the source digest and a digest of the compact rubric. The original tool session remains ungraded. Verification alone cannot establish when an operator wrote a rubric or what was previously visible to a model.

## Interpret the comparison with blank memory

For each scored selection, replay the identical program and public input on a new empty machine. **Blank** shows whether the answer still matches. A blank miss after an original match shows this particular execution depended on prior cells. That can mean data, instructions or both. A blank match can also arise when the model read the displayed memory before emitting a literal answer. No model is run on a different prompt.

Each additional check independently runs the final program from its exact **pre-action memory**, then from blank memory. None of its changes persist. Earlier work on that job can already be present. Jobs with no selected program skip all such checks. JSON reports the requested, executed and passed counts separately. Check results are independent of the public match total. A mismatch can still pass an additional check.

Recorded tokens and fuel include setup, failed attempts and unscored tasks. Offline fuel is shown separately for the extra executions with original memory and all blank executions. Prior calls count invocations of eligible stored code during the recorded work, including setup. A match on an empty vector says nothing about the quality of a required write. Use later retrieval jobs, memory inspection and actual invocation records to investigate persistence. None of these measurements by itself establishes workflow improvement.

## Attempted calls and retained work

The public VM call counts in `--json assess` cover each job and the total. You can also find them by session and total in `verify-series`, by arm in `verify` and by request, block and run in `score-stream`. These count recorded call frames, including nested calls and attempts from failed transactions. Private probes, additional checks and blank-memory replays are excluded. The project customer simulation reports an aggregate number of calls separately in `example.calls`. It has no individual frame traces in the builder receipt and is excluded from these counts.

* `vm_attempted` equals `vm_returned` plus `vm_faulted`. A call can return before a later instruction in the same transaction faults. Its return still counts even if the machine rolls back its effects.
* `vm_unresolved` counts attempts that faulted before resolving a nonempty, printable, terminated source. An invalid address is one example.
* `vm_inherited_faults` counts faulting calls whose entire source and terminator came unchanged from the start of that VM transaction. A parse error or a nested failure can cause this. In a stream the activation transaction starts just after setup. The stored code can be locally inherited from setup even on its very first request.

The last two are disjoint subsets of faulted calls. Other faults can occur on new or partly edited source. The existing **prior_calls** measure credits successful prior code use under each experiment’s retention rules. See the [named-version study](../../examples/versions/README.md) for a concrete case with zero credited calls and four inherited faults.
