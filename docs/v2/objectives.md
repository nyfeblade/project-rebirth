# Continuing objectives

A mission is an ordered sequence for one world. Training gives the agent a chance to carry information forward or create tools of its own. Any valid implementation that emits the required vector can pass. No memory address, data representation or workflow is required.

Each built-in ends with one self-contained transfer test. The runner can give exactly the same problem to an agent inheriting the training world, one starting blank and one receiving an operator-authored toolkit. The test's objective, public input and public expected output are visible. Its other cases remain in the grader. Run the same submitted program on a fresh copy of the starting state for each case. Do not let a trial alter the next trial's cells. A correct public answer alone cannot pass because at least two private answers differ.

|Mission|Training steps|Private cases|What changes|
|---|---:|---:|---|
|workshop|2|7|Two simple arithmetic tasks lead to a combined result requiring both signed and absolute reasoning.|
|revisions|6|8|Two workers propose overlapping changes to the same original. Work continues through combination, withdrawal and a partial restoration. New data tests both withdrawal choices.|
|transfer|4|9|Varying batch sizes and two unrelated tasks separate initial calculations from a later fee computation.|
|recovery|6|8|Changes arrive out of sequence. Some repeat, and a zero-valued change still fills a gap. A new stream tests ordering and deduplication.|
|holdout|2|8|An independent family reserved for a frozen evaluation.|

Use the first four families for development. Do not tune prompts, interfaces or models against holdout attempts. Before a confirmatory study, freeze the configuration and record seeds independently. The source and the local mission record contain private cases. They must stay outside guest access. Running offline correctness tests on the reference implementation does not expose these cases to model agents.

The [completed study](../../examples/holdout/README.md) exposes seeds 443, 907 and 1559. Reserve a fresh task family for future confirmation if you have learned from these results.

## Custom missions

Start with [the runnable example](../../examples/mission.json). It uses plain JSON and includes a small training task followed by a test. The Python interface is independent of the CLI.

```python
import json
from pathlib import Path
from genesis2.objectives import build, validate

study = build("revisions", 7)
custom = validate(json.loads(Path("examples/mission.json").read_text()))
```

- The exact mission fields are version (integer 1), name (a lowercase letter followed by up to 39 lowercase letters, digits or underscores), kit and steps. Use 1–32 steps. Each built-in accepts seeds from 0 through 1,073,741,824 inclusive.
- The kit is empty text or one [machine expression](machine.md) executable on a zeroed world with empty input. Only the equipped control receives its persistent effects. The operator must check that a custom kit has no privileged answers. The validator checks syntax and execution, and cannot establish fairness.
- Every step has role, objective, input, expected and checks. Role is train or test. The objective contains 1–768 printable ASCII characters including at least one non-space character. Each input and expected field is an array of up to 32 signed 32-bit integers. Empty arrays are valid.
- Train uses an empty checks array. Test requires 2–12 objects with exactly input and expected fields. A private input must be unique across the mission and distinct from every public input. At least two private expected vectors per test must differ. Provide a self-contained objective and manually verify that one program can satisfy the cases. Custom missions may use either role alone.
- The operator supplies the reference vectors for custom tasks. The validator cannot determine whether the objective has a unique interpretation or whether the supplied results are correct. Store no secrets in mission data.

## Interpreting results

The host computes built-in answers independently of submitted machine programs. Offline tests solve every family using a second implementation in machine expressions and check the results against each condition. Passing helps establish correctness on those inputs. It does not prove a tool caused the success. Look for actual calls to previously stored instructions, distinguish rewritten bytes from inherited ones and account for the training work. The workshop test demonstrates two unchanged stored functions solving new inputs while a copied public result fails.
