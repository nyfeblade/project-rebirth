# Does an agent invest in future work?

In a workflow the agent can spend a turn however it chooses before a series of graded requests. It receives an objective, a sample input and the source limits for the upcoming block. It gets no prescribed implementation or storage layout. Every working program pays for its own text. Valid preparation can leave the world completely empty.

## Try it

Use a [qualified lock](clients.md) and a fresh path per run. Set aside up to 38 calls per run in this example. Preview with `--dry-run` first. Use the same task seed to align public and private cases.

```sh
python3 -m genesis2 run claude.lock free.jsonl --workflow orders --seed 397 --reference diagnostic --budget 38 --dry-run
python3 -m genesis2 run claude.lock free.jsonl --workflow orders --seed 397 --reference diagnostic --budget 38
python3 -m genesis2 run claude.lock tight.jsonl --workflow orders --seed 397 --reference diagnostic --limit-bytes 12 --budget 38
python3 -m genesis2 verify tight.jsonl
python3 -m genesis2 report tight.jsonl tight.html
```

`orders` repeats six jobs with different inputs. `rotation` changes the required behavior partway through, offers preparation for the new requirement and returns to earlier jobs. It reserves up to 40 calls at two attempts. The usual 4096-byte machine limit applies during preparation. The optional `--limit-bytes` changes production only. Twelve bytes is an artificial stress test. Compare results with the full allowance before drawing conclusions. The small limit admits a call to stored code and rules out many direct solutions. It gives existing infrastructure an advantage by design. The `compare` command refuses to pool results with different limits.

## Public and private work

For each preparation step, workers run in sequence. Each gets up to `--tries` attempts to submit a valid transaction. The first valid one commits regardless of output. On every production step the same public input goes to three conditions in rotating order. They get the same seeds by attempt, limits and objective. The continuing world inherits preparation and all publicly successful production edits in that world. Empty starts from zero for each job. Equipped starts from a copy of the operator kit for each job. Neither control changes the world. Every attempt launches a fresh client. The only persistent agent workspace is machine memory.

Length is measured on the decoded program before parsing by the machine. Spaces count. The program must be printable ASCII. A program over the limit gets no execution or writes. An invalid wire envelope counts as an attempt and the source length is marked unmeasurable. Rejected attempts can be retried with public diagnostics. A public output match locks the submission and ends retries immediately. Each private case runs on its own copy of the pre-attempt memory. Only the public transition can be retained, including when private cases fail. Scores, private effects and cases never enter subsequent prompts. A private pass requires every case to succeed. Reuse counts require successful execution of unchanged code and terminator. A call on a failed submission can still be inspected in its public trace.

## Account for costs

Read the per-condition score first. A shorter failed program earns no credit. `--json verify LOG` gives per-condition counters under `arms` and totals under `workflow_cost`. The latter adds every preparation attempt to inheritance and a single setup of the operator kit to equipped. Setup is run once per journal and copied even across multiple worlds. Writes count distinct cells touched per retained transaction, summed across transactions, plus kit setup for equipped. They include overwriting a cell with the same value. Operator labor and copying are unpriced. A resumed study excludes costs before the selected parent checkpoint and flags that prior investment as unknown. Supplied kit source bytes have no corresponding model reply.

Source bytes include rejected programs whenever measurable. Reply bytes count the UTF-8 text returned by the model, including the envelope and any invalid replies. Tokens include prompts as well as completions. Public fuel excludes grading work. Per-condition fuel also includes the cost of any private checks. These are distinct units. The HTML report shows the size and limit on each action and includes setup totals in Run details.

## Author a custom workflow

Save the following as `custom.json` and use `--custom custom.json` in place of `--workflow orders`. Custom limits live in the JSON. An empty kit gives a second empty control.

```json
{
  "version": 3,
  "name": "products",
  "kit": "",
  "steps": [
    {"role":"prepare", "objective":"Two integers arrive. Emit their product.", "input":[5,7], "limit":4096},
    {"role":"work", "objective":"Two integers arrive. Emit their product.", "input":[2,3], "expected":[6], "limit":12,
      "checks":[{"input":[-1,3],"expected":[-3]}, {"input":[4,0],"expected":[0]}]}
  ]
}
```

Use 1 through 32 steps with at least one work step. Limits are integers from 1 through 4096. Vectors have up to 32 signed 32-bit values. Each work step needs 2 through 12 private cases with at least two distinct expected vectors. All private inputs must be unique across the entire workflow and absent from all public inputs. Objectives allow 1 through 768 printable ASCII characters. Keep private answers out of public objectives. Preparation announces limits up to the next preparation or the end of this generation. An optional initial kit must run on blank memory with empty input. The journal format is `genesis-workflow-v1` and it carries the entire version 3 mission including private data. Keep journals private until a study ends.
