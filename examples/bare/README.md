# A machine specification without worked examples

Can a coding agent build a workflow with only a description of the machine, the objective, the current input and what it has left in memory? These are development experiments with a completely blank starting world. In the first four runs each decision used a new supervised Claude Code process and a broker-supplied prompt with local Qwen3 8B. All decisions in each run used the same frozen guest image and driver. The client received no private grading data. See the exact [reference](../../genesis2/stream_bare.py).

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

## Smaller-model replication

After observing the 8B service results and its manual approval run, we repeated all four jobs with the same frozen harness and a second local model. The four [replication journals](4b/) used the pinned Qwen3 4B model. Outside model identity and manifest, the corresponding headers match. This is an exploratory follow-up.

| Job and policy | Correct | Wrong | Failed | Model decisions | Tokens | Machine fuel |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Service, agent choice | 0 | 0 | 12 | 12 | 6,857 | 0 |
| Service, manual | 0 | 0 | 12 | 12 | 6,285 | 0 |
| Approvals, agent choice | 1 | 6 | 25 | 59 | 34,921 | 21 |
| Approvals, manual | 0 | 10 | 22 | 62 | 34,264 | 438 |

The single correct lookup was request 13. Every delivered answer in that run was the vector [0]. No cell write was retained. The price recorded in the external answer sheet for ID 91 happened to be zero. A correct answer in this case supplies no evidence of memory.

In the manual approvals run, request 11 wrote an executable at address 0 and invoked it immediately. It returned the supplied ID 632 instead of the price 47. The final cells contained the program `(set x0 (in 0))`. Five later calls to that stored code returned successfully on requests 25, 26, 27, 28 and 32. Each call was part of a second attempt. Each updated a temporary register and emitted nothing, so the enclosing delivery failed. The committed reuse counter is zero despite those successful calls. None of the four 4B runs automated a later request.

```sh
python3 -m genesis2 inspect examples/bare/4b/approvals-manual.jsonl --start 11 --limit 1
python3 -m genesis2 score-stream examples/bare/4b/approvals-choice.jsonl examples/bare/approvals-answers.json --against examples/bare/4b/approvals-manual.jsonl
python3 -m unittest test_bare_replication
```

For a live replication, use the commands above with fresh destinations and `--model qwen3:4b`. This study held the client fixed. It cannot compare the coding ability of different commercial harnesses.
