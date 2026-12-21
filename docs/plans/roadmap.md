# Experiment programme

The implementation boundary is the five-family local experiment in the [build contract](build.md). The following studies require new evidence before scaling. They are research proposals.

## 1 · Does inherited state pay for itself

Freeze model digest, runner revision, prompts, costs and seeds before a confirmatory run. Use independent worlds without selection. Reserve fresh task families for confirmation. Compare paired pass rates within each world and count the first generation where cumulative training plus inherited inference becomes cheaper than solving equivalent tasks from scratch at equal accuracy. Retain failures and timeouts separately. Use bootstrap intervals over independent worlds, with whole generations kept together. If trajectories are identical, report effective diversity and vary curricula before interpreting intervals.

Pilot target is 10 worlds × 5 generations × 4 tasks × 2 attempts, at most 400 calls. Extrapolate runtime and token consumption from the saved pilot before allocating more. A 100-world, 20-generation design with one worker can require 16,000 calls. Split into independently seeded batches of at most 50 worlds and never combine selection across batches. Limit per-run budgets to explicit forecasts.

## 2 · Which tools matter

Identify a function invoked in a passing held-out task. Make disposable worlds with its transitive dependents removed, with a size-matched unrelated removal, and with the original state. Rerun with matched seeds. Score recovery time, repair attempts and successful transfer to different problem families. A bank-level difference alone cannot isolate a function's effect. Preserve unsuccessful inventions too. Add a separate selection experiment with random rematching and a no-selection control once trajectories vary.

## 3 · Let organization emerge

Move from expression bindings to directly addressed bounded memory and a metered instruction set. Preserve the original protocol as a control for syntax bias. Offer no built-in snapshots, filenames, merging, retrieval, package registry or message format. Give agents separate contexts and shared writable regions with deterministic interleaving. Inject interruptions, simultaneous changes, disappearing workers and conflicting requirements. External evaluators check resulting behavior and record lost work, corruption, time to recover and coordination cost. Keep grader snapshots invisible. Require deterministic replay, cross-world isolation and failure containment before increasing memory.

## 4 · Test the Git hypothesis

Use generated projects with behavioral tests and independently specified edits. Require two compatible edits to survive, an incompatible change to be resolved against the external contract, a rejected feature to be removed and earlier behavior restored. Agents decide how to represent work. Compare a bare machine, an inherited machine, and a conventional environment with Git in an independently isolated disposable guest. Equalize task information, model, wall clock, context and output budget. Account separately for human setup, agent bootstrapping and machine operations. Blind scoring to representation. Repeat on unfamiliar projects and publish failed traces alongside successes only after privacy and rights review. A positive numeric pilot alone cannot justify a Git claim.

## Research basis

[Voyager](https://arxiv.org/abs/2305.16291) motivates executable reuse. [Large Language Models as Tool Makers](https://arxiv.org/abs/2305.17126) motivates amortized creation cost. [SWE-agent](https://arxiv.org/abs/2405.15793) motivates interface controls. [AI Agents That Matter](https://arxiv.org/abs/2407.01502) motivates held-out evaluation and cost accounting. The implementation uses the [Ollama chat contract](https://docs.ollama.com/api/chat) and [Python AST syntax](https://docs.python.org/3/library/ast.html).
