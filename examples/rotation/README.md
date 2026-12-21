# A price revision across six fresh clients

Can independent sessions preserve the right version of a price? Each series starts from blank memory. The model sees public work and can choose how to organize it. A number in an input is an approval identifier. The operator never assigns storage addresses or an editing method.

| Session | Client path | Work | Control | Action limit |
| --- | --- | --- | --- | ---: |
| 1 | Claude Code | Approve two prices | Fixed order | 2 |
| 2 | Codex | Recall both | Decide when to finish | 4 |
| 3 | OpenCode | Make a revision and recall an older price | Choose order and completion | 4 |
| 4 | Pi | Retrieve both the revision and its original | Fixed order | 2 |
| 5 | Stdio reference client | Retrieve two pairs of prices | Decide when to finish | 4 |
| 6 | Packaged Claude Code | Retrieve one price and one pair | Choose order and completion | 4 |

All three runs used the [same plan](plan.json), local Qwen3 8B, seed 481, guest driver and six client images. The client paths include a protocol fixture and two ways of launching Claude Code. A fresh client does not imply a different model. The [answer sheet](answers.json) was fixed before execution and supplied only to offline assessment. Approval 11 was priced at 47. Approval 23 was priced at −6. Approval 37 should be 8 more than approval 11, while 11 must still return 47. The two publication tasks reveal their answers. The remaining ten assignments supply only identifiers and, for the new revision, the price change.

## Replay offline

Run from the project directory.

```sh
python3 -m genesis2 verify-series examples/rotation/bare
python3 -m genesis2 assess examples/rotation/bare examples/rotation/answers.json
python3 -m genesis2 assess examples/rotation/original examples/rotation/answers.json
python3 -m genesis2 assess examples/rotation/diagnostic examples/rotation/answers.json
python3 -m genesis2 inspect examples/rotation/bare/003.jsonl --parent examples/rotation/bare/002.jsonl
python3 -m genesis2 verify examples/rotation/total.jsonl
python3 -m unittest test_native_rotation
```

## What survived

| Reference | First approvals | Later assignments | Decisions | Committed actions | Tokens | Fuel | Session seconds |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Bare | 0/2 | 0/10 | 19 | 10 | 10,852 | 154 | 56.02 |
| Original | 1/2 | 0/10 | 18 | 14 | 9,393 | 51 | 50.47 |
| Diagnostic | 1/2 | 0/10 | 16 | 16 | 9,073 | 107 | 48.37 |

Each group had the same 20-action ceiling. A committed action can omit required output, produce a wrong value or leave the job open. Scores include unstarted and unfinished assignments. The two correct actions emitted the literal 47 and still matched on blank memory. That comparison reruns the same program without the cells. It cannot reveal what program the model would have written on a different prompt. No stored program completed a call in any series.

* **Bare** supplied a symbolic grammar with no worked programs. Both initial submissions contained several top-level expressions and failed to run. Two calls to address zero found no code. During session 3 the model used approval 11 as an address, read zero, added 8 and wrote 8 back to cell 11. This was the only committed write. It never created the requested approval 37. The sixth session executed `(out (get 11))` and returned the same wrong value, 8. The error survived three client changes.
* **Original** supplied worked examples. The agent emitted 47 for the first price, then subtracted −6 from 23 on the second. No program wrote to memory.
* **Diagnostic** added a sequencing example and enables detailed public failure feedback. All 16 actions committed. The only write put zero into cell zero. The model had no retained price to retrieve. In this run there was no VM fault to trigger a repair diagnostic.

These are three descriptive development runs. Formatting, examples, actions, feedback and subsequent prompts can differ. These data cannot establish that adding demonstrations caused a change or that a client, model or version system is superior.

## A new run

After [setup](../../docs/v2/operations.md) and [qualification](../../docs/v2/clients.md), use one compatible lock repeatedly, or supply up to six locks for this plan. This example previews the assignments with just Claude Code. The recorded rotation additionally used Codex, OpenCode, Pi, a packaged stdio reference client and a packaged Claude Code launcher. See [packaging](../../docs/v2/pack.md) for the latter two. Images and binaries are external to the study files.

```sh
python3 -m genesis2 series examples/rotation/plan.json my-run claude.lock --reference bare --seed 481 --dry-run
```

Remove `--dry-run` to launch with a fresh destination. Then run `python3 -m genesis2 assess my-run examples/rotation/answers.json`. The recordings are unsigned. Replaying checks their internal consistency and the declared answers.

## Separate quickstart

The [four-action example](../../README.md#start-a-supervised-session) used bare instructions and fresh Claude Code with Qwen3 8B. Each action received 7. We expected consecutive single-integer outputs of 7, 14, 21 and 28. All four emitted 7 followed by nine zeros and touched no cells. The [record](total.jsonl) contains four committed actions using 2,248 tokens and 84 fuel. This is an ungraded session with an operator comparison against the stated goal.
