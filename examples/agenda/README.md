# Choosing work inside an isolated session

These two development runs per client use the same local Qwen3 8B weights and controlled instruction format. Every action chooses among the remaining public requests. Only the chosen inputs reach the machine. No code or data is supplied in memory. Check one record with the commands below from the project root.

```sh
python3 -m genesis2 verify examples/agenda/reverse-claude.jsonl
python3 -m genesis2 report examples/agenda/reverse-claude.jsonl choices.html
python3 -m genesis2 inspect examples/agenda/reverse-claude.jsonl --address 100 --length 36
```

To repeat with a qualified lock and a fresh path, replace the queue with either `examples/tickets.json` or `examples/choice/reverse-free.json`.

```sh
python3 -m genesis2 tools claude.lock.json next.jsonl --choose-order --queue examples/tickets.json --reference diagnostic --seed 991 --steps 6
```

**Tickets.** All three expressions returned the intended numbers. The program never used `out`, so each request for emitted values received an empty vector. The model declared every request complete after one action each. Three calls remained unused.

**Reversal.** The order was 1 → 2 → 3 → 1 → 2 → 1. The first action stored three expressions at consecutive addresses. Those writes overlap because each source occupies many cells. No action called any of that code. On turn two the agent emitted the requested reversed triple for request two and left it open. On turns three and five the agent closed requests three and two after emitting the original triples. Request one remained open at the action limit.

These are ungraded sessions. The interpretations above come from inspecting objectives, programs and output. The reversal queue was written for sequential customers. Here all three inputs are visible together, including the ones described as future work. This is a diagnostic for switching between tasks, with no withheld data or test of generalization. The two panels use separate workloads. Each panel includes Claude Code, Codex, OpenCode, Pi, an additional Messages wrapper around Claude Code and a stdio reference adapter. Repeated choices with the same weights and seeds are checks of the transport. They are dependent observations.
