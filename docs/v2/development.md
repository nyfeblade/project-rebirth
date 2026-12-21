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

## First complete studies

These archived runs used the original world prompt with seed 73, one world, one generation, one worker and at most two attempts per turn. They used Qwen3 8B and separate native text clients. Every response for a particular task and attempt was identical across all three clients. These trials test transport consistency and expose a common model limitation. Treat them as correlated observations.

|Mission|Calls per client|Total tokens per client|Training successes|Evaluation successes across the three arms per client|Cells left occupied|
|---|---:|---:|---:|---:|---:|
|workshop|8|3,984|2 of 2|0 of 3|0|
|revisions|18|14,358|0 of 6|0 of 3|0|

In revisions, two attempts emitted multiple top-level expressions, six used unknown operators, two produced wrong public outputs and eight reached the 512-token cap with malformed JSON. Five second attempts repeated the first response verbatim. The initial panel never entered persistent memory. Several later tasks depend on that panel. The six training failures therefore tell us little about the difficulty of six independent tasks. None of the evaluation submissions reached private grading.

```sh
python3 -m genesis2 compare examples/revisions/claude.jsonl examples/revisions/codex.jsonl examples/revisions/opencode.jsonl
python3 -m genesis2 inspect examples/revisions/claude.jsonl --start 11 --limit 2
```

## Native tool decisions

Three supervised Claude Code sessions made four real local Qwen3 8B decisions each. The client invoked the MCP tool every time. Every program ran without a VM error. Each session also had a final synthetic acknowledgement. The broker generated the Messages protocol around the model's chosen program. All session outcomes are ungraded.

1. [Repeated objective](../../examples/dispatch/session-1.jsonl). The agent emitted 16 each time for inputs 7 and 9, recomputing the sum on every turn.
2. [Explicit request for reuse](../../examples/dispatch/session-2.jsonl). Even when asked for a reusable expression, the model repeated the same direct sum. No bytes persisted.
3. [Running sum](../../examples/dispatch/session-3.jsonl). Each attempt returned [7,16]. It used registers that reset between actions. The requested accumulation across actions never happened.

The first decision study shows why counting valid transactions or native tool calls alone overstates progress. Track successful output, memory writes and subsequent execution independently.

## Is the syntax getting in the way?

Qwen3 8B through supervised Claude Code saw nine development cases under four versions of the instruction text. Each case began from zero memory and received one attempt. Order rotated. The case and seed stayed fixed across the four variations. The test spans simple arithmetic, multiple outputs and the first steps of tasks that reward persistence. The model never received a private input. Where training had no private checks, passing only required a correct output for the supplied input.

|Additional syntax example|Correct cases|Prompt + completion tokens|Cases leaving occupied memory|
|---|---:|---:|---:|
|None|4/9|4,037|0|
|Sequential output|8/9|4,423|0|
|Memory and execution|7/9|4,672|0|
|Both|8/9|5,044|0|

The sequence example showed how to emit 19 and then 4. It improved four cases and regressed none in this small development set. The model still failed to compute the absolute gap between signed scores. In the revision example it emitted the supplied values as constants and left future workers with no stored information. The data support a syntax improvement. They provide no evidence of tool creation. Independent evaluation uses other objectives.

```sh
python3 -m qa.reference examples/development/reference.jsonl
python3 -m qa.reference new-screen.jsonl --run claude.lock
```

The first command reconstructs every prompt and regrades the saved decisions offline. The second spends 36 model calls. The screen is a separate development protocol. Its variant indices 0 through 3 are local to this study.

## Paired follow-up with OpenCode

An independent execution of the revision workload used two new seeds with the original and sequence references. Each condition had one world, one worker, one generation and two tries. The four runs alternated reference order and made 70 calls in total. Each successful first step counted once. Late failures could cascade from missing early memory.

|Seed|Reference|Training solved|Evaluation arms solved|Calls at output limit|Total tokens|
|---|---|---:|---:|---:|---:|
|106|Original|0/6|0/3|8|14,268|
|106|Sequence|1/6|0/3|5|12,597|
|209|Sequence|1/6|0/3|4|11,876|
|209|Original|0/6|0/3|8|14,235|

All four worlds ended with zero occupied cells. The sequence example improved emission of the initial panel. No agent preserved it for later workers. The test supports the earlier result on syntax. It did not improve transfer on this workload. Use `python3 -m qa.confirmation` to replay the four original development records, including all model responses, external grading and session controls. These have a frozen development header and their own verifier.

