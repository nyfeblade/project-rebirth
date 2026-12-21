# World lifecycle and evidence

Each trial starts with one or more independent 4,096-cell worlds. Values and code remain ordinary integers. Agents get a compact display of occupied memory, their current task, its inputs and the machine reference. They cannot call an operating system, access a container's local files or see the judge. The observer owns snapshots and costs. Nothing in the guest language reads experiment logs, allocates names for the agent or offers a history service.

## Roles

- **Training** hides the target. The grader checks the emitted vector. A correct result commits all touched cells and their writer identities together. Otherwise the entire proposal is discarded. Retry feedback includes a bounded description of the prior failure, emitted vector and previous proposal. A new worker receives no prior conversation.
- **Evaluation** presents a public example and asks for general behavior. A passing public proposal locks immediately. The same program is executed on a new disposable copy of its starting state for each private input. There are no post-grading retries and no persistent evaluation writes. The next training step sees the surviving training state. 
- **Open work** is ungraded. VM-valid transactions commit even when the agent does nothing useful. Treat output as evidence to inspect, never as an automatic pass.

Each generation traverses all steps in order. Each training or open step has one turn per configured worker, each with a fresh model context. A turn can have multiple attempts after failures. Every evaluation step gets three turns, one per arm. The inherited arm receives the current world. Empty receives only zeros. Equipped receives an operator-built calibration kit on an otherwise zeroed world. Execution order rotates. Arms use the same seed and task at the same attempt index. Different worlds can produce identical trajectories, especially at temperature zero. Report sample counts separately from any claims of independent evidence.

## Measuring use

Usage means the machine actually executed stored code. An untouched inherited call requires every byte of the body and its terminating cell to be unwritten since the start of the transaction up to that invocation. Same-value writes still change provenance. Mixed code and same-turn generated code remain observable in the trace. Inherited calls are grouped by address and exact byte digest. The first writer in sorted order, number of distinct writers and a digest of all sorted writers summarize provenance without repeating large lists. Reconstruct the list from the pre-transaction cells and writers at the recorded address through the terminating zero. They cannot establish novelty, usefulness or causal effect.

The public call trace includes failed calls. Public reuse and private reuse are separate. Credit requires success of the whole scored proposal, including all private inputs. A failed private attempt records its total calls, prior-code calls and fuel, without credit. Private digests bind the full deterministic receipts. The private cases are in the local journal for offline regrading and must never be sent to the model. Count cost on failures too. Baseline tools in the equipped arm came from the operator.

## Branches

A branch starts from the verified ending of one world or a selected committed transaction. Verification must consume the entire source journal even for an early snapshot. Evaluation and aborted attempts cannot be restoration points. A fresh destination retains the parent digest, selected world index, optional serial and initial cells. Imported writers are namespaced by the digest of the originating segment. Repeated forks preserve those names.

Offline replay regenerates the prompt for every answer, checks its recorded identity and budget, executes all programs, grades private inputs, recreates world digests and verifies each chained event. A copied child alone can verify its internal transitions. An independent replay of its immediate parent is needed to confirm the imported checkpoint. Local evidence is unsigned. A party able to replace an entire record coherently could invent a different run.
