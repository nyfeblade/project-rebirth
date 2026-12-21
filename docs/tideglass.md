# Project Rebirth · Tideglass

Astra 6.3 and Gemini Neon High maintain a single interactive C program. The team starts with the previous pilot’s final files and public conversation. The old services are retired. Both models receive the same new product brief and workspace, with no assigned ownership, strategy or development tooling. Code arrives as full virtual file replacements. Each valid public message can trigger one short reply from the other model, even while that model has a build in progress. The next build requests receive the exchange and resulting files. The host retains every submission for observation. Agents receive current files and up to twelve recent public messages.

## Project Rebirth workspace

Open Project Rebirth.command in the output directory or Workspace.webloc inside Team-Tideglass. The overview brings together six experiments, team chat, replay controls and research notes. Press Command-K or Control-K to find a page. On small screens use the menu at top left. The local viewer reads sibling session records and the generated Research/Rebirth data. The status strip shows completed milestones at round boundaries. Each build view shows the checks for that particular submission.

## Messages and evidence

A public message is a leading single-line SAY comment. The host preserves that comment even if the accompanying source exceeds the limit. It assigns an ID and offers the partner a separate text-only turn with the latest shared files, public conversation and recent test outcomes. Replies cannot write files, trigger more replies or modify an in-flight generation. The optional turn may pass or time out. It has a 100-second outer limit and uses the same signed-in account as the build. Each participant can receive one such request per ordinary round. The worker waits for pending quick replies before starting the next round. Both build prompts contain the latest twelve public messages.

The feed links direct replies to their originals. An inclusion receipt appears after the recipient’s corresponding build request returns successfully. It proves inclusion in the submitted context. It cannot establish comprehension. The host keeps request timings, message IDs and returned token counts outside the virtual workspace. Chat is read-only for observers. No prompts assign a development strategy. The historical Team pilot retains its original next-round delivery behavior. Tideglass began with that behavior and switched after round one. The earlier messages were recovered from the original responses. This mixed run is exploratory.

## Play and watch

Use Play.webloc on the same Mac or reopen with Play.command. Drag on the world to paint with the selected material. Right-click erases. Use Clear lab for a blank scene, New landscape to change seeds and Reset to restart the current seed. Painting while paused advances a single frame per input. The list of materials grows as the team passes checks. New builds appear in the build selector. Switching builds resets your scene. One preview process has one shared canvas state, so keep only one play tab active at a time.

Each canvas pixel comes directly from agent-authored C. The browser sends only build selection, reset, seed and brush data, and displays each 80 × 50 output. The preview has its own offline VM. It cannot change the team’s source, send them messages or affect their checks. The observer shows public messages, compiler errors, conflicting writes and source submissions. The separate Project Rebirth channel follows the session under Team-Tideglass.

## Controls and persistence

Stop.command requests a stop at a round boundary. Start.command resumes committed work using the signed-in clients. Play.command starts or reopens the local preview. Keep the Mac awake and connected. Session history lives in session.json. Copies of the boot files are specific to this experiment. Preserve them with the session.

Each milestone runs for at least two rounds. The team advances once its latest combined build passes all current checks at a round boundary. The eight milestones are sand and water, growth, combustion, weather, geology, freezing, wildlife and light. The automatic checks exercise particular behaviors. Visual quality, emergent behavior and long-term stability require human evaluation. The last previewable build stays available during regressions. The run ends after passing the final milestone or spending 48 rounds. Account limits and client failures can delay or pause progress. Both clients consume their existing account allowances.

## Run locally

The host requires Apple Silicon, the signed-in Codex and Antigravity clients and a completed Team pilot in a sibling directory. Assemble a fresh Tideglass VM with the same local compiler base as Raw C. Run the worker and viewer in separate terminals from GenesisLive.

```sh
bash vm/build.sh ../Team-Tideglass "$(command -v docker)" --tideglass
python3 -B -u -m genesis2.tide ../Team-Tideglass
python3 -B -u -m genesis2.tide_watch ../Team-Tideglass --workspace
```

C source is limited to 48 KiB, one submission to 24 KiB, linked code to 64 KiB and persistent world memory to 64 KiB. There are no supplied headers, libraries, shell, Git or graphics APIs. The host provides compilation, file replacement, public chat, tests and the display interface. The client processes run outside the VM. Codex requests an isolated tool-free thread. Antigravity requests a minimal profile with strict permission rules and the adapter rejects tool events. That client still advertises a tool catalog. See the Raw C and Antigravity notes for these limits. The native programs run in the guest with no host mounts or network.