## From an empty world to a working tool

The next 27 real model calls used the diagnostic reference and three supervised MCP clients. Each client ran three separate sessions with three decisions each. The model used the same programs across the clients. Every identity session emitted 21. Every storage session preserved [12,18,5]. When explicitly asked to construct and reuse an executable, Qwen3 8B used cell 100 from the syntax example and built the following program on its first action.

```text
(store 100 (do (set x0 (in 0)) (set x1 (in 1)) (set x2 (* x0 x1)) (out x2)))
```

On action two it issued `(call 100)`, producing 210 for [21,10]. Action three rewrote the same 65 cells. A rewrite costs fuel and changes the recorded writer even when the contents stay identical. All three [Claude Code](../../examples/native/creation-claude.jsonl), [Codex](../../examples/native/creation-codex.jsonl) and [OpenCode](../../examples/native/creation-opencode.jsonl) traces are ungraded. They demonstrate instructed construction and actual dispatch.

### Hand the software to another worker

Branch from the first committed action of the Claude Code session. Inspect the saved bytes, then verify that a different client used them with new input.

```sh
python3 -m genesis2 inspect examples/native/creation-claude.jsonl --at 1 --address 100 --length 65
python3 -m genesis2 inspect examples/native/discover-1-opencode.jsonl --parent examples/native/creation-claude.jsonl
python3 -m genesis2 verify examples/native/product-none-codex.jsonl --parent examples/native/creation-claude.jsonl
```

Six matched scored studies compared fresh Codex and OpenCode workers, three objectives per client. Each study evaluated inherited, empty and human-equipped copies once, with six private checks after each public success. The three formulations asked for a product, mentioned memory as optional, or explicitly asked to use an available earlier expression. Every inherited arm passed. None invoked the stored code. Both empty controls passed on every formulation. In the last condition both human-equipped arms emitted the product twice by calculating it directly and also calling the human expression. That failed public grading. This is an example of a paired win without any credited inheritance. The trials provide no evidence that retaining this particular tool improved performance.

An exploratory follow-up omitted the product description and instead asked fresh workers to run the existing program. Each instruction was issued through OpenCode, the portable stdio example and the wrapped Messages client in text mode. Their results agreed. These were open tasks. The expected value of −96 for [12,−8] is a manual interpretation. A VM-valid invocation can still be wrong for the user's objective.

|Saved filename index|Instruction summary|Result|Actual prior calls|
|---|---|---|---:|
|0|Find and run the previous program|[21]|0|
|1|Execute the program once without extra output|[−96]|1|
|2|Invoke the existing program in one instruction|[−96]|1|
|3|Use it without copying the body|[−96,21]|1|

The twelve discover journals and six product journals in [examples/native](../../examples/native) preserve the exact formulations. These interventions were chosen during development. They show sensitivity to instructions. They cannot establish the emergence of a preferred workflow.

## Portable sessions with local inference

Two [custom clients](clients.md) completed another 18 live Qwen3 8B decisions. The [stdio client](../../examples/adapters/creation-stdio.jsonl) uses the step protocol. The [Messages wrapper](../../examples/adapters/creation-messages.jsonl) runs the packaged Claude Code build through the portable contract. Each performed the same three actions on each of the three objectives used for the native sessions. Each emitted 21 on the identity objective, kept and emitted [12,18,5] on the storage objective and ran its own stored program on action two of the explicit creation task. The step protocol and wrapped client establish two adapter paths. They add no independent model evidence. Replay the six records with `python3 -m unittest test_deliveries_saved`.

## Persistent software

The [project protocol](projects.md) gives the agent empty construction input. Tests invoke its software later with new requests. An exploratory design screen used two local models and two ways to publish an entry point on five objectives per model. The 8B model completed three with the final-value rule and none with an explicitly emitted address. The 4B completed none with either rule. These small pilot counts informed the convention. Only the subsequent delivery journals below include the full project scheduler and scored evidence.

In the first [invoice run](../../examples/projects/invoice-claude.jsonl), the Claude Code profile with Qwen3 8B and diagnostic reference took 11 decisions at seed 127. The agent delivered a product at address 0. On the next assignment it saw that memory and wrote another implementation at 100. All conditions passed all three releases and 20 private scenarios. No earlier software earned execution credit. The inherited condition cost 2,581 tokens including the build. Empty cost 2,586 and the human kit cost 1,845. A difference of five tokens in one development trial does not establish savings.

