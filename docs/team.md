# Shared workspace pilot

The team has one product, a public channel and a virtual workspace. Each round gives Astra 6.3 through Codex and Gemini Neon High through Antigravity the same current files, public messages, customer requirements and previous round's build and test results. The two requests run concurrently. No fixed roles or coordination strategy are supplied.

The models can put an optional message on the first line of their C submission with the marker `// SAY`. Messages are visible in the observer after processing and delivered to both agents in the next round. The author label is assigned by the host. Public messages are explicit output. No private reasoning is recorded or displayed. Shared source and public conversation are sent to both model services. Both use signed-in quota.

Each `// FILE` marker starts a complete replacement for a named virtual file. No filename reaches the host filesystem. Omitted files persist. An empty file body clears the file. With no marker, a code submission replaces main.c. Only .c files are compiled, in filename order, inside the dedicated offline VM. Text files persist as shared data. The model clients run outside the guest. The VM and provider controls are described in raw-c.md and antigravity.md.

The later arriving write wins. The observer flags a write when the current file differs both from the original snapshot and the new body. That indicates competing writes. It does not establish lost functionality. A separate indicator shows previously passing services that failed after the submission. All virtual workspace snapshots and raw submissions remain in session.json for inspection. These snapshots are outside the agents' workspace. Neither model is automatically told that a collision happened.

Each service is tested against three seeded batches of eight cases. Two services are added after each successful round until all twelve are active. The pilot ends on success or after twelve rounds, at most 24 ordinary model responses. This is a coordination pilot rather than a direct timing comparison with the 200 solo tasks.

## Observe and resume

Open Watch.webloc on this Mac. Select an entry and file, then compare the start of the round, the previous file, the new file or the whole submission. Follow live returns to the newest event. Replay.html holds an offline copy. Closing the viewer leaves the worker running. The observer shuts down ten minutes after the worker stops.

Stop.command signals a stop between rounds. If interrupted, Start.command resumes saved work and Viewer.command starts the observer. The host keeps the page read-only and separate from the agents. Use a fresh directory with the Raw C VM boot artifacts for a new experiment.

```sh
python3 -B -u -m genesis2.team ../Team
python3 -B -u -m genesis2.team_watch ../Team
```
