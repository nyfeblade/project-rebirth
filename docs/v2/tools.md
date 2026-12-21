# Two ways to use the step tool

## Supervised native clients

A supervised session starts a fresh approved client. Claude Code has no built-in tools enabled, no session persistence and one temporary MCP server. OpenCode denies every permission except genesis_step. Codex registers one required MCP namespace with step enabled. Its private request still contains local declarations such as view_image. Genesis rejects unexpected declarations and returns only the single approved call. The server lives in the same sealed container. It has no host file mounts and only communicates with the in-container bridge over loopback. The only action the broker authorizes is step, with one string argument named `program`. Claude Code identifies it as `mcp__genesis__step`. Maximum 10 actions, 900 seconds for the container. No client receives a model API key that could access an outside service.

The host assigns an objective and fixed inputs. One real model call per action uses a broker-owned prompt. It includes the current memory view and a bounded summary of the last transaction. The model chooses its own program. A protocol adapter translates the model's JSON to the client’s wire protocol. The client itself dispatches the MCP request. The bridge checks the requested program against the approved one. The host independently checks the program and order before running the transaction. The result must travel through the tool and back in the client's next request before another inference. One synthetic final acknowledgement ends the client. This does not count as another model decision. These runs use the selected local weights. They do not measure Anthropic model behavior or autonomous tool selection among multiple tools.

A failed VM operation returns an error observation and rolls back writes. An invalid model envelope, non-printable program, duplicate dispatch, unsolicited tool or missing acknowledgement aborts the whole session. The journal remains incomplete. Replaying a completed journal checks the entire sequence from an empty world. There is no score. Local records are unsigned and the transport relies on the integrity of the approved client image and the driver. Runtime checks protect the host and constrain the world. A deliberately substituted client cannot be authenticated by a message transcript.

Run `python3 -m qa.tools LOCK` to exercise the maximum ten dispatches with scripted decisions through the actual client executable. This check uses no inference. It intentionally fails one transaction and verifies eight later calls to an earlier stored expression.

## Existing external clients

For an external client, configure a stdio MCP server with the project as working directory and a Python 3.11+ interpreter as the command. Supply the following arguments as separate strings.

```json
["-m","genesis2","mcp","--input","[7,9]","--steps","32"]
```

Only the ephemeral world is isolated here. The external application retains its ordinary privileges, context and other tools. It can ignore this server entirely. Use supervised mode for an isolation experiment. No automatic installation, registry edit, model use or durable storage takes place in the external endpoint.

The server accepts newline-delimited UTF-8 JSON-RPC over stdio. It negotiates one of the declared protocol versions, accepts initialized, ping, tools/list and tools/call, and exposes only step. Requests require distinct integer or string IDs. Every input line consumes one of 2,048 frames, including notifications and invalid lines. A line can contain at most 65,536 bytes including the newline. Overlong or incomplete input closes the session. Default 32 transactions, maximum 256. Each transaction receives the same vector of up to 32 signed integers. The result contains ok, error, output, value, fuel and a capped memory view. EOF discards the world. Two clients in separate processes have separate worlds.

Interoperability was exercised with the [official Python SDK](https://github.com/modelcontextprotocol/python-sdk) 1.30.0 and Claude Code 2.1.353. The SDK negotiated protocol 2025-11-25. Genesis implements a small server subset. See the [MCP lifecycle](https://modelcontextprotocol.io/specification/2025-11-25/basic/lifecycle) and [tool protocol](https://modelcontextprotocol.io/specification/2025-11-25/server/tools).


## Compatibility notes for pinned builds

|Client|Wire action|Extra evidence checked|
|---|---|---|
|Claude Code|Messages tool_use with mcp__genesis__step|Receipt in next user block, matching final turn count and empty denial list|
|Codex|Responses function_call with namespace mcp__genesis and name step|Output text after the timing block and paired started/completed events for each call, including failures|
|OpenCode|Chat Completions tool_calls with genesis_step|Actual tool content, call IDs, step phases, status and truncation flag|

These wire shapes are observations on pinned executable versions. A new version can require a different adapter. Use the [Codex configuration reference](https://developers.openai.com/codex/config-reference/) and [OpenCode MCP guide](https://opencode.ai/docs/mcp-servers/) when investigating client changes. The bundled OpenCode 1.19.6 uses the older direct MCP map. The configuration in this project applies only inside the disposable guest. Never install it over a personal configuration.