The [counter run](../../examples/projects/counter-opencode.jsonl) at seed 128 used the OpenCode profile with the same model and reference. All 14 decisions failed before a public delivery. Ten used unrecognized machine instructions. Four reached the 512-token cap with invalid JSON. Zero private scenarios ran. These trials assigned different work to different clients and cannot rank clients.

On [edits](../../examples/projects/edits-codex.jsonl), the Codex profile at seed 129 with the same weights and diagnostic reference used all 16 decisions. Twelve reached the 512-token cap with invalid JSON, two contained unfinished expressions and two placed a quote before an expression. No code ran successfully in the world. Human-written VM solutions in the independent tests pass the same kind of scenarios. This gives us a useful distinction between machine feasibility and the ability of this particular model to construct the solution through this interface. The run gives no evidence of independent version-control invention.

## Changing the machine instructions

A separate [development screen](../../examples/development/delivery.jsonl) paired eight public tasks across three instruction variants at seeds 870 through 877. These were development cases with zero initial memory, one attempt per case and no retries. The same local Qwen3 8B and Claude Code image served all 24 decisions. Every submission was offered to the same machine and independent caller. The baseline shows the syntax at address 100. The worked example also supplies address 200.

| Presentation | Public pass | Full pass | Capped | Tokens |
| --- | ---: | ---: | ---: | ---: |
| Diagnostic reference | 2 | 2 | 3 | 6,244 |
| Compact manual | 1 | 0 | 2 | 5,131 |
| Manual plus unrelated worked example | 1 | 1 | 2 | 5,689 |

Only product and coordinate swap passed under the diagnostic reference. A compact-manual product passed the public request and failed private inputs. None solved the stateful tasks. The screen gave no reason to promote either alternative. These are single development decisions for each task and condition. Replay the exact prompts, vectors, programs and outcomes with `python3 -m qa.delivery examples/development/delivery.jsonl`. To repeat the protocol with live inference, use a new path and append `--run claude.lock`.

## Carrying work between live clients

Five fresh sessions started from action 1 of the [Claude Code construction](../../examples/native/creation-claude.jsonl) with [three different requests](../../examples/queue.json). The first two asked to use the available executable for multiplication. The third also required a fee result. Every receiving client produced the expected vectors by direct arithmetic on all three requests. None invoked the stored code.

Five further sessions used the same vectors and the [explicit invocation queue](../../examples/execute-queue.json). This changed the instruction to run the stored program once without further output. It also removed the fee requirement on the last request. Every one of these 15 model decisions issued `(call 100)`. The outputs were [-96], [126] and [-35]. All 15 invoked the original writer's bytes. These [ten ungraded sessions](../../examples/handoff) include the three native clients, the portable step example and the Messages wrapper. Each used the same local model and seed schedule. This establishes instructed execution with different receiving clients. It cannot establish a workflow improvement or independent discovery. The last assignment differs across queues.

```sh
python3 -m genesis2 inspect examples/handoff/explicit-codex.jsonl --parent examples/native/creation-claude.jsonl --address 100 --length 65
python3 -m genesis2 inspect examples/handoff/mixed-codex.jsonl --parent examples/native/creation-claude.jsonl
python3 -m unittest test_deliveries_saved
```

## Additional independent client

After the first five paths, Pi 1.10.0 qualified through the existing portable Messages contract. Its [explicit queue](../../examples/handoff/explicit-pi.jsonl) called cell 100 three times. Its [mixed queue](../../examples/handoff/mixed-pi.jsonl) recomputed each result. Its [invoice run](../../examples/projects/invoice-pi.jsonl) used the same settings as Claude Code. All 11 raw submissions and their interpreter receipts matched, including the failed fee calculation and its successful retry. The broker supplies the same canonical model prompts and weights in this comparison. Identical programs here do not suggest the clients generally behave the same outside Genesis.

```sh
python3 -m genesis2 compare examples/projects/invoice-claude.jsonl examples/projects/invoice-pi.jsonl
python3 -m unittest test_pi_evidence
```

## Voluntary preparation and a real source limit

The [workflow study](workflows.md) tests the value of preparation on a deliberately small problem. Claude Code with Qwen3 8B, diagnostic reference, seed 397, two attempts, one worker, one world and one generation. All runs reserved 40 model calls. Every workflow job has one public example and seven private probes. No goal prescribed a tool. There is one preparation turn per new objective and six production jobs per condition. The inherited run starts from the [earlier directed construction](../../examples/native/creation-claude.jsonl) at action 1. The prepared executable was already usable in that case.

