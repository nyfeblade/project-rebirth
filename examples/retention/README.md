# Can a worker recover earlier records?

A customer supplies three signed integers. Another customer supplies three different ones. Both ask for their original values. The model chooses how to handle the data. There is no customer table, filing system or lookup primitive.

## What happened

|Work arrangement|Verified runs|Aborted runs|Correct lookups|Correct lookups that failed with blank memory|
|---|---:|---:|---:|---:|
|Ordered jobs in one client|8|0|2 of 16|2 of 2|
|Fresh client for each job|8|0|4 of 16|4 of 4|
|All four requests visible at once|6|2|10 of 12|0 of 10|

**All six verified all-visible sessions exhausted their ten actions.** The model declared all twelve lookups complete. It closed only two of twelve storage jobs. Ten storage jobs remained open, including four the model never attempted. No all-visible session finished the full queue.

The difference is easiest to see in a trace. In the all-visible condition a program emitted literal values from the public request list. Those literals still worked when its original machine memory was removed. In ordered work one recurring error was to use temporary registers for long-term storage. Another was to overwrite the first customer's values with the second customer's values. None of the verified actions received prior-code invocation credit.

These are exploratory observations under different prompts and action budgets. They cannot establish that fresh clients have an advantage, or that matching after memory removal proves the model never read stored data. The extra exposure makes the all-visible condition unsuitable as a test of retention. Neither ordered mode showed the model the future inputs. Because a blank-memory test reruns a **program**, the model may have read the displayed memory before producing its program.

## Inspect the evidence

Use these commands from the project root. The same per-session rubric works for ordered and all-visible jobs with identical text and inputs. The multi-session version preserves the four session boundaries. The first two tasks have no output score. The two later lookups require an exact vector. Only a committed answer declared finished counts.

```sh
python3 -m genesis2 assess examples/retention/123-order-plain-choice.jsonl examples/retention/order-plain-session.json
python3 -m genesis2 assess examples/retention/123-order-plain-directed.jsonl examples/retention/order-plain-session.json
python3 -m genesis2 assess examples/retention/123-label-cells-handoff examples/retention/label-cells-series.json
python3 -m genesis2 report examples/retention/123-order-plain-choice.jsonl visible.html
python3 -m unittest test_retention
```

All 24 cells in the study are included. Filenames encode the base seed (123 or 445), customer names (order for first and second, label for 10 and 20), prompt (plain or cells to remind the agent what persists) and mode. The local Qwen3 8B model supplied decisions through supervised Claude Code with diagnostic instructions. Ordered and choice sessions each allowed ten decisions. Fresh clients used the same lock in four sessions, each reserving three decisions and advancing the seed by three. The 22 verified trials consumed 124 decisions. Repetition under the same model and equivalent generated behavior does not supply independent evidence.

The two order-cells-choice files ending in .aborted each recorded one unconfirmed response at the 512-token limit. Neither contained a completed action. They are deliberately excluded from the lookups above. Normal verification must refuse them. The test checks their file digests, failure records and rejection. These development journals are unsigned, like all local Genesis evidence.
