"""Presentation-only facts derived from already authorized or replayed actions."""

import re

from . import loom
from .evidence import digest
from .isolation import require


class Inspector:
    def __init__(self):
        self.states = {}

    def add(self, row):
        if row.get("kind") != "action":
            return row
        arm = row["arm"]
        if arm == "C" and row["attempt"] == 1:
            self.states.pop(arm, None)
        if arm not in self.states:
            self.states[arm] = (bytes(loom.SIZE), [0] * loom.SIZE)
        program = row["program"]
        # Do not issue Git operations to decorate a report. File actions still
        # show the file hashes, commits, calls and byte counts in their receipts.
        if self.states[arm] is None:
            return row
        if program.startswith("@"):
            if row["changed"]:
                self.states[arm] = None
            return row
        before, last = self.states[arm]
        after = loom.execute(program, row["inputs"], before)["memory"]
        require(digest(after) == row["memory_sha256"], "presentation replay disagrees")
        trace = {"writes": []}
        match = re.fullmatch(r"\s*call\(\s*([0-9]{1,5})\s*\)\s*;?\s*", program)
        if match and row["ok"]:
            addr = int(match[1])
            end = before.find(b"\0", addr)
            if row["calls"][:1] == [addr] and addr < end <= addr + 4096:
                trace["inherited"] = dict(
                    address=addr,
                    job=max(last[addr : end + 1]),
                    source=before[addr:end].decode("ascii"),
                )
        if before != after:
            for i, (old, new) in enumerate(zip(before, after, strict=True)):
                if old != new:
                    last[i] = row["job"]
                    if len(trace["writes"]) < 8:
                        trace["writes"].append([i, old, new])
        self.states[arm] = (after, last)
        return dict(row, trace=trace)