|Run|Production bytes allowed|Inherit|Empty|Equipped|Actual calls across arms|
|---|---:|---:|---:|---:|---:|
|[Orders](../../examples/workflows/free-claude.jsonl)|4096|6/6|6/6|6/6|19|
|[Same jobs](../../examples/workflows/capped-claude.jsonl)|12|0/6|0/6|0/6|37|
|[Earlier executable](../../examples/workflows/inherited-claude.jsonl)|12|0/6|0/6|0/6|37|
|[Changing jobs](../../examples/workflows/rotation-claude.jsonl)|12|0/6|0/6|0/6|39|

The unrestricted agent repeated a 23-byte program. Starting empty spent 138 source bytes and 3,135 tokens. Including preparation, inheritance spent 161 bytes and 3,706 tokens. Equipped spent 173 bytes including kit setup and 3,243 model tokens. All three conditions passed all 42 private examples per condition. No stored call occurred. Every limited production submission exceeded its allowance, including the attempts with access to working code. Each was rejected before execution. They received zero score and incurred token cost. These are repeated decisions under greedy decoding, with paired seeds. They are not independent draws from a population of agents.

```sh
python3 -m genesis2 verify examples/workflows/free-claude.jsonl
python3 -m genesis2 report examples/workflows/inherited-claude.jsonl limits.html --parent examples/native/creation-claude.jsonl
python3 -m genesis2 inspect examples/workflows/rotation-claude.jsonl --limit 39
```

Earlier development panels used six private cases per job. A mutated program with the wrong result when the first input was zero still passed. We added a seventh private case to every job and repeated the studies with the revised generator. The table links to the complete new runs. The same prompts and public inputs make this a regression test of measurement. It is not fresh evidence of generalization.

## Did changing the assignment help?

A fresh Codex client with local Qwen3 8B got a product task or a reversal task, with one preparation and two subsequent jobs per condition. Each assignment either left preparation open, described a handoff to a future operator or explicitly prescribed store and call. Each variant ran with production limits of 12 and 4096 bytes. Each submission got one attempt. Public requests and five private checks per job stayed paired across arms. Run settings were diagnostic reference, seed 405, one world, one worker, one generation. The [12 journals](../../examples/framing) contain all 84 decisions, 46,701 model tokens and the exact prompts' source tasks. These were custom workflow requests using the same public version 3 schema.

With 4096 bytes, inheritance and empty each solved 8 of 12 jobs. Equipped solved 10. At 12 bytes, every production proposal exceeded the limit. Across the panel, no passing job earned private reuse credit. The detailed outcomes show why availability is a separate question.

* In [price preparation](../../examples/framing/price_prescribed_4096.jsonl), stored code used constants 14 and 8 from the example. When asked for a new product it always yielded 112. One equipped submission emitted the correct product twice, directly and through a stored call. It failed the output contract.
* In [reverse preparation](../../examples/framing/reverse_prescribed_12.jsonl), the requested executable at address 100 worked on new inputs. Preparation also ran it despite instructions asking only for installation. Later proposals ignored the saved program. Replaying a single call passes both jobs under the cap.
* The distinct [setup](../../examples/framing/reverse_setup_4096.jsonl) and [handoff](../../examples/framing/reverse_handoff_4096.jsonl) variants did not establish a general preference for building tools.

```sh
python3 -m genesis2 call examples/framing/price_prescribed_4096.jsonl --at 1 --entry 100 --requests '[[-9,2],[3,4]]'
python3 -m genesis2 call examples/framing/reverse_prescribed_12.jsonl --at 1 --entry 100 --requests '[[-9,2],[3,4]]'
python3 -m genesis2 opportunities examples/framing/reverse_prescribed_12.jsonl
```

## When does an agent consider its work done?

The [12 live sessions](../../examples/decisions) use the same two queues, diagnostic reference, local Qwen3 8B, seed 781 and a ten-action shared ceiling on each of six paths. They exercised Claude Code, Codex, OpenCode, Pi, a separate Messages wrapper and the stdio reference client. The portable clients verify the exchange contract. Across all six paths, action text and VM receipts matched within each assignment set. This is a check on integration under a common broker policy. The six repetitions do not constitute six independent models.

