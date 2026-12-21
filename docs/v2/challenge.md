# Did the tool survive the next edit?

After a run, test the agent’s programs on new requests. The offline `challenge` command reads the whole journal and reproduces its checks before testing any stored code. It starts no client or model and saves no changes to the agent’s world. Keep customer inputs, outputs and logs private.

## Two programs at one address

```sh
python3 -m genesis2 challenge examples/streams/planning/once-first.jsonl examples/challenge/services.json --tool 1:100 --tool 7:100
```

The [planning study](../../examples/streams/README.md#separate-planning-on-the-same-jobs) used address 100 for two jobs in succession. The [test suite](../../examples/challenge/services.json) uses eight new vectors. None appeared in the original stream.

| State after | Products | Reversals | What happened on the other job |
| --- | ---: | ---: | --- |
| Request 1 | 4/4 | 0/4 | The original tool multiplied the first two inputs and ignored the third. |
| Request 7 | 0/4 | 4/4 | Its replacement faulted on two-element vectors. |

Both scored 4/8. They passed disjoint requests. The second tool replaced the first when the job changed. The goals did not ask the agent to maintain both services. The checkpoint comparison is an operator capability outside the agent’s machine. It demonstrates a cost of overwriting code, without showing that the agent built version control.

## Choose tools

Give a world, tool session or stream journal and a suite. Repeat `--tool AT:ENTRY` for up to four distinct selections in the same world. Use a retained transaction serial or `end` for AT and a decimal cell number from 0 to 4095 for ENTRY. For example, `--tool end:0` runs the final code at address zero. Failed, discarded and grading-only transactions cannot supply checkpoints. A valid address with no program produces failed calls. For multi-world experiments select `--world N`, starting at 1.

A run can embed an inherited snapshot. Use `--parent PATH` to verify its immediate parent. Otherwise the summary marks that relationship unconfirmed. Verification checks consistency under the recorded rules. Unsigned logs cannot prove who created them.

## Define a scenario

```json
{
  "version": 1,
  "name": "account",
  "scenarios": [
    {
      "name": "two_changes",
      "steps": [
        {"input": [9], "output": [9]},
        {"input": [-4], "output": [5]}
      ]
    }
  ]
}
```

Choose a lowercase name starting with a letter, followed by lowercase letters, digits or underscores, up to 40 ASCII characters. Scenario names must be unique. Use 1–32 scenarios of 1–32 steps each, at most 128 steps overall, in a file of at most 256 KiB. Each input accepts up to 32 signed 32-bit integers and each expected output up to 256. A correct empty output is allowed, so include later observations if the goal is to verify an edit.

At each step Genesis calls the selected address with the input. The expected vector stays outside the machine. The full output must match in order and length. A fault scores as failed even with an empty expected output. A faulting step rolls back all its edits. Testing continues.

* **Chained** starts each scenario from a fresh copy of the chosen checkpoint. All successful actions within the scenario retain their edits, even if they emitted an incorrect result. A program can replace itself.
* **Reset** restores the checkpoint before every request. The agent’s original code and data remain present. This measures dependence on earlier steps in the test scenario.

Every tool runs both modes, for up to 1,024 disposable VM executions. That costs at most 20,480,000 fuel in addition to replay. A complete scenario must pass every step. The paired counts compare modes on the same requests. Later tools also receive a chained comparison against the first.

Place `--json` before `challenge` for every step, input, expected and actual output, fault, cell write count, net change, interpreter work, and digest of the source actually loaded. Writes count distinct cells touched per execution, including same-value and rolled-back writes. The first writer field names the last writer of the first source byte in the checkpoint. The author count includes writers of the terminating zero. Neither identifies a single author of a composite program. Source identity describes the top-level entry alone. Even identical source may behave differently if other cells differ.

## Read the comparison offline

```sh
python3 -m genesis2 challenge examples/streams/planning/once-first.jsonl examples/challenge/services.json --tool 1:100 --tool 7:100 --html ToolTrials.html
```

Open the new file locally. Each column is a request and each row a checkpoint. Select a column to inspect its input, expected output, actual outputs, errors, costs and entry digests. Use the left and right arrow keys while a column has focus. Home and End select the first and last requests. Switch between Chained and Reset to keep the same selection while changing the state policy. The line beneath the grid always compares chained runs. **Source changed** means the loaded entry digest differs from the checkpoint, including a change to or from unreadable code.

The page embeds the complete evaluation, including customer vectors and provenance. Keep it private. The export uses an exclusive new file with a size limit of 8 MiB. It runs from local storage without fetching resources. Only open reports generated by a trusted copy of Genesis.
