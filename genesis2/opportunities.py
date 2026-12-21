"""Post-run analysis of stored code. Never part of the worker's observation loop."""

from __future__ import annotations

import json

from . import experiments, workflows
from .isolation import require
from .machine import CELLS

MAX_CANDIDATES = 256
MAX_EVALUATIONS = 2048
SCOPES = ("inherit", "empty", "equipped")


def entries(state):
    return [
        i
        for i, v in enumerate(state.cells)
        if v == 40 and (i == 0 or state.cells[i - 1] == 0)
    ]


def try_call(state, stage, address, observed):
    """Use exactly the production grader. The empty arm keeps all edits disposable."""
    raw = json.dumps(dict(program=f"(call {address})"))
    _, r = workflows.perform(state, stage, raw, "1", "empty")
    origin = None
    used = False
    if r["passed"]:
        origin = next(u for u in r["reused"] if u["address"] == address)
        used = any(
            u["address"] == address and u["sha256"] == origin["sha256"]
            for u in observed
        )
    return dict(
        address=address,
        source_bytes=r["source_bytes"],
        over_limit=r["over_limit"],
        passed=r["passed"],
        used=used,
        fuel=r["fuel"],
        probes=r["probes"],
        origin=origin,
    )


def assess(path, *, world=1, generation=1, entry=None, parent=None):
    require(type(world) is int and 1 <= world <= 100, "world must be 1 through 100")
    require(
        type(generation) is int and 1 <= generation <= 20,
        "generation must be 1 through 20",
    )
    require(
        entry is None or type(entry) is int and 0 <= entry < CELLS,
        "invalid entry address",
    )
    states = {}
    records = {}
    observed = {}

    def capture(row, before, after):
        r = row["receipt"]
        arm = row["arm"]
        if (
            row["world"] + 1 != world
            or row["generation"] + 1 != generation
            or arm not in SCOPES
            or "source_bytes" not in r
        ):
            return
        key = (row["step"], arm)
        if row["turn"] == 1:
            states[key] = before
            records[key] = dict(
                arm=arm,
                step=row["step"] + 1,
                limit=r["limit"],
                first=row["serial"],
                attempts=0,
                source_bytes=0,
                unmeasured=0,
            )
        summary = records[key]
        summary["attempts"] += 1
        summary["source_bytes"] += r["source_bytes"] or 0
        summary["unmeasured"] += int(r["source_bytes"] is None)
        if row["final"]:
            summary["passed"] = r["passed"]
            observed[key] = r["private_reused"]

    # Only replayed state survives here. No speculative evaluation during replay.
    result = experiments.replay(path, parent_path=parent, on_trace=capture)
    meta = result.header
    require(meta["format"] == experiments.WORKFLOW, "requires a workflow journal")
    require(states, "world or generation missing")
    stages = meta["mission"]["steps"]
    locations = {}
    count = cost = 0
    for key, state in states.items():
        choices = entries(state) if entry is None else [entry]
        count += len(choices)
        cost += (1 + len(stages[key[0]]["checks"])) * len(choices)
        require(
            count <= MAX_CANDIDATES and cost <= MAX_EVALUATIONS,
            "analysis would exceed probe budget, restrict to one --entry",
        )
        locations[key] = choices

    arms = {arm: dict(jobs=0, passed=0, available=0, used=0) for arm in SCOPES}
    for key, record in records.items():
        index, arm = key
        candidates = [
            try_call(states[key], stages[index], addr, observed[key])
            for addr in locations[key]
        ]
        record.update(
            candidates=candidates,
            available=any(c["passed"] for c in candidates),
            used=any(c["used"] for c in candidates),
        )
        stats = arms[arm]
        stats["jobs"] += 1
        for field in ("available", "used", "passed"):
            stats[field] += int(record[field])
    return dict(
        ok=True,
        status="Hypothetical",
        digest=result.digest,
        ancestry="verified"
        if result.parent_verified
        else "unconfirmed"
        if meta["parent"]
        else "root",
        world=world,
        generation=generation,
        entry=entry,
        addresses_tested=count,
        max_evaluations=cost,
        arms=arms,
        jobs=list(records.values()),
    )


def display(data):
    print("Hypothetical single calls · verified journal", data["digest"])
    print(
        "World",
        data["world"],
        "· generation",
        data["generation"],
        "· parent",
        data["ancestry"],
    )
    print(
        "Search",
        "zero-separated starts with ("
        if data["entry"] is None
        else "only address " + str(data["entry"]),
    )
    print("Condition    Jobs   Solved   Call sufficient   Used in passing checks")
    for arm, s in data["arms"].items():
        print(
            f"{arm:10} {s['jobs']:6} {s['passed']:8} {s['available']:17} {s['used']:24}"
        )
    for job in data["jobs"]:
        for option in job["candidates"]:
            if option["passed"]:
                print(
                    f"Step {job['step']} · {job['arm']} · (call {option['address']}) · {option['source_bytes']} bytes · "
                    + ("used" if option["used"] else "no verified private use")
                )
    print(
        "Each test uses a separate copy of the actual pre-job memory. No scores changed."
    )