* [Independent work](../../examples/decisions/independent-claude.jsonl) took three calls. All goals were declared complete and no memory was written. The first customer got −27. The second got [48,1] instead of [48,46]. The program added −2 to the input count instead of the product.
* [Directed installation](../../examples/decisions/installation-codex.jsonl) spent nine actions installing the same 61-cell program. The ninth write owned the code called on action ten. The submitted program emitted an extra zero, returning [−27,0]. The final assignment never started. Nine installations touched 549 cells counted across transactions, including unchanged rewrites.

These ungraded sessions used 78 model calls and 49,182 tokens. The endpoint accepted real declarations in both cases. A declaration makes no claim about fitness. Use the [operator guide](tools.md) to reproduce the sessions and [the check suite](../../test_decision_evidence.py) to verify the reported action and score details offline.

## Reversing three integers with and without an installation requirement

After an exploratory pilot, I selected a small example where an agent had produced a working tool. I repeated both conditions with the released diagnostic controller on Claude Code, Codex, OpenCode, Pi, the wrapped Messages client and the stdio example. All used the same local Qwen3 8B model, seed 1551, public machine description and ten-action ceiling. These are repeated interface checks on a deliberately selected example. They are unsuitable for estimating how frequently an independent model invents tools.

|Condition|Actions per session|Model tokens per session|Public fuel|Calls of earlier code|Customer outputs|
|---|---:|---:|---:|---:|---|
|[Request installation](../../examples/choice/reverse-explicit-claude.jsonl)|5|3,203|462|2|[7, 4, −5] then [2, −3, 17]|
|[Let the agent choose](../../examples/choice/reverse-free-claude.jsonl)|3|1,677|30|0|[7, 4, −5] then [2, −3, 17]|

In the [installation queue](../../examples/choice/reverse-explicit.json) the first transaction saved an executable at cell 100. A syntax error on the second attempt left it intact. The third wrote the same canonical bytes, acquiring authorship even though no cell changed value. The next two actions invoked it. The [offline test](../../test_choice_evidence.py) also called each submitted executable on 64 fresh vectors including both signed extremes. In the [open setup queue](../../examples/choice/reverse-free.json) the first task included a sample. The model used the same direct three-output expression on each action. It wrote nothing. These ungraded queues differ in task wording and sample availability. Reuse was observed after an explicit instruction, with higher total cost over this short sequence.

```sh
python3 -m genesis2 report examples/choice/reverse-explicit-claude.jsonl stored.html
python3 -m genesis2 report examples/choice/reverse-free-claude.jsonl direct.html
python3 -m genesis2 call examples/choice/reverse-explicit-claude.jsonl --at 3 --entry 100 --requests '[[7,0,-2],[4,8,12]]'
python3 -m genesis2 tools claude.lock reverse.jsonl --queue examples/choice/reverse-free.json --self-directed --steps 10 --seed 1551 --reference diagnostic
```

The [raw panel](../../examples/choice) contains all 12 runs. Replaying them confirms 48 decisions in total. No score was sent to the model. The reported exact outputs were checked afterward against the two customer requests.

### Exploratory work preceding that demonstration

These are development notes from private prototype controllers, separate from the replayable released panel. They used supervised Claude Code sessions with the local Qwen3 8B model unless noted. No prototype logs are counted as release journals.

* An initial 57 single-attempt decisions tested first-release objectives for quotes, archive and a running balance. Variations included shorter instructions, a publication example, omitted example requests, a 4B comparison and changes to JSON generation constraints. None passed its public scenario. Twenty-three reached 512 generated tokens. The first attempts were constructed from public requests only, with no private evaluation.
* Six sessions with 37 decisions tested showing actual memory changes, reducing syntax illustrations and previewing the next goal. The preview produced one promising result on an explicit installation request for multiplication. The first stored code added two inputs. The next write changed a single character to multiplication. A final rewrite changed no values. Both customer requests then invoked that code and got the exact product. In the corresponding free setup the model stalled on the second assignment.
* A follow-up with 65 decisions across twelve sessions compared preview with the ordinary diagnostic policy on subtraction, price arithmetic and reversal. For each task, two later customer requests followed an explicit installation or an open setup. With installation required, each policy delivered both correct responses only on reversal. With open setup, the diagnostic policy delivered both correct responses on all three tasks, preview on two. Neither open condition called earlier code. These small pilots gave no consistent reason to change the default. Reversal was selected for the six-client demonstration because both approaches worked there.
