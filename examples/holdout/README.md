# Can the agent transfer a simpler routine to a harder job?

**No program reached private grading.** The three runs consumed all 30 decisions, including retries. All six training jobs failed, so there was no infrastructure to inherit. Inherited and empty conditions received byte-identical tasks and returned byte-identical responses at each matching seed and attempt. Comparing those two conditions cannot tell us how much a working tool would help.

| Condition | Passed jobs | Decisions | Input tokens | Output tokens | Model seconds | Client seconds |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Training | 0/6 | 12 | 6,289 | 840 | 43.79 | 55.68 |
| Inherit, evaluation only | 0/3 | 6 | 4,181 | 3,072 | 141.65 | 147.61 |
| Empty | 0/3 | 6 | 4,181 | 3,072 | 137.31 | 143.52 |
| Equipped | 0/3 | 6 | 4,000 | 1,130 | 57.09 | 62.98 |
| All calls | 0/15 | 30 | 18,651 | 8,114 | 379.85 | 409.79 |

Including training, inheritance used **18 decisions and 14,382 tokens**. The empty condition used 7,253 tokens and the equipped condition 5,130. The full study used 26,765 tokens. Client seconds include model time and are summed from per-decision elapsed times. No agent program consumed machine fuel, committed a write or called prior code. All three matched comparisons against each control were ties on task failure. Private accuracy is undefined because zero probes ran.

| Seed and journal | Decisions | Input + output | Inheritance including training | Client seconds |
| --- | ---: | ---: | ---: | ---: |
| [443](443.jsonl) | 10 | 6,117 + 2,522 | 4,744 | 128.61 |
| [907](907.jsonl) | 10 | 6,191 + 2,612 | 4,885 | 131.12 |
| [1559](1559.jsonl) | 10 | 6,343 + 2,980 | 4,753 | 150.07 |

Seventeen submissions failed with an unknown or missing operator. In the first attempt of seed 443, the model tried `filter`, `lambda` and `>=`. None exists on this machine. Thirteen other replies reached 512 output tokens and failed JSON validation. Twelve of the 15 retries repeated the preceding raw response exactly. The original journals include all failures. Each scheduled run launched once, with no replacement runs or excluded seeds.

This is evidence of a limitation of this model and interface on this task. It cannot establish that the core is optimal, that bigger models would succeed or that agents improve their workflows without assistance. For successful but explicitly structured automation see the [planning study](../streams/README.md#separate-planning-on-the-same-jobs).

## What the model saw

A first job asked for the count of samples at or above a threshold. A second asked for the length of the trailing run of such samples. Both tasks had hidden targets. A correct submission could leave data or code in the world.

The final job asked for the longest qualifying run and its earliest starting position. For example, with threshold 10 and samples 11, 10, 9, 12, the first two samples form the best run. The required output is `[2,0]`. An empty result must be `[0,-1]`.

One public example determines whether a candidate advances. The first program that solves it runs against eight private inputs in disposable copies. Passing the job requires all eight. The public failure feedback can trigger a second attempt. The model receives no private results. All three evaluation conditions use the same attempt seeds and public assignment.

* **Inherit** starts with the state left by training.
* **Empty** starts with zeroes.
* **Equipped** starts with two human-provided helpers for comparing values. The setup program uses 72 source bytes and costs 49 units of machine fuel per seeded setup. This setup cost is separate from proposal fuel. We did not measure the author's time.

This is a supervised **text** trial with one fresh Claude Code 2.1.353 process per decision, using the local Qwen3 8B model. There are no native tool sessions in this comparison. The diagnostic reference gives syntax examples and bounded public feedback. Compare the separate [bare sessions](../rotation/README.md) if you want to see behavior without examples.

## Design and identity

The operator fixed the three seeds, one client, model, conditions, retry rule and budget rule before the first model call. The [launch record](launch.json) preserves the original argument vectors. Its relative paths describe the build workspace. The [start record](started.json) binds those arguments by SHA-256. Neither is a signed timestamp. The private cases are available to the operator in the source and records. Treat these seeds as exposed for future work.

| Component | Identity |
| --- | --- |
| Source commit | `1e6011995c1b669fa43d3f9acbd71b0898adc9e8` |
| Frozen source ZIP SHA-256 | `5e07cf887dc86e9853302cfad8927d72fb0f1a4c1aa2ead12620b3fb458f08a9` |
| Launch record SHA-256 | `fd5bd05c930db5fa563ffe6251bbb1a1040668100ae45eab78accbf84f0b2199` |
| Model manifest SHA-256 | `500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41` |
| Guest driver SHA-256 | `4c4fc92ad019e62859611c2aa466fcee6a7b1828c4e1b426b1ae99fc64cbe911` |
| Client image | `sha256:7f1974e86fd9635b0ebd8a5083afb9b5037a89826cfb58aa34047426c9d852a0` |

The final distribution includes subsequent evidence, tests and documentation. Its archive hash differs. Check the frozen archive digest in a local checkout containing the commit using `git archive --format zip --prefix Genesis/ 1e6011995c1b669fa43d3f9acbd71b0898adc9e8 | shasum -a 256`. ZIP bytes can depend on Git version and environment.

The command template below is for recording the design. Replay the supplied files for analysis. The three original dry plans reserved 10 calls and at most 5,120 output tokens each. Planning did not launch a guest. Before any dry plan or model call, two local checks of the packaging script failed on path handling and a Python name collision. Both were fixed in the operator script. They left the frozen source unchanged.

```sh
python3 -m genesis2 --json run claude.lock trial.jsonl --mission holdout --seed 443 --worlds 1 --workers 1 --generations 1 --tries 2 --reference diagnostic --model qwen3:8b --budget 10 --dry-run
```

## Check the record offline

From the top of the package, run the following.

```sh
python3 -m unittest test_holdout_evidence
for seed in 443 907 1559; do
  python3 -m genesis2 verify "examples/holdout/$seed.jsonl" --expect-driver 4c4fc92ad019e62859611c2aa466fcee6a7b1828c4e1b426b1ae99fc64cbe911 --expect-model 500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41
done
python3 -m genesis2 prompt examples/holdout/443.jsonl --decision 1
```

The [tests](../../test_holdout_evidence.py) independently enumerate all possible qualifying intervals to check the oracle. They also run the operator's [pre-existing reference submissions](../../test_objectives.py) on all 33 inputs. These solve the tasks in the same integer machine without persistent writes. No reference solution was given to the agent. The three seeds produce different cases, so inspect the matched comparisons **within** each record. The `compare` command requires identical designs.
