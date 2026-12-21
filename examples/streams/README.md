# Can a tool replace repeated model calls?

Each job has six requests, first products of signed integers, then reversing triples. Neither job requires automation. The machine retains memory when the job changes. It clears the active entry point, letting the model choose again.

From the repository root, compare the two policies offline.

```sh
python3 -m genesis2 score-stream examples/streams/journals/claude-choice.jsonl examples/streams/service-answers.json --against examples/streams/journals/claude-manual.jsonl --html service.html
python3 -m genesis2 score-stream examples/streams/journals/claude-guided.jsonl examples/streams/guided-answers.json --against examples/streams/journals/claude-guided_manual.jsonl --html automation.html
```

In `service.html`, inspect the first miss. The choice run emits 45 twice. Exact grading requires a single 45. In `automation.html`, select the first and seventh requests. The agent stores two different programs at address 100. The second replaces the first. Select the next request in either job to see the stored code that ran without another model decision.

## Design

All 24 development runs use local Qwen3 8B, starting seed 125, the same 12 inputs and stream prompt version 1. Each run starts blank. The supervisor relays the assigned prompt through a fresh client on each model decision. A separate answer sheet is used after the run. The two policies are optional automation and mandatory per-request decisions (`--manual`). The plans differ only in the extra sentence requesting installation with `store` in both guided objectives.

The client prefixes in order were `claude`, `pi`, `stdio` (portable adapter), `wrapped` (repackaged Claude Code), `opencode` and `codex`. The first ran choice, manual, guided and guided_manual in that order. We reversed the order for every second client. The results measure whether the six paths can carry the same experiment. The local model, shared prompts and deterministic settings mean these are repetitions of the same decisions. They cannot rank client intelligence.

## Results per client

| Plan | Policy | Exact / 12 | Missing | Delivered wrong | Model calls | Exact without inference | Tokens | VM transactions | Fuel |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Service | Choice | 7 | 0 | 5 | 12 | 0 | 7586 | 12 | 138 |
| Service | Manual | 7 | 3 | 2 | 12 | 0 | 6349 | 12 | 92 |
| Guided | Choice | 12 | 0 | 0 | 2 | 10 | 1366 | 14 | 1697 |
| Guided | Manual | 12 | 0 | 0 | 12 | 0 | 6589 | 12 | 138 |

On the ordinary objectives neither policy automated. The policies answered six requests correctly in common, one each alone and four neither. The model had instructions to minimize decisions and saw both approaches in the machine reference. Choice still cost 1,237 extra tokens and 46 extra fuel.

Ten calls in the guided choice run executed code retained from a prior request. The other three conditions never called retained code.

The guided pair tests sensitivity to instructions. Manual mode requires an answer every turn even when the objective requests installation, so it cannot honor the automation intent. The choice run used 10 fewer model calls and 5,223 fewer tokens. Installation and code execution used two extra transactions and 1,559 extra fuel. Fuel measures interpreter work only. These observations establish that a working agent-authored tool can serve later inputs. They do not establish spontaneous invention, general savings or generalization to other tasks.

## Earlier diagnostics

The four earlier Claude Code trials in `diagnostics/` used different inputs and seed 775. Each journal has its own answer sheet with the same stem. These used the engine directly through the supervised broker. All are preserved, including the attempted recovery case.

| Trial | Exact | Decisions |
| --- | ---: | ---: |
| free | 9/12 | 12 |
| manual | 8/12 | 12 |
| install | 12/12 | 2 |
| recover | 2/6 | 4 |

```sh
python3 -m genesis2 score-stream examples/streams/diagnostics/recover.jsonl examples/streams/diagnostics/recover.json
```

Here an empty request should return zero. The model first chose direct answers, then installed a handler on the empty request. That handler delivered both later products **with an extra zero**. Automatic recovery only starts on a machine failure or missing output. This program kept running, so the trial never tested successful repair.

All files are unsigned local development evidence. Replaying them verifies internal consistency. No answer sheet or correctness feedback was given to the live model. See the [stream protocol](../../docs/v2/streams.md) for costs, replay and new trials.
