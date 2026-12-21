# Client qualification

The broker starts one client in a new supervised Linux container. It hands the client the public task over stdin. An in-container bridge listens only on IPv4 loopback for a single native inference request. The request must contain the exact task as the final user input. The host receives a hash of the task and a tool count. System text, tools, endpoint, model name, cookies and headers from the client never become provider input. The broker returns one text completion. The client must return identical text, then exit normally. A successful result also needs a clean container exit and verified removal.

This design intentionally standardizes model context for controlled comparisons. In text mode the original CLI handles the task and provider protocol. Its native project navigation, tools and prompt augmentations are outside the experiment. A separate tool session exercises the native tool loop.

|Profile|Linux arm64 CLI|Transport|Output gate|
|---|---|---|---|
|claude|Claude Code 2.1.353|Messages streaming|success with one turn and no permission denials|
|codex|Codex 0.179.0|Responses streaming|one completed assistant message and complete turn|
|opencode|OpenCode 1.19.6|Chat Completions streaming|single text step and stop|

The advertised provider model identifiers only select client protocol behavior. The actual model identity comes from the broker. Ignore synthetic CLI cost fields. Inspect the broker record for the measured usage. A pinned image ID establishes which build was selected. Audit any third-party image before trusting the identity of the client inside.

## Test a new client

```sh
python3 -m genesis2 qualify client.lock --tools
python3 -m genesis2 --json qualify client.lock --tools --live
```

Plain qualification and registration check one scripted text round trip. Add `--tools` for three more disposable guests. The fixed test sends ten 4096-byte programs and checks 256 outputs per turn. The directed and free-order tests each store code, interrupt a destructive edit with a fault, then invoke the original program twice on different inputs. Each must finish after four of ten actions. The free-order test selects tasks 2, 1, 1, 2. A failure stops qualification. A legacy text-only profile cannot request this check. A wrapper that handles only fixed sessions may pass plain qualification and fail the directed test. Support early acknowledgments before using such a wrapper for dynamic queues.

All four scripted checks run without inference. Add `--live` to include one real text decision and two live tool decisions after those checks. With `--live` alone there is just one real text decision. Inspect `live.objective_passed` and `live_tools.matches` in the combined JSON report. A model can send a valid transaction yet fail to emit the right value. Only committed outputs count. The live tool session runs through the regular journal and replay code in a temporary directory. Qualification reports are diagnostics. Use `tools` to retain a study journal. All tests verify the controlled transport. For custom images the operator must establish which executable handles it.

## Pi through the portable contract

Pi 1.10.0 runs in the supervised guest using its print mode, the [portable profile](../../examples/adapters/pi/profile.json) and a small [launcher](../../examples/adapters/pi/client.py). It uses the same Messages exchange available to any compatible client. No new host dispatch type or tool permission is required.

```sh
python3 -m genesis2 setup pi pi.lock
python3 -m genesis2 qualify pi.lock --tools --live
python3 -m qa.tools pi.lock
python3 -m genesis2 tools pi.lock continuation.jsonl --source examples/native/creation-claude.jsonl --at 1 --queue examples/execute-queue.json
python3 -m genesis2 verify continuation.jsonl --parent examples/native/creation-claude.jsonl
```

The approved image includes Node 24.14.0 and only the Pi distribution bundle and package metadata it needs. For cached setup supply both `node-linux-arm64-24.14.0.tgz` and `pi-coding-agent-1.10.0.tgz` alongside an already available pinned base image. Only setup downloads packages. The guest gets a temporary agent directory and a synthetic model configuration. Text runs disable all tools. For supervised tool sessions the launcher enables just the built-in MCP extension and declares only the direct Genesis tool. A useful diagnostic from the prototype was that a final text reply could arrive even when the extension failed to load. The contract also requires the correct calls and returned observations.

In the disposable agent directory, the launcher disables [Pi automatic compaction](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/compaction.md). The checked conversation needs every action and receipt. The broker accepts no separate summarization requests. Earlier local Pi images could close before a large tenth turn. Rebuild with `setup pi` to a fresh lock if your image predates this change. A new lock selects a new image and leaves existing evidence unchanged.

