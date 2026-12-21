# Read an experiment offline

Use the same command for a world, a persistent project or a supervised tool session. Choose a fresh destination. The first example displays a saved program and its author. The second shows control experiments and an unsuccessful attempt.

```sh
python3 -m genesis2 report examples/handoff/explicit-codex.jsonl handoff.html --parent examples/native/creation-claude.jsonl
python3 -m genesis2 report examples/projects/invoice-claude.jsonl invoice.html
```

Open the resulting HTML directly in a browser. The viewer includes its own code and data. It makes no remote requests and needs no server. It never executes the submitted machine programs. Use the [offline caller](projects.md) to run a saved program on new inputs.

## Follow a decision

Select an action by serial number. The left list filters conditions within this page. The arrows step through that selection. The assignment includes the public request, expected output when visible, generation, worker when applicable and attempt. A generation starts another pass through the workload. Workers act in order. A failed task can leave useful public work in a [project](projects.md). Open sessions have no automated grade.

Execution trace lists attempted machine calls, inherited execution, customer checks and unsaved writes. The VM call count in the main view covers the submission. External customer requests use separate calls, reflected in their check receipts. A call can be observed without earning reuse credit. A private entry invocation and an embedded helper invocation are counted separately. Program text alone never proves reuse.

The memory map has 32 rows of 128 integer cells. Each row starts at 128 times its zero-based row number. Select an address or use arrow keys on the map. Before and After refer to the selected worker's local state. Written addresses and called source bytes are highlighted for the entire transaction in both views. The cell value and last writer come from the selected boundary. A touched cell can retain the same value, be set to zero, or have a proposed write discarded. A dot in the ASCII preview represents a value outside the printable byte range. Use the numeric readout for individual values.

A temporary project condition can have different before and after snapshots even though the shared world never receives those changes. A disposable mission evaluation can show proposed writes with identical boundary snapshots. Relative to a resumed study, the writer can be a digest and an earlier serial. Use Run details to check the immediate parent, model, settings and full identifiers.

## Scope and limits

Totals and the run details table cover the full journal. The timeline defaults to the first 64 actions in world 1. Select a world and page with `--world`, `--start` and `--limit`. Start is an inclusive journal serial across all worlds. Limit is 1 through 256 actions. Use the next serial displayed on export to make a new page. Reduce the limit if compact data exceeds 8 MiB. No records are silently truncated to meet that bound.

The exporter verifies the entire journal before it creates the output. The page is an unsigned snapshot of that verification. It cannot prove authorship or detect later replacement. Use `verify` on the original file for a fresh check. A parent is unconfirmed unless you provide its matching file. Supply the immediate parent and repeat for earlier links as needed. Keep the report private. It includes objectives, programs, visible state and memory authors. Private oracle vectors and hidden training targets are omitted, though operator-provided public data could include sensitive values. Only open reports you generated or otherwise trust.

The older expression-table benchmark has a different record format. Use its verification and inspection commands instead.
