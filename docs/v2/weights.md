# Selecting a local model

The client and the weights are separate choices. A Claude Code guest can work with the same weights as a Codex guest. All model calls go through the host broker. The guest receives no Ollama credentials, no model catalog and no access to the host loopback interface.

## Start with a known pin

The built-in selections are `qwen3:8b` (default) and `qwen3:4b`. Each requires the corresponding [manifest digest](../../provider.py) on the trusted local service. You can also exercise the operator policy on the same installed model. In a POSIX shell run the following from the project directory with a qualified lock.

```sh
pin=qwen3:8b@sha256:500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41
python3 -m genesis2 run claude.lock local.jsonl --goal "Emit the sum." --input '[2,3]' --model "$pin" --dry-run
python3 -m genesis2 qualify claude.lock --live --model "$pin"
python3 -m genesis2 run claude.lock local.jsonl --goal "Emit the sum." --input '[2,3]' --model "$pin"
python3 -m genesis2 verify local.jsonl
```

Dry run checks the reference syntax and reservation. Live qualification actually contacts the local service. Check the identity objective and resulting program, then test your intended workload. A transport pass says nothing about reasoning quality. A model can produce a syntactically invalid program or misunderstand a goal. Keep failures in the record.

## Approve another local manifest

Use an already installed and independently trusted model. Confirm its complete manifest digest from a source you trust and match it to the local [model list](https://docs.ollama.com/api/tags). Review its template, preset data and behavior using [model details](https://docs.ollama.com/api/show). Treat these as private operator data. Do not paste catalogs, raw descriptions or personal model settings into a guest. Genesis never downloads weights.

Pass `--model name:tag@sha256:<digest>` to qualify with --live, run, resume, tools or benchmark. Replace the angle-bracket placeholder with the 64 lowercase hex digits. The full reference must fit 160 ASCII characters. Use a lowercase name and tag consisting of letters or digits separated by optional single dots, underscores or hyphens. Registry names with slashes, URLs, cloud and remote designators, implicit tags and different digests for built-in names are refused. The explicit form is reported as operator policy, including when used with a built-in name.

The [operator policy](../../genesis2/models.py) requires matching local name and model fields, a positive size, completion capability, GGUF format, a matching family, a template, no preset messages or system text and a recognized metadata shape. It checks both the manifest and description before and after each call. It keeps an in-memory fingerprint of the selected metadata excluding modification dates. Changes during a provider session, unexpected response identities and unrecognized assistant fields stop the run. No model descriptions are written to the journal. Unsupported metadata fails closed. The current policy accepts base models with no named parent, an absent, empty or ggml runner and a context of at least 8192 when specified. Capability lists must include completion and can also include thinking, tools, vision or insert. Only text is used. Each metadata request has a ten-second deadline. An optional cache count must be within the context budget and does not change the reported prompt count. The fixed chat request uses the same schemas, token ceiling, context size and numeric loopback address as built-in runs. A model without compatible structured responses may fail qualification or the native tool loop. No fallback changes the selected model.

**Trust the inference host separately.** A local API can serve [cloud models](https://docs.ollama.com/cloud). Use a trusted local-only server. Ollama documents [disabling cloud functionality](https://docs.ollama.com/faq) with `OLLAMA_NO_CLOUD=1` on the server. Genesis does not change or attest that setting. Metadata checks cannot audit the template, establish that a daemon tells the truth, prevent concurrent reconfiguration or isolate an outside inference service. A template can carry its own instructions. For controlled comparisons use clean templates and avoid changing the daemon or its models during a run.

## Evidence

The full model reference and digest are stored in the journal. The operator selects the model again when resuming. Loaded logs and guest requests cannot select a provider. Verification checks reference integrity offline. It cannot prove that the named weights actually produced a response. Matching requires the same selection form, even when two forms refer to the same manifest. A fully specified pin documents a local operator decision and carries no project endorsement of those weights.

## Built-in identity checks in Genesis 2

Both policies require one matching local tag and its approved digest before and after a request. For built-in pins the local service may omit the tag's model alias, size, details or capabilities. If present these must pass the same checks as operator-selected weights. The completion must name the selected model. The optional digest must match the pin. A built-in reply may omit the message role. A supplied role must be assistant. Unknown metadata, including remote service markers on these records, causes refusal. An invalid response still consumes a request. This policy applies to the supervised launcher. The original standalone experiment retains its legacy provider.
