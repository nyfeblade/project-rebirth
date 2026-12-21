# Watch Claude Code work in Genesis

The Opus trial starts with a small language and 65,536 zero bytes. Workers can write data, store source as bytes, call it later and leave their workspace to another worker. The model decides whether to build a tool at all. The host assigns problems, rotates workers and checks answers.

## Watch the recorded sessions

Open [OpusHistory.html](../../../OpusHistory.html) and press **Play**. Choose 0.5× to read each action. The timeline advances by decision. It shows submitted code and observed results. It does not display private model reasoning. Job 1 installed a 239-byte price service at address 1000. Jobs 2 through 9 invoked it unchanged. Click job 6 to inspect the merge. Click job 9 to see the original and merged prices returned together.

| Job | Customer request | Result |
| --- | --- | --- |
| 1 | Approve 125 as edition 51 | 125 |
| 2 | Create 12 from 51 with an increase of 18 | 143 |
| 3 | Create 66 from 51 with a decrease of 1 | 124 |
| 4 and 5 | Recall 51, then 66 and 12 | 125, then 124 and 143 |
| 6 | Combine the two changes into 93, counting the base once | 142 |
| 7 through 9 | Recall 93, the branches and the original alongside 93 | 142, then 143 and 124, then 125 and 142 |

Opus answered 9/9 public requests and 18/18 variations. The first proposal saved a program and invoked it. A fresh client and inference conversation handled every subsequent request. The eight later submissions were all `call(1000)`. Every later public match disappeared on rerunning the identical submission with empty memory. All nine actions still required model inference.

The host specified the price operations, input format, bounds and desired outcomes. It provided the language reference without its worked storage example. Opus chose to store the executable, chose its address and used each approval ID as a byte address. The customer promises unique identifiers from 1 through 99 and prices from 1 through 220. Those constraints make the design practical. It stores final values and relies on the caller for merge ancestry. It has no access controls or persistent graph.

[OpusProgram.loom](../../../OpusProgram.loom) is the exact saved body. A separate post-run exercise copied only that body into blank memory for each of 20 fresh histories. All 3,960 requests passed, including reads of all 99 prices in each history. This checks the program using new input data. No model saw these requests.

## Compare the conditions

[OpusRun.html](../../../OpusRun.html) covers a different experiment. The same synthetic workloads appeared in the same order with a rotating first condition. Each condition received three jobs each on running balances, running maxima, branching approvals and three-way document merges. One attempt per job. Each public match enabled four private input variations on copies of the pre-action state.

| Condition | Public jobs passing all checks | Extra checks passed / executed | Tokens | CLI estimate in USD |
| --- | ---: | ---: | ---: | ---: |
| A · persistent bytes plus named scripts and Git | 12/12 | 48/48 | 21,399 | 0.183264 |
| B · persistent bytes | 9/12 | 36/36 | 19,340 | 0.163871 |
| C · bytes reset before each job | 10/12 | 40/40 | 19,103 | 0.170512 |

All five misses were invalid response envelopes. No code ran on those turns. Their rows carry `!invalid-response` instead of raw untrusted text. All other answers were computed inline. No arm saved a script, committed to Git or retained bytes. The history trial used condition B only and a different task, with a second attempt available but unused. It used 17,893 tokens and an estimated $0.162884. These are exploratory observations on one seed. Differences in prompt length, task design, response formatting and cache behavior limit comparisons. There is no measured advantage for Git or for removing it.

## Verify locally

Use Python 3.11 or later from the GenesisLive directory. Keep the two journals one directory above. Neither Docker nor inference is involved. A uses trusted /usr/bin/git to initialize a private temporary bare repository. The other conditions need only Python.

```sh
python3 -m genesis2.lab verify ../OpusHistory.jsonl
python3 -m genesis2.lab verify ../OpusRun.jsonl
python3 -m qa.opus_history ../OpusHistory.jsonl
python3 -m genesis2.lab run control.jsonl --mode fixture --watch
```

Choose unused output names. Add `--html new.html` to verify to render an offline report. Fixture runs use explicitly scripted solutions. They test the observer and evaluator. They do not involve a model. Replay checks the linked record, task hashes, code, receipts, costs, counters and completion. Unsigned local journals cannot authenticate the original execution. Playback pages additionally derive changed bytes and show stored source for simple direct numeric calls. File operations changing bytes disable that optional reconstruction for their arm. The journal remains authoritative.

## Run Opus with Claude Code

