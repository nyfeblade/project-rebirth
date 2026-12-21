# Replay the evidence bundle

From the top level of a trusted copy, run the following with Python 3.11 or later.

```sh
python3 -m qa.inventory
python3 -m qa.inventory --json
```

Both commands replay the supplied journals offline, including earlier Genesis formats and historical development studies. No model, Docker engine or network is needed. The JSON view enumerates each file. An error stops the check before it prints a successful inventory.

* **Verified** includes completed logs and series indexes. Each series rechecks its session sequence. Individual files are counted once. A passing replay checks consistency of the recorded run. A program that failed its task can have a valid record.
* **Parent links** count immediate links inside completed sessions. Every referenced parent must be in the bundle and match the inherited snapshot. Every parent also goes through its own replay.
* **Expected rejections** are two pinned incomplete retention runs. Their bytes must match the known failure fixtures and the verifier must still reject each file.
* **Client totals** include supervised benchmarks, worlds, projects, workflows, streams and tool sessions. They exclude historical reference studies with separate formats, original Genesis logs, failure fixtures and series indexes. Calls include planning and retry decisions. Each active tool-loop decision counts separately even when several decisions shared a guest. Client names can refer to wrappers around the same real client and the same local model.
* **Same driver** counts files whose recorded guest source digest matches this copy of Genesis. Earlier versions of the driver have different digests. This check says nothing about whether the recorded host binary, machine or model actually ran.

For comparison to an independent copy, save the inventory SHA-256 through a trusted channel and supply that value as `--expect HEX`. The digest covers the sorted compact JSON mapping from relative path beneath `examples` to full file SHA-256, with UTF-8 encoding and no trailing newline. A journal's own terminal chain digest is a different value. The inventory covers files ending in `.jsonl` or `.aborted` only. It does not cover the code, documentation or separate answer sheets. Run the tests for the independently graded studies.

This is a release check for the bundled example directory. Use a stable local copy with no concurrent writers. The command refuses symlinks, hard-linked journals, duplicate journal contents and changes detected across two passes. It allows at most 2,048 journals, 8 MiB per file and 128 MiB total. Keep personal runs elsewhere. Without an expected digest the command cannot detect every missing or substituted file. A modified copy of the program could misreport its own results. All supplied records are unsigned.
