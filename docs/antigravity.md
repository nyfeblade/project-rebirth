# Antigravity in Project Rebirth

This is a separate run of the 200 C contracts using the Antigravity CLI bundled with Gemini for macOS and the gemini-4-neon-high model. The two Astra runs have their own state. Only the scenario seed is imported from Continuum. The VM boot files are copies of the Raw C build. No other run's submissions or hints are included.

Each request starts in a new temporary directory with a workspace agent profile that excludes default components and requests no tools. The CLI receives session-only strict permission settings, explicit deny rules for command, read, write, web and MCP operations, disabled slash commands, and useG1Credits set to false. The adapter checks the streamed model, profile, permission mode, conversation ID, step types and single-turn result. No tool steps are accepted. The CLI reports a tool catalog at startup even with this profile. Stream checks happen after the CLI returns and cannot guarantee that no tool was exposed. The host CLI is a trusted network-connected component and may retain conversation history under the signed-in account.

Compilation and native execution happen only in a dedicated ARM64 VM without network devices or host folder mounts. The archive retains submitted C, linked images and working memory. The viewer and VM controls operate the same way as the Raw C experiment.

Open Watch.webloc on this Mac to watch live. Closing the viewer leaves the experiment running. Replay.html is a local snapshot. Stop.command requests an orderly stop. Start.command resumes committed work with the same provider. Viewer.command reopens the observer. Keep the Mac awake and connected. The run consumes Google plan quota. Recognized rate limits cause a retry delay. Unexpected errors and unrecognized events stop the worker.

From GenesisLive, use separate terminals with the initialized Antigravity directory.

```sh
python3 -B -u -m genesis2.rawc ../Antigravity --antigravity
python3 -B -u -m genesis2.raw_watch ../Antigravity
```

See [Antigravity headless mode](https://antigravity.google/docs/cli/headless/), [agent configuration](https://antigravity.google/docs/subagents/?tab=cli) and [permission settings](https://antigravity.google/docs/settings/?tab=cli).
