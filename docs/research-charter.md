# Project Rebirth research charter

What would a computing stack look like if intelligent machines designed it for their own use? Which parts would perform better than the alternatives we already have?

Project Rebirth gives an agent real work, a minimal environment and the freedom to decide how to work. The agent keeps its training. Humans specify outcomes, budgets, safety boundaries and how results will be judged. The design is open. A familiar solution, an unfamiliar one and a decision to build nothing extra are all valid outcomes.

This document is for the experimenters. Keep it, the evaluation criteria for tool discovery and the other agents’ solutions out of model context.

## What would count as evidence?

1. **Creation.** Identify an artifact the agent built to help itself do work. Save the first action and its effect. Separate product functionality from development machinery.
2. **Reuse.** Identify a later action that uses the artifact on another requirement. A read, a similar-looking solution or a comment alone is weak evidence.
3. **Benefit.** Replay matched future work with and without access to the artifact. Preserve the product and all unrelated state. If the artifact cannot be separated, report that limitation. Count the cost of creating and maintaining it.
4. **Transfer.** Give another fresh agent access to the same state and a new customer requirement. Measure what it can accomplish without human explanation.

Report the strongest step supported. Do not reward novelty, number of tools, or resemblance to a human development stack.

## What the first 200 assignments can tell us

[Continuum](continuum.md), [Raw C](raw-c.md) and [Antigravity](antigravity.md) measure independent deliveries on the same task families. They provide a useful baseline. Recent source is included in prompts, so apparent reuse may come from context. The archive preserves previous submissions automatically, reducing the need to invent history management. Native byte reads are not instrumented. Different runtimes, model clients and starting archives make direct causal comparisons unreliable.

## Next experiment proposed for development

Give one agent responsibility for a single product across 100 successive changes. A concrete candidate is a reservation service used by multiple sites, each of which can keep operating while disconnected. Customers care about correct availability, preserving existing bookings and resolving competing requests consistently. Specify observable behavior when sites reconnect. Let the agent choose how to implement it.

Reveal one requirement at a time. Include ordinary changes, unexpected regressions, reversals of earlier decisions, recovery from interrupted work and a handoff to a fresh agent. Keep old customer data and still-valid requirements in the hidden checks. Retire checks when requirements explicitly change. Do not tell the agent which techniques the workload might favor.

Use the same model, inference settings, request sequence, safety boundary and resource budget in each condition. Repeat with multiple seeds.

| Condition | Available at each change |
| --- | --- |
| Product only | Current working product, customer data and contract |
| Persistent workspace | Same product and data plus the agent’s own accumulated workspace |
| Conventional environment | Same product and data plus familiar development utilities and persistent workspace |

Define the product boundary before running. An agent may embed its own utilities in the product. Record this as a limitation of the comparison. Match information about earlier work across conditions and account for any history supplied by the host.

The primary measure is how many changes satisfy every active hidden check under a fixed total budget. Report regressions, recovery time, total tokens, computation, storage, wall time and handoff success separately. Track when any early investment pays for itself. Publish failures alongside wins. Verify a claimed advantage on an unseen sequence.

## Longer horizon

Study program representation, storage, communication between agents, resource management and eventually simulated hardware. Change one constraint at a time. Keep credentials, scoring, resource enforcement, emergency stop and independent evidence outside the agent’s control. Preserve human inspection and recovery even when the internal representation is difficult for people to read.
