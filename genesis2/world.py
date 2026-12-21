"""Isolated state transitions and provenance for integer-machine experiments."""

from __future__ import annotations

from dataclasses import dataclass
import re

from .actions import parse_program
from .evidence import digest
from .isolation import Refused, require
from .machine import CELLS, execute
from .transport import encode


def _author(name):
    return type(name) is str and re.fullmatch(
        r"(?:kit|[1-9][0-9]{0,5}|[0-9a-f]{64}:[1-9][0-9]{0,5})", name
    )


@dataclass(frozen=True, slots=True)
class World:
    cells: tuple[int, ...] = (0,) * CELLS
    writers: tuple[str | None, ...] = (None,) * CELLS

    def snapshot(self):
        return dict(cells=list(self.cells), writers=list(self.writers))

    @classmethod
    def restore(cls, snapshot):
        require(
            type(snapshot) is dict and set(snapshot) == {"cells", "writers"},
            "expected world snapshot",
        )
        cells, authors = snapshot["cells"], snapshot["writers"]
        require(
            type(cells) is list
            and type(authors) is list
            and len(cells) == len(authors) == CELLS,
            "wrong world size",
        )
        require(
            all(type(n) is int and -(2**31) <= n < 2**31 for n in cells),
            "invalid cell value",
        )
        require(
            all(
                (n == 0 and author is None) or _author(author)
                for n, author in zip(cells, authors)
            ),
            "invalid cell provenance",
        )
        return cls(tuple(cells), tuple(authors))

    def identity(self):
        return digest(encode(self.snapshot()))

    def apply(self, receipt, writer):
        require(receipt["ok"] is True and _author(writer), "invalid world commit")
        authors = list(self.writers)
        for addr in receipt["touched"]:
            authors[addr] = writer
        return World(tuple(receipt["memory"]), tuple(authors))

    def rebase(self, parent):
        require(
            type(parent) is str and re.fullmatch("[0-9a-f]{64}", parent),
            "invalid parent ID",
        )
        return World(
            self.cells,
            tuple(
                f"{parent}:{origin}" if origin and origin.isdecimal() else origin
                for origin in self.writers
            ),
        )

    def view(self):
        """Compact public memory, without grader, worker or lifecycle metadata."""
        lines = []
        remaining = 1900
        i = 0
        while i < CELLS:
            if not self.cells[i]:
                i += 1
                continue
            start = i
            while i < CELLS and self.cells[i]:
                i += 1
            run = self.cells[start:i]
            if len(run) > 1 and all(32 <= n <= 126 for n in run):
                line = f"{start}..{i - 1} ASCII " + repr(bytes(run).decode("ascii"))
            else:
                line = f"{start} values " + str(list(run))
            if len(line) > remaining:
                lines.append(
                    line[:remaining]
                    + "... [partial view; use get to inspect other cells]"
                )
                break
            lines.append(line)
            remaining -= len(line) + 1
            if remaining < 1:
                lines.append("Partial view. Use get to inspect other cells.")
                break
        return "\n".join(lines) if lines else "All cells zero."


def equipped(program):
    if not program:
        return World()
    receipt = execute(program)
    require(receipt["ok"], "invalid calibration kit")
    return World().apply(receipt, "kit")


def _reused(state, calls):
    found: dict[tuple, dict] = {}
    for call in calls:
        if (
            call["ok"]
            and call["origin"] == "inherited"
            and not call["terminator_written"]
        ):
            i = call["address"]
            key = (i, call["sha256"])
            if key not in found:
                # Source and terminator can have different writers. An untouched
                # trailing zero may have been present since world initialization.
                authors = state.writers[i : i + call["bytes"] + 1]
                ordered = sorted(set(authors) - {None})
                found[key] = dict(
                    address=i,
                    sha256=call["sha256"],
                    bytes=call["bytes"],
                    authors=ordered[:1],
                    author_count=len(ordered),
                    author_digest=digest(encode(dict(authors=ordered))),
                    count=0,
                )
            found[key]["count"] += 1
    return list(found.values())


def submit(
    state: World, step: dict, raw: str, writer: str, *, refused="", publish=False
):
    """First public success locks the proposal. Hidden effects stay disposable."""
    mode = step["role"]
    require(mode in ("train", "test", "open"), "unsupported step")
    invalid = ""
    try:
        program = parse_program(raw)
    except Refused as exc:
        invalid = str(exc)
        program = ""
    public = execute("" if refused else program, step["input"], state.cells)
    error = refused or invalid or public["error"]
    if public["ok"] and mode != "open" and public["output"] != step["expected"]:
        error = (
            "expected an emitted vector; use out"
            if not public["output"]
            else "public output mismatch"
        )
    locked = not error
    fuel = public["fuel"]
    probes = []
    prior: dict[tuple, dict] = {}
    if locked and mode == "test":
        for case in step["checks"]:
            test = execute(program, case["input"], state.cells)
            fuel += test["fuel"]
            passed = test["ok"] and test["output"] == case["expected"]
            calls = test["calls"]
            eligible = [
                c
                for c in calls
                if c["origin"] == "inherited" and not c["terminator_written"]
            ]
            if passed:
                for use in _reused(state, calls):
                    key = (use["address"], use["sha256"])
                    if key not in prior:
                        prior[key] = use
                    else:
                        prior[key]["count"] += use["count"]
            probes.append(
                dict(
                    passed=passed,
                    receipt=digest(encode(test)),
                    calls=len(calls),
                    prior_calls=len(eligible),
                    fuel=test["fuel"],
                )
            )
            if not passed:
                error = "held-out failure"
    committed = locked and (mode != "test" or publish)
    updated = state.apply(public, writer) if committed else state
    return updated, dict(
        before=state.identity(),
        after=updated.identity(),
        passed=None if mode == "open" else not error,
        committed=committed,
        locked=locked,
        output=public["output"],
        value=public["value"],
        error=error,
        fuel=fuel,
        public_fuel=public["fuel"],
        private_reused=list(prior.values()) if not error else [],
        probes=len(probes),
        checks=probes,
        calls=public["calls"],
        touched=public["touched"],
        changed=public["changed"],
        reused=_reused(state, public["calls"]) if not error else [],
        occupancy=sum(v != 0 for v in updated.cells),
    )