See upstream [CLI options](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/cli.md), [custom model settings](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/models.md) and [MCP exposure](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/mcp.md). These references track upstream changes. The commands above were tested with the exact pinned package. The dispatch label remains portable-messages-contract-1. Only the checked conversation and image identity are verified by the portable contract.

## Adapting another harness

For a standalone executable, [pack a reviewed adapter](pack.md) directly. For an application with more dependencies, supply an approved Linux arm64 image based on the same Python runtime. The profile describes only the executable inside this image. No host executable, credentials, shell snippets, external URLs, global settings, persistent caches or extra volumes are accepted. Package any argument translation in your own in-image executable. Include no secrets or user content. Test the profile before using it for data.

```json
{"version":1,"name":"labclient","protocol":"chat","argv":["/opt/client"],"output":"text"}
```

Supported HTTP protocols are messages, responses and chat. Their private endpoints are /v1/messages, /v1/responses and /v1/chat/completions. GENESIS_BASE_URL and GENESIS_MODEL carry the endpoint base and synthetic model. The base includes /v1 for responses and chat. Alternatively append the literal two-element argument pair `"--base","{endpoint}"` optionally followed by `"--model","{model}"` to argv. The bridge supplies the values. The client must accept stdin and return one plain completion with at most a single final newline, or a single JSON record with only a text string if output is json. It must request one bounded JSON body with Content-Length. Use uncompressed HTTP. A client that requires authentication to a remote service or proprietary transport needs a compatible provider adapter.

For protocol stdio, use a single absolute executable and a newline-delimited exchange. The client receives a task object, requests inference, receives a completion and returns its result. In this JSON-output example the alternating directions start with the bridge.

```jsonl
{"type":"task","text":"Task supplied by broker"}
{"type":"infer","text":"Task supplied by broker"}
{"type":"completion","text":"Answer supplied by broker"}
{"text":"Answer supplied by broker"}
```

The client must flush each request. Extra requests, altered answers and nonzero exits fail qualification. See qa/portable.py for a test adapter and rejection matrix. A portable adapter is operator-supplied code running inside the same isolation policy. It cannot grant the model additional actions.

## Portable multi-step sessions

A version 1 profile is text only. A version 2 profile uses identical executable, image, protocol and output restrictions and adds the required field tool_loop. Specify mcp for HTTP protocols or step for stdio. Versions never upgrade implicitly. The built-in names remain reserved. All profiles run in the same supervision policy. The custom image is an operator trust decision. Keep its executable, settings and dependencies inside the approved image. A closed or remotely authenticated application that cannot send the controlled request or return the receipt cannot qualify.

A complete reference client and profile are in [the stdio example](../../examples/adapters/stdio/client.py). The [Messages example](../../examples/adapters/messages/client.py) packages a separate wrapper around the pinned Claude Code binary. No additions to the host broker are required. The examples require the pinned base already present locally. The Messages build also requires the verified npm archive in a cache directory, as used for offline setup.

```sh
python3 -m qa.adapters stdio local-demo.lock
python3 -m qa.adapters messages wrapped.lock --cache DIRECTORY
python3 -m qa.tools wrapped.lock
python3 -m genesis2 tools wrapped.lock example.jsonl --steps 2 --goal "Emit the first input unchanged." --input '[9]'
```

The first two commands create local images and lock files, perform a real text round trip and check ten scripted transactions. The third repeats the scripted test on an existing image. Only the final command performs live inference. For your own image, supply its immutable ID to `python3 -m genesis2 register PROFILE IMAGE LOCK`, then run the tool qualification above. A successful register checks text only. Inspect the dispatch field in the verified report for the actual transport. Every failure is terminal for that session. Qualification does not grant new host permissions.

### Optional early completion

Portable version 2 wrappers receive `GENESIS_EARLY_ACK=1` only for [self-directed sessions](tools.md). In that mode steps is a maximum. The driver may send the final acknowledgment after any matching observation, even when the client has steps left. For stdio, accept a completion record in place of another action after the first observed result. For HTTP, accept a final text response after returning the previous tool result. The driver checks the exact count at termination. Older wrappers requiring a fixed count can continue to use fixed mode.

