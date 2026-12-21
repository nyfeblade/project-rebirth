# Can a working program come out of a failed attempt?

A worker tried to automate product requests and made a syntax error. With one chance to see the public failure and try again, it corrected the parentheses and left a usable program in memory. **It still failed whenever the customer left out the quantity.** The same behavior recurred across both planning option orders.

## Reproduce this case offline

```sh
python3 -m genesis2 score-stream examples/repairs/plain/product-once-first.jsonl examples/repairs/product-answers.json
python3 -m genesis2 score-stream examples/repairs/retry/product-once-first.jsonl examples/repairs/product-answers.json --against examples/repairs/retry/product-once-first-manual.jsonl --html repair.html
python3 -m genesis2 inspect examples/repairs/retry/product-once-first.jsonl --limit 4
python3 -m qa.repair_panel
python3 -m unittest test_repair_panel
```

Open `repair.html` and select request 1. The initial submission had the wrong argument count in an `if` expression. After a diagnostic, the same model returned valid code at cell 100. The first execution emitted 27. Requests 2 and 3 used the program without inference. A one-item vector on request 4 caused a fault because the tool tested whether the length was nonzero before reading the second item. Request 6 repeated the problem. The agent reinstalled identical code on 5 and 7. Request 8 ran automatically. In the run without repairs, all eight deliveries failed.

The QA helper replays the complete panel and tests each stored artifact on all eight familiar inputs. Each probe resets to the cells just after that installation. The three product installations shared an entry digest and passed requests 1, 2, 3, 5, 7 and 8. Reinstallation restored service without extending its coverage. The summation installations passed only the two empty lists on these probes. The version handler installed on request 6 in the retry-enabled once-first run returned the supplied ID. It passed none of the eight original requests.

## Matched development runs

We froze the six public plans and separate answer sheets before launch. A first panel used standard delivery and the second permitted one additional code decision after a failed delivery. A committed wrong answer alone never triggered a retry. Neither the answer sheet nor the offline result reached the worker. Both used local Qwen3 8B through the supervised Claude Code text path. The broker supplied the model context. Each decision started a fresh client. Cells persisted within a run. All 48 journals completed.

Each panel has six jobs, two planning menu orders, two policies and eight requests per run. Under one policy the model chose between planning for one response or for a reusable worker. The chosen instruction was then included in the coding goal. It chose batch 11 times out of 12 in each panel. Under manual control there was no planning call. The two manual order labels repeat the same prompts and seeds. They are included to retain all runs. The prompts, jobs and model are shared, so these totals are descriptive and correlated.

| Policy and attempts | Correct | Wrong | No delivery | Correct with zero inference | Model decisions | Tokens | VM fuel |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Planning, one | 15 | 14 | 67 | 0 | 104 | 70,791 | 18,687 |
| Planning, up to two | 29 | 17 | 50 | 6 | 160 | 120,918 | 18,713 |
| Manual, one | 28 | 26 | 42 | 0 | 96 | 54,898 | 502 |
| Manual, up to two | 28 | 26 | 42 | 0 | 138 | 86,286 | 548 |

Each policy row covers 96 requests. Every planning row includes 12 planner calls and 2,150 planner tokens. Across both policies 102 retry decisions consumed 82,447 input and output tokens. Ten retry attempts delivered an answer. Four delivered a correct answer. The total increase of 14 exact matches includes effects on later requests. Six correct unattended answers lost their matches when we ran their final action on empty cells. Manual retries cost 42 extra calls and added no correct answers.

| Job | Planning, one | Planning, up to two | Manual, either setting |
| --- | ---: | ---: | ---: |
| Product, optional quantity | 0 | 12 | 2 |
| Reverse variable-length input | 14 | 14 | 14 |
| Sum, including empty lists | 0 | 2 | 6 |
| Divide, including zero divisors | 0 | 0 | 0 |
| Running balance | 0 | 0 | 0 |
| Save and retrieve named versions | 1 | 1 | 6 |

Each cell covers 16 requests. Forty-three matched requests were correct in both panels, 14 only with retry, zero only without and 135 in neither. The public prompt digests and seeds matched for 171 pairs of first coding decisions. Their raw answers were identical in all 171 cases. Earlier state changes or unattended work can make the remaining pairs incomparable at the prompt level. The additional successes occurred only in product and sum. The experiment shows a useful syntax correction and subsequent reuse. It does not establish reliable maintenance, autonomous optimization or a general versioning system.

## Repeat with a live isolated client

Use new journal names. The model and client must be available locally. The [stream guide](../../docs/v2/streams.md) explains the optional flags and resource charges.

```sh
python3 -m genesis2 stream claude.lock examples/repairs/product.json product-new.jsonl --model qwen3:8b --seed 303 --plan-first once-first --repairs 1 --dry-run
```

Remove `--dry-run` to launch. Substitute the job file, change order to `batch-first`, add `--manual` for the control or change the repair limit to zero. Keep answer files outside the client. Score each run separately or match planning against its manual control under the same repair setting. The special QA helper also compares the two panels across repair settings and checks the plan, pin values and expected outputs. The earlier panel uses prompt version 2 and the second uses version 3. The journal chain is unsigned.
