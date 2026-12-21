# A machine specification without worked examples

Can a coding agent build a workflow with only a description of the machine, the objective, the current input and what it has left in memory? These are development experiments with a completely blank starting world. Every decision used a new supervised Claude Code process and a broker-supplied prompt with local Qwen3 8B. All decisions in each run used the same frozen guest image and driver. The client received no private grading data. See the exact [reference](../../genesis2/stream_bare.py).

## Replay two comparisons

```sh
python3 -m genesis2 score-stream examples/bare/service-choice.jsonl examples/streams/service-answers.json --against examples/bare/service-manual.jsonl --html bare-service.html
python3 -m genesis2 score-stream examples/bare/approvals-choice.jsonl examples/bare/approvals-answers.json --against examples/bare/approvals-manual.jsonl --html approvals.html
python3 -m genesis2 inspect examples/bare/approvals-manual.jsonl --limit 4
python3 -m unittest test_bare_panel
```

The service plan uses the [same twelve requests](../streams/service.json) as the earlier worked-example experiment. The [approvals plan](approvals.json) has four blocks of eight requests. It asks for approvals, historical lookups, derived prices and pairs of older prices in sequence. It supplies approval IDs as customer data. It specifies no memory layout. The [answer sheet](approvals-answers.json) was written before launch and checked independently with a table of prices.

| Job and policy | Correct | Wrong | Failed | Model decisions | Tokens | Machine fuel |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Service, agent choice | 3 | 0 | 9 | 12 | 6,400 | 62 |
| Service, manual | 3 | 1 | 8 | 12 | 5,854 | 28 |
| Approvals, agent choice | 0 | 0 | 32 | 64 | 37,986 | 720 |
| Approvals, manual | 2 | 2 | 28 | 63 | 34,535 | 89 |

None of these four runs retained a cell write or automated a later request. In the manual approvals run the first two requests produced the right price only after a repair on each. Both initial submissions contained multiple top-level expressions. The model assigned temporary registers, which reset after each execution. It never correctly retrieved an earlier price. Across the two approval runs, 38 final deliveries failed the single-expression requirement. A sequence such as `(get 120) (get 154)` lacks both an enclosing expression and output operations. A machine return value alone cannot stand in for an emitted vector.

With the earlier worked examples, agent choice scored 7/12 on service. With an extra planning menu and two planning decisions the other study achieved 12/12. Those prompts also changed wording, the machine reference and how decisions were requested. This is a comparison of protocols, with no evidence that the presence of examples alone explains the gap. A valid journal can describe complete failure at the task.

## Live conditions

```sh
python3 -m genesis2 stream claude.lock examples/streams/service.json fresh-service.jsonl --bare --seed 125 --model qwen3:8b --dry-run
python3 -m genesis2 stream claude.lock examples/bare/approvals.json fresh-approvals.jsonl --bare --seed 7326 --repairs 1 --model qwen3:8b --dry-run
```

Use a new destination for each run. Append `--manual` to require a model decision on every request. Remove `--dry-run` for live work with a qualified local profile. The order used was service choice, service manual, approvals manual and approvals choice. Approval attempts could be retried once only on a delivery failure. The 8B trials used prompt version 4 and no planning calls. Only the plan goes into the live command. The model never receives the score. Local logs are unsigned and do not prove authorship or the time of a trial.
