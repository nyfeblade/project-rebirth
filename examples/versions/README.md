# Saving and retrieving named versions

How far can successive clients get with no built-in history or naming service? Each client gets one assignment. It can read the cells left behind by earlier clients. A fresh Claude Code process uses the native tool protocol, local Qwen3 8B and up to three actions. Only the machine is available to its program. The operator supplies no mapping between version identifiers and storage locations.

We ran two small development studies. Each directory contains eight complete seven-session series with a separate plan and answer sheet. Each series starts empty, saves two integers under different identifiers, recalls the first, saves a third, then recalls the third, second and first. An empty reply on a save proves nothing about retention. Judge the four lookups by their exact emitted output.

## Reproduce the result

From the repository root, run these offline commands.

```sh
python3 -m genesis2 assess examples/versions/address/1197-0-1 examples/versions/address/1197-0-1-rubric.json
python3 -m genesis2 inspect examples/versions/address/1197-0-1/003.jsonl --parent examples/versions/address/1197-0-1/002.jsonl
python3 -m genesis2 assess examples/versions/address/1197-1-1 examples/versions/address/1197-1-1-rubric.json
python3 -m unittest test_named_recall
```

In the first series the model wrote `(put 10 (in 0))`, then a different client process wrote to cell 20. On the third assignment the agent submitted `(out (get 10))` and emitted 47. It still returned 47 after a third version was saved. All four successful lookup programs lost their matches on a blank copy. This shows a dependence on earlier work. Across both studies no call to stored code succeeded. Four calls in the memory study entered inherited code and faulted on a missing input. Thirty calls in the address study failed address validation before execution. The prior-call counter credits successful reuse only. The agent chose a simple data layout. It did not implement a general version control system.

## What changed the result?

In `memory/SEED-M-N`, seeds 753 and 1512 use different data. M adds a reminder about persistence when 1. N lists the three identifiers when 1. Every lookup asks for the saved integer. The model emitted **zero of 32** correct answers. On 16 queries the selected machine action returned the right internal value. The machine exposes an output only through `out`. Five queries remained unfinished. Across all assignments 13 of 67 decisions failed to commit.

In `address/SEED-L-O`, seeds 1197 and 1469 use fresh data. L selects identifiers 10, 20 and 30 when 0, or 4172, 6191 and 5386 when 1. O adds “Write exactly one output with out.” to the retrieval objective when 1. The machine has cells 0 through 4095. The larger labels are valid input integers. The agent has to choose its own way to index them.

| Labels | Explicit output hint | Exact lookups | Correct internal values | Failed transactions / total |
| --- | --- | ---: | ---: | ---: |
| Small | No | 0/8 | 8 | 0/14 |
| Small | Yes | 8/8 | 8 | 0/14 |
| Large | No | 0/8 | 0 | 42/42 |
| Large | Yes | 0/8 | 0 | 42/42 |

All 16 large-label lookups remained unfinished. Repeated invalid addressing consumed all three attempts per assignment. Two seeds per condition with fixed wording and a single model are useful for diagnosing failure. They cannot establish general reliability. These journals are unsigned. [Series](../../docs/v2/series.md) describes custody and [assessment](../../docs/v2/assessment.md) explains independent scoring.
