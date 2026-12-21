"""Offline scenario testing of retained machine code. No model or guest client."""

import re

from . import experiments, vm_calls
from .evidence import digest
from .isolation import require
from .machine import CELLS, VECTOR, execute
from .transport import encode, decode

MAX_BYTES = 256 * 1024
MAX_STEPS = 128
MAX_TOOLS = 4


def _name(value):
    return (
        type(value) is str and re.fullmatch("[a-z][a-z0-9_]{0,39}", value) is not None
    )


def _vector(values, limit):
    return (
        type(values) is list
        and len(values) <= limit
        and all(type(n) is int and -(2**31) <= n < 2**31 for n in values)
    )


def check(suite):
    require(
        type(suite) is dict
        and set(suite) == {"version", "name", "scenarios"}
        and type(suite["version"]) is int
        and suite["version"] == 1
        and _name(suite["name"])
        and type(suite["scenarios"]) is list
        and 1 <= len(suite["scenarios"]) <= 32,
        "expected a named version 1 challenge with 1 through 32 scenarios",
    )
    names = set()
    count = 0
    for case in suite["scenarios"]:
        require(
            type(case) is dict
            and set(case) == {"name", "steps"}
            and _name(case["name"])
            and case["name"] not in names
            and type(case["steps"]) is list
            and 1 <= len(case["steps"]) <= 32,
            "use unique scenario names and 1 through 32 steps each",
        )
        names.add(case["name"])
        count += len(case["steps"])
        require(count <= MAX_STEPS, "challenge exceeds 128 steps")
        for job in case["steps"]:
            require(
                type(job) is dict
                and set(job) == {"input", "output"}
                and _vector(job["input"], 32)
                and _vector(job["output"], VECTOR),
                "use input and output arrays of signed integers (up to 32 and 256)",
            )
    data = encode(suite)
    require(len(data) <= MAX_BYTES, "challenge exceeds 256 KiB")
    return data, count


def _selectors(world, tools):
    require(type(world) is int and 1 <= world <= 100, "world must be 1 through 100")
    require(
        type(tools) is list and 1 <= len(tools) <= MAX_TOOLS, "select 1 through 4 tools"
    )
    for item in tools:
        require(
            type(item) is tuple and len(item) == 2, "expected checkpoint and address"
        )
        at, entry = item
        require(
            at is None or type(at) is int and 1 <= at <= 14000, "invalid checkpoint"
        )
        require(type(entry) is int and 0 <= entry < CELLS, "invalid entry address")
    require(len(tools) == len(set(tools)), "duplicate selection")
    return tuple(tools)


def _states(path, world, selectors, parent):
    wanted = {at for at, _ in selectors}
    retained = {}

    def capture(index, serial, state):
        if index == world - 1 and serial in wanted:
            retained[serial] = state

    result = experiments.replay_world(path, parent_path=parent, on_commit=capture)
    require(world <= len(result.worlds), "no such world")
    retained[None] = result.worlds[world - 1]
    require(
        wanted <= retained.keys(), "select a retained checkpoint of the specified world"
    )
    return result, retained


def _origin(state, call):
    address = call["address"]
    authors = ()
    if call["sha256"] is not None:
        authors = state.writers[address : address + call["bytes"] + 1]
    return dict(
        sha256=call["sha256"],
        bytes=call["bytes"],
        first_writer=authors[0] if authors else None,
        author_count=len(set(authors) - {None}),
    )


def _evaluate(source, job, cells):
    # Only the call and input vector are visible to the interpreter.
    reply = execute(source, job["input"], cells)
    root = reply["calls"][0]
    step = dict(
        ok=reply["ok"],
        correct=reply["ok"] and reply["output"] == job["output"],
        actual=reply["output"],
        error=reply["error"],
        fuel=reply["fuel"],
        writes=len(reply["touched"]),
        changed=len(reply["changed"]),
        sha256=root["sha256"],
        **vm_calls.observe(reply["calls"]),
    )
    return step, reply["memory"], root


def _totals(scenarios, mode):
    items = [step[mode] for case in scenarios for step in case["steps"]]
    return dict(
        steps=len(items),
        correct=sum(i["correct"] for i in items),
        wrong=sum(i["ok"] and not i["correct"] for i in items),
        faulted=sum(not i["ok"] for i in items),
        complete=sum(
            all(step[mode]["correct"] for step in case["steps"]) for case in scenarios
        ),
        **{k: sum(i[k] for i in items) for k in ("fuel", "writes", "changed")},
        **vm_calls.combine(items),
    )


def _paired(first, other, mode):
    left, right = (
        ("chained_only", "reset_only")
        if mode == "reset"
        else ("first_only", "this_only")
    )
    counts = {"both": 0, "neither": 0, left: 0, right: 0}
    for a, b in zip(first, other, strict=True):
        for x, y in zip(a["steps"], b["steps"], strict=True):
            p, q = x["chained"]["correct"], y[mode]["correct"]
            key = ("both" if p else "neither") if p == q else left if p else right
            counts[key] += 1
    return counts


def _trial(state, at, entry, suite, first):
    source = f"(call {entry})"
    scenarios = []
    origin = None
    for case in suite["scenarios"]:
        memory = state.cells
        steps = []
        for job in case["steps"]:
            chained, memory, root = _evaluate(source, job, memory)
            if origin is None:
                origin = _origin(state, root)
            reset, _, _ = _evaluate(source, job, state.cells)
            steps.append(
                dict(
                    input=job["input"],
                    expected=job["output"],
                    chained=chained,
                    reset=reset,
                )
            )
        scenarios.append(dict(name=case["name"], steps=steps))
    return dict(
        at=at,
        entry=entry,
        snapshot=state.identity(),
        origin=origin,
        chained=_totals(scenarios, "chained"),
        reset=_totals(scenarios, "reset"),
        paired=_paired(scenarios, scenarios, "reset"),
        vs_first=_paired(first, scenarios, "chained") if first is not None else None,
        scenarios=scenarios,
    )


def assess(path, suite, tools, *, world=1, parent=None):
    selectors = _selectors(world, tools)
    encoded, count = check(suite)
    suite = decode(encoded)
    result, states = _states(path, world, selectors, parent)
    comparisons = []
    for at, entry in selectors:
        first = comparisons[0]["scenarios"] if comparisons else None
        comparisons.append(_trial(states[at], at, entry, suite, first))
    header = result.header
    ancestry = (
        "verified"
        if result.parent_verified
        else "unconfirmed"
        if header.get("parent")
        else "root"
    )
    return dict(
        ok=True,
        status="Challenged",
        digest=result.digest,
        format=header["format"],
        client=header["identity"]["profile"]["name"],
        model=header["model"],
        image=header["identity"]["image"],
        model_digest=header["digest"],
        ancestry=ancestry,
        suite=suite["name"],
        suite_digest=digest(encoded),
        world=world,
        steps=count,
        scenarios=len(suite["scenarios"]),
        executions=2 * count * len(selectors),
        tools=comparisons,
    )
