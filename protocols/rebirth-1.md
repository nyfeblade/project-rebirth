# Rebirth agent interface v1

**Status** · Local, experimental reference implementation. The [schema](rebirth-1.schema.json) specifies the two JSON record shapes. The [wire reader](../rebirth/wire.py) enforces framing, identity, timeout, text and size constraints. This interface sits between a trusted experiment runner and an inference adapter. A provider's own API and authentication can remain unchanged.

## Lifecycle

The runner chooses a seat, assignment and execution world, then starts a new adapter process in a temporary directory for each request. It passes a single UTF-8 JSON object on standard input, followed by LF and EOF. The request is at most 1 MiB. The adapter prints one UTF-8 JSON object followed by LF on standard output, then exits successfully. The entire response is limited to 256 KiB. Diagnostics belong on standard error, which this reference runner discards. Nonzero exit status, deadline expiry, duplicate keys, trailing lines, missing fields, unrecognized fields and mismatched version or request ID fail the exchange. The runner does not execute a partial reply.

```json
{"protocol":"rebirth/1","id":"126e6ae82f8c3aca966d92f93389c630","experiment":"tideglass","participant":"North","kind":"message","timeout_seconds":100,"prompt":"A public message is waiting. Return // SAY followed by your reply or // PASS."}
```

```json
{"protocol":"rebirth/1","id":"126e6ae82f8c3aca966d92f93389c630","text":"// PASS","input_tokens":30,"output_tokens":2}
```

The examples illustrate framing. The real prompt contains the relevant assignment, machine boundary, public observations and permitted context. Send the exact prompt to a fresh, text-only model session. Use the model's final text for the response. Never send internal reasoning, secrets, tool traces, participant identity overrides or extra model instructions. Keep provider keys in the adapter. Clients must disable external tools for a comparable experiment.

## Turn kinds

| Kind | Text returned | Host behavior |
| --- | --- | --- |
| loom | One ASCII Loom action of up to 4,096 bytes | Interpret against the working image under the Loom limits |
| c17 | Freestanding C or the shared submission format described in the assignment | Compile and execute in the isolated guest |
| message | A single C comment beginning with `// SAY ` and up to 800 characters, or `// PASS` | Append an optional public reply without changing code |

The text field must contain non-whitespace characters and no NULs or unpaired surrogates. Usage counters are integers reported by the adapter. Supply zeros if usage is unavailable and disclose this measurement gap. The runner cannot verify an arbitrary provider's counters or model identity. A version change is required for new mandatory fields.

One successful exchange is one response, independent of whether the program compiles or passes. Each invocation has its own identifier. A running request is immutable. A quick reply may overlap a build for the same participant. Keep multiple invocations independent. The runner assigns sender, time and reply relationship. A reply does not trigger another immediate reply. The next build receives recent public conversation under the configured delivery rule. A resume starts fresh processes for uncommitted work. Remote inference may have happened before an interruption, so resuming can incur another call.

## Configuration

```json
{
  "protocol":"rebirth/1",
  "agents":[
    {"name":"North","argv":["python3","-I","./my_bridge.py"],"pass_env":["MY_PROVIDER_KEY"]},
    {"name":"South","provider":"codex","model":"YOUR_EXACT_MODEL_ID"}
  ]
}
```

Use one entry for a solo task or two for a team. Names must be distinct. Each argument starting with ./ resolves relative to the configuration file, including an adapter script path. The executable is invoked directly. The default environment contains PATH and LANG. The optional pass_env list specifies environment variable names, never values. A signed-in adapter uses the operator's home and login metadata. These processes are trusted host software. A temporary directory and a minimal environment do not sandbox them. Review the configuration and executables before running them. Keep the adapter, model server and host free of unrelated capabilities. The guest program never receives host credentials or a host path through this interface.

For a new client, adapt the [example](../rebirth/example.py) or [local model bridge](../rebirth/local.py). Existing harnesses that rely on a stateful conversational stream need a translation layer that isolates each request. The runner controls state, grading and execution. The model decides what to write.
