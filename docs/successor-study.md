# Project Rebirth · Can software culture survive its creators?

**Study proposal.** Can a completely new team maintain more of an unfamiliar system because earlier agents were allowed to shape their own working environment? If so, what actually carried the improvement across teams?

The scientific goal is to identify a durable contribution that helps someone else. The engineering goal is to let people inspect and reproduce it. A history of good answers alone cannot resolve either question.

## The experiment people can watch

Start separate teams in identical minimal environments. Each builds and operates a reservation service that has to keep working as requirements change. The first generation handles ordinary bookings. The next inherits old records, an interrupted migration, competing offline updates and a policy reversal. Correct outcomes include honoring existing tickets and reconciling independent changes. The brief specifies behavior and the available machine operations only. It never prescribes tooling, coordination, roles or a storage layout.

After ten changes, freeze the product, customer data, working space and public conversation. Replace every agent and erase conversational context. Fork the checkpoint. Give the successor teams **the same twelve previously unseen change requests** and the same starting product, data, model settings and resource limits. Show both worlds side by side as failures appear and repairs arrive. At the end reveal what each team inherited. Preserve unsuccessful runs in the display.

At a later checkpoint replace the whole team again. To test accumulation, compare the newest working environment with both its first-generation snapshot and an empty one on a common compatible product. An improvement across several replacements would be stronger evidence than a single successful handoff.

## Separate the explanations

| Condition | Product and data | Prior public transcript and action history | Agent-controlled working space |
| --- | --- | --- | --- |
| A · Product only | Same | Empty | Cleared |
| B · History only | Same | Available | Cleared |
| C · Workspace only | Same | Empty | Preserved |
| D · Both | Same | Available | Preserved |

These are controlled interventions on **where information is available**. A workspace may contain notes or copied solutions. A history may contain reconstructable tools. An agent may embed useful machinery in the product. Report these paths. Claim a tool effect only after testing a specific artifact separately.

- Give every arm the same raw ability to read, write and execute isolated bytes, including an empty working area. Keep the production entry point and customer data separate from disposable development state. The product must run with the working area disconnected. Verify the identical product and data on both sides before every fork.
- Remove automatic recent-source summaries and archive access in arms without history. In the history arms provide a fixed-size read-only channel with the same retrieval costs. Clear client sessions and host caches. Inspect the exact payloads. Check that a sentinel in the withheld area is absent from every exposed channel.
- Hold the communication protocol fixed. Count every build, message, timeout and retry. A spectator sees public activity only. Any comparison of messaging policies is a separate experiment.
- Add a familiar toolchain as an external reference under the same customer workload and resource accounting. Include a single-agent baseline before crediting collaboration. Compare models only after the same-model experiment is stable.

## What would convince a skeptic?

1. **Benefit.** The primary contrast is C minus A in the number of new requirements delivered within budget while passing every still-active hidden check. Score at fixed deadlines on the current release. Carry all live records forward. Count a timeout as an unfinished change. Never substitute a better-looking older build after observing hidden scores.
2. **Mechanism.** Record independently observable accesses and executions. For a candidate discovered on development runs, freeze a rule for identifying its boundaries. Remove only that artifact in a matched fork. Restore it in a third fork. Check that the product still works before the first new task. If the artifact cannot be separated, limit the claim to workspace inheritance.
3. **Transfer.** Swap environments across independent teams on compatible product snapshots, then change the successor model. Test a second workload family such as an evolving document engine with old file formats and interrupted edits. Transfers must need no human translation. Include failed transfers.
4. **Cost.** Report correct changes per fixed budget, regressions, lost updates, recovery time, bytes retained, total tokens, guest compute and elapsed time. Include the team's original construction and maintenance cost when asking whether the investment paid off. Report how many future changes were required to break even. Some environments may never do so.

## Freeze before collecting confirmatory data

- Pilot on four independent development histories. Use the pilot to calibrate difficulty, budget, reference implementations and variance. Retire these histories from the final analysis. Test that the grader catches seeded defects including duplicate bookings, stale data, lost concurrent writes and partial migrations. Keep a second independent checker for critical invariants.
- Before opening the held-out sequence, fix the model versions, trial count, practical effect size, stopping rule, cost ceilings and exclusions in a dated manifest. Plan sample size from variation across separately generated histories. Counterbalance execution order across conditions and time blocks. Rotate anonymous arm labels for review.
- The independent unit is the original team history. Within each history pair the same models, specification order, initial product and customer inputs. Average repeated successor runs within that history. Report the paired effects for every history, their mean and a 95% interval resampling whole histories. Show variation across task families. Messages, test cases and branches of the same history are correlated observations.
- Treat history effects, interactions, human-tool comparisons and cross-model transfers as secondary. If C and A tie, examine uncertainty. If B matches D, history may account for most of the observed advantage. If the useful component cannot transfer, state which compatibility constraints failed. Preserve the original outcome even when a later fix works.
- Freeze the evaluation generator and encrypted or privately stored test set outside the agent environment. Release a retired suite, redacted action logs, claim-to-record links, a one-command replay, cost accounting and a failure analysis. Keep another family untouched for an independent replication.

## Why this is worth testing

[Voyager](https://arxiv.org/abs/2305.16291) studies a growing library of executable skills. [SkillCraft](https://arxiv.org/abs/2603.00718) tests composition and reuse of existing operations. [CooperBench](https://arxiv.org/abs/2601.13295) measures coordination failures on shared software. The proposed contribution here is a controlled test of what survives complete team replacement when agents choose the representation of their own working environment. A literature review and independent replication are still needed before making a priority claim.

## The portfolio version

Lead with the reset result and the precise limitation it exposed. Show one fork from a real checkpoint, a successful and a failed transfer, and a clean reproduction by someone outside the project. Keep a contribution log covering experimental design, infrastructure, test construction, judgments and AI assistance. A reviewer should be able to trace one claim to a program, an input, a verdict and a control within a few minutes.
