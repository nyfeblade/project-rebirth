# Bring a local coding client

A compatible harness can run without a host plugin. The `pack` command takes a [portable profile](clients.md), a small launcher and optionally a Linux arm64 executable. Review the source, origin and contents of each file before building. They must contain no secrets. The resulting local image runs under the [same guest policy](operations.md) as Claude Code.

## Choose an integration

|Starting point|Path|
|---|---|
|Claude Code, Codex, OpenCode, Pi|Use `setup` with the bundled profiles.|
|A compatible command-line client with a standalone binary or Python launcher|Use `pack` to build and qualify its image from local files.|
|A compatible application requiring other runtime dependencies|Prepare and review a complete image separately. Use `register PROFILE IMAGE LOCK` with its immutable image ID and then `qualify LOCK --tools`.|
|An external client that can speak MCP but cannot use the broker|Use the [external world](tools.md) for exploration. The application keeps its normal access to the host. This is outside supervised mode.|

A harness must accept brokered requests and return exact replies or tool observations. Remote sign-in, extra service calls or native access to a project are incompatible with this experiment. A portable adapter verifies the conversation. The operator is responsible for the identity of the application behind it.

## Try the reference client

Use Python 3.11+ in the project directory. A dry run computes the plan entirely offline. It shows the validated profile, base image, exact build instructions, executable targets, sizes, file digests and overall pin. It creates no lock. The [reference code](../../examples/adapters/stdio/client.py) is a small transport example, with no coding model or additional tools.

```sh
python3 -m genesis2 pack examples/adapters/stdio/profile.json examples/adapters/stdio/client.py demo.lock --dry-run
```

After reviewing the two files and the plan, compare its pin with the value below. This exact build requires the pinned Python base already on the local Docker engine. The [normal client setup](operations.md#first-use) also obtains that base. Choose a fresh lock path in a trusted directory that supports hard links.

```sh
python3 -m genesis2 pack examples/adapters/stdio/profile.json examples/adapters/stdio/client.py demo.lock --pin 82424f7ba9e513039345dcd66ba4eac4d9936361e6f02268533438ec6256087e
python3 -m genesis2 doctor demo.lock
```

The build uses a private copy containing only the selected bytes and generated Dockerfile. Fixed filenames and COPY instructions exclude surrounding files and build scripts. The package command requests no pull, disables networking for build steps and launches no model. Docker and its build cache are trusted local infrastructure. Images and cached bytes can remain on the machine after an unsuccessful qualification.

The launcher checks the guest, tests the text exchange and, for a version 2 profile, runs the complete [scripted tool suite](clients.md#test-a-new-client). Only then does it publish a private lock with a full immutable Docker image ID. Keep the JSON build result for the package plan and image correspondence. A package pin identifies approved inputs. It provides no signature, executable audit or guarantee that two engines will produce identical image IDs.

## Supply a binary

Start from the [Messages launcher](../../examples/adapters/messages/client.py) and [profile](../../examples/adapters/messages/profile.json) for an example of translating an HTTP client's options and output. The bundled launcher expects /usr/local/bin/claude in its own demonstration image. With `pack`, use /opt/harness for your separate executable. Configure only the assigned loopback endpoint, synthetic model name and single authorized tool. The [portable wire guide](clients.md#portable-multi-step-sessions) covers stdio, Messages, Chat Completions and Responses. Use a fixed argv and pass input over stdin.

```sh
python3 -m genesis2 --json pack profile.json wrapper.py client.lock --binary linux-arm64-client --dry-run
python3 -m genesis2 pack profile.json wrapper.py client.lock --binary linux-arm64-client --pin REVIEWED_HEX
python3 -m genesis2 qualify client.lock --tools --live
```

Replace REVIEWED_HEX with the reviewed 64 lowercase hex digits. The final command makes three local inference requests. Skip it to work without a model. A version 1 custom profile supports text only. Omit `--tools` for that profile.

* The profile must select /opt/client, a regular file with an executable format such as a Python launcher beginning with `#!/usr/local/bin/python3 -I`. Its size limit is 2 MiB. The optional /opt/harness file has a 400 MiB limit. Use a standalone binary compatible with the pinned Linux arm64 Python base. No other packages are installed.
* File permissions on the original do not need to be executable. Genesis uses fixed 0755 permissions in the image. Final symlinks, pipes, empty executables and oversized sources are rejected. Keep input files stable. Profile JSON is canonicalized. Changing either executable, the validated settings or recipe invalidates the pin.
* Use `--json` before `pack` for automation. Never approve an unknown package by feeding an unreviewed dry run directly to the build. Select trusted local files and inspect the actual bytes.
* A failed text check means the harness could not reproduce the expected single answer. A failure on the directed test can mean a wrapper expects a fixed turn count. Check early completion and observation handling. Retain the isolation settings.

## More client examples

The [Responses and Chat Completions launchers](../../examples/adapters/http/README.md) run Codex and OpenCode through the portable profile contract. The example covers CLI flags, tool registration, checking event sequences, early completion and approved package pins. Each uses one separately supplied Linux binary. They provide additional ways to exercise the same clients.