Supervised execution was tested on Apple silicon with a local Linux arm64 Docker daemon. The original [setup guide](operations.md#first-use) describes approved images. On this machine the supplied local lock is beside GenesisLive. On another compatible installation use `python3 -m genesis2 setup claude ../ClaudeCode.lock` once with an unused lock name, then qualify it. Setup fetches pinned packages and creates an image. The lock contains a local image identity and a launcher, never login credentials.

```sh
python3 -m genesis2 qualify ../ClaudeCode.lock --tools
python3 -m genesis2.lab run trial.jsonl --mode subscription --lock ../ClaudeCode.lock --arms B --history --jobs 9 --tries 2 --budget 0.40 --dry-run
```

A dry run checks the plan only. The next commands send synthetic prompts to Anthropic and consume account usage. Use the trusted signed-in Claude Code installation with Opus 5.5 access. The first repeats the linked trial. The second repeats the three conditions.

```sh
python3 -m genesis2.lab run trial.jsonl --mode subscription --lock ../ClaudeCode.lock --arms B --history --jobs 9 --tries 2 --budget 0.40 --online --open
python3 -m genesis2.lab run comparison.jsonl --mode subscription --lock ../ClaudeCode.lock --jobs 12 --budget 1.15 --online --open
```

For direct Messages API use, change the mode to `opus`, supply a host-only ANTHROPIC_API_KEY and choose a suitable budget. See [API spending and transport](opus.md). This path has mocked coverage. Both recorded trials used the signed-in CLI. For local-only inference select `--mode local`, omit both online and budget switches and use the [pinned Qwen3 8B service](weights.md). The same supervised transport accepts other qualified native tool profiles.

### What runs where

* The trusted broker presents the assigned objective, reference, input, a bounded memory preview and any same-job feedback. The native coding client is launched inside a fresh supervised container. It has no host directories, login, normal tool set or external network route. It must request the assigned task, dispatch the authorized MCP action, echo the observation and satisfy termination and removal checks. Large escaped programs travel by digest. The broker resolves them against the pending proposal.
* Subscription mode also uses a **separate trusted Claude Code process on the host** for inference. It uses the signed-in account, a temporary working directory, safe mode, one turn, a fixed system prompt, disabled built-in tools and strict MCP settings. It has host privileges and network access. Trust the binary, managed settings and service. Remote modes send task and world contents outside the machine. Keep private data out. This setup is unsuited to an air-gap requirement.
* [Loom](loom.md) interprets the proposed code. It cannot import Python modules or invoke host commands. The inspector displays the number of nonzero bytes per block, not a measure of conceptual progress. Workers are alternating labels on independent sessions of the same model. Shared bytes are writable by every worker in that arm. C resets between jobs, with retries retaining that job's changes.
* A includes the same interpreter plus a bounded file interface backed by real Git objects. It has 16 named scripts and up to 1,024 commits. It offers save-and-run, read, execute, commit and restore. No arbitrary Git arguments, terminal, editor or checkout is available. This isolates the contribution of a narrow conventional tool set. It does not compare against unrestricted desktop development.
* The loopback spectator has a private URL, no write controls and no file browser. Keep the URL private. The final HTML embeds the public record and opens without a server. The monitor follows new actions until you move backward. Use **Follow live** to catch up.

### Limits and longer runs

Choose 1 to 10,000 jobs, 1 to 6 attempts, 1 to 64 rotating workers and a positive hour limit up to 720. The default admission window is one hour. The product of jobs, attempts and arms is capped at 60,000. A public match ends the job even if a private probe fails. The linked history option takes exactly nine jobs. Longer standard runs cycle through the four task families with seeded new data. The seed fixes customer inputs and local inference seeds. Remote model decisions are stochastic. Journals, HTML and replay require memory proportional to run size. Start small.

The hour limit governs admission. An admitted call can finish later. Stop with Ctrl-C. Output paths are exclusive. A stopped study is incomplete, with no verified score or automatic restart. A new invocation uses a fresh budget. A client or cleanup failure after inference can omit that call's usage from the journal. Compare with the account records before trying again.

The CLI reports a retail usage estimate, including cache effects. Its budget check is retrospective and one call can exceed the requested amount. Account settings determine actual charges. The two completed studies total $0.6805312 in estimates. This excludes a preliminary live smoke test and a comparison stopped at an invalid envelope before the miss handling was introduced. The tests used no direct paid API key. The recorded studies lasted minutes. No unattended multi-day subscription experiment was launched.