Run `python3 -m qa.initiative LOCK` to check a registered client offline. It launches three supervised sessions with scripted decisions. Check for four actions under a ceiling of ten, two actions and an exhausted budget, and four actions under an exact ceiling of four. A fault on the second action should never advance the assignment. No inference runs during this check.

### Portable stdio

Plain text actions use the original handshake. For multi-step mode the driver and client exchange one UTF-8 JSON object per line, beginning with the driver. Below is a single-step example. The client must flush after each output. Genesis supplies the actual result fields, not the wrapper. The client must echo the whole observation exactly before the next action can run.

```jsonl
{"type":"session","steps":1,"text":"Assigned task"}
{"type":"infer","text":"Assigned task"}
{"type":"action","index":1,"program":"(out 7)"}
{"type":"step","index":1,"program":"(out 7)"}
{"type":"result","index":1,"value":{"ok":true,"output":[7],"value":7,"error":"","fuel":2,"memory":"All cells zero."}}
{"type":"observed","index":1,"value":{"ok":true,"output":[7],"value":7,"error":"","fuel":2,"memory":"All cells zero."}}
{"type":"completion","text":"{\"complete\":true}"}
{"text":"{\"complete\":true}"}
```

In fixed mode repeat action through observed exactly steps times with consecutive indices. Each action is a model decision. The completion ends the session and carries a synthetic acknowledgment. The last line uses the JSON output convention. A text-profile client emits just the acknowledgment string, with at most one trailing newline. Each client record including its newline is limited to 65,536 bytes. A stdio adapter can run without an HTTP server or MCP library. It does not prove native MCP dispatch.

### Portable HTTP and MCP

For tool sessions only, the bridge adds GENESIS_MCP_COMMAND, a JSON array of argv strings for the isolated relay, and GENESIS_STEPS. Launch that exact array as a subprocess with its own stdio. Register this single server as genesis. Request streaming output at the assigned GENESIS_BASE_URL and GENESIS_MODEL. The provider paths and matching text contracts are the same as in text mode. Use the pinned Messages, Responses or Chat Completions history shapes in [the tool notes](tools.md) and the conformance tests in test_toolwire.py, test_codex_tools.py and test_open_tools.py. Wrappers translate the client's native format inside the guest. Return only the final text in the profile's text or JSON output format after successful completion.

The model sees the canonical objective and permitted machine state. The guest verifies that the client sends the assigned task, the expected tool declaration, every approved program and each returned observation. Metadata such as the client system prompt never becomes inference context. The host checks each program and receipt independently. Portable adapters do not certify the internal UI, event stream or brand of an arbitrary client. Use the built-in integrations for tested native event validation. Adapters that need unrestricted tools, external services or extra inference calls fail this contract.

### What a portable qualification proves

The portable-*-contract-1 dispatch label certifies the checked HTTP conversation. The example wrapper starts a local MCP process. An operator-provided wrapper could instead post the same approved program directly to the guest bridge and return the same receipt. This gives it no additional model actions. The protocol cannot independently prove that a particular process or MCP server performed those steps. The qa.tools fixture measures transport and rollback with scripted decisions. It cannot identify the software behind a custom profile. Audit the immutable image and wrapper before attributing results to a third-party product. A portable JSON tool wrapper must end with exactly one final record. Trailing blank lines fail that gate.

## Long-session acceptance test

After qualification, check a tool-capable image with the following command. It starts four disposable clients with scripted decisions and needs no model.

```sh
python3 -m qa.pressure pi.lock
```

Two text requests each carry 7,168 bytes, including one with repeated characters that require JSON escaping. The two tool sessions each run ten 4,096-character programs, checking both high-volume output and intermittent faults. Successful fill programs emit 256 signed integers and touch 270 cells. A final replay verifies the session before temporary files are discarded. These tests use synthetic usage figures to exercise accounting fields. They make no claim about how many characters a live model can generate under the 512-token ceiling.

A failure at a later turn can reflect a client rewriting, dropping or summarizing its history. Keep the adapter in a private disposable configuration. Do not relax the tool and receipt checks. Text qualification alone says nothing about this test. Keep the image ID in your records.
