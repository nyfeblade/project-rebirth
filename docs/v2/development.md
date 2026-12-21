# Development evidence

## First 36 matched development calls

The local Linux arm64 Claude Code 2.1.353, Codex 0.179.0 and OpenCode 1.19.6 clients each ran 12 fresh isolated sessions against the same pinned Qwen3 8B weights. This test exercises request mediation and how the machine is explained. The three clients all received the same task text for each variant and objective. Twelve observations in each row are repeated development tests with deterministic sampling. The rows are correlated. A protocol name in the client does not identify the model doing inference.

Each proposed program had to produce the correct output vector for all three evaluation inputs. The objectives required adding a pair, adding nonadjacent inputs, or combining selected inputs and a constant. A program returning the right scalar while emitting no output fails. No prompt provided an objective's complete solution. Two variants contained a worked nested output expression.

|Client|Separate syntax examples|Nested input and output|Nested constant and output|Prose only|Total wall seconds|
|---|---:|---:|---:|---:|---:|
|Claude Code|0/3|3/3|3/3|0/3|26.28|
|OpenCode|0/3|3/3|3/3|0/3|46.77|
|Codex|0/3|3/3|3/3|0/3|145.67|

Each client returned 250 generated tokens across 12 calls. Wall time includes starting and removing a new container per attempt. Timing is sensitive to machine load, model warmth, CLI shutdown and ordering. The machine, provider settings and tasks were small and fixed. This is evidence about these particular prompts and this local setup. It cannot rank coding agents, prove independent invention or establish a better form of version control.

Decision. Use one unrelated nested expression in the machine reference. Do not remove failed samples from the record. Separate qualification of transport from objective correctness. Use other workloads for confirmation.
