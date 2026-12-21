# Client qualification

The broker starts one client in a new supervised Linux container. It hands the client the public task over stdin. An in-container bridge listens only on IPv4 loopback for a single native inference request. The request must contain the exact task as the final user input. The host receives a hash of the task and a tool count. System text, tools, endpoint, model name, cookies and headers from the client never become provider input. The broker returns one text completion. The client must return identical text, then exit normally. A successful result also needs a clean container exit and verified removal.

This design intentionally standardizes model context for controlled comparisons. In text mode the original CLI handles the task and provider protocol. Its native project navigation, tools and prompt augmentations are outside the experiment. A separate tool session exercises the native tool loop.

|Profile|Linux arm64 CLI|Transport|Output gate|
|---|---|---|---|
|claude|Claude Code 2.1.353|Messages streaming|success with one turn and no permission denials|
|codex|Codex 0.179.0|Responses streaming|one completed assistant message and complete turn|
|opencode|OpenCode 1.19.6|Chat Completions streaming|single text step and stop|

The advertised provider model identifiers only select client protocol behavior. The actual model identity comes from the broker. Ignore synthetic CLI cost fields. Inspect the broker record for the measured usage. A pinned image ID establishes which build was selected. Audit any third-party image before trusting the identity of the client inside.

## Adapting another harness

Supply an approved Linux arm64 image based on the same Python runtime. The profile describes only the executable inside this image. No host executable, credentials, shell snippets, external URLs, global settings, persistent caches or extra volumes are accepted. Package any argument translation in your own in-image executable. Include no secrets or user content. Test the profile before using it for data.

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
