"""Offline operator commands for world and native-session journals."""

import json
from pathlib import Path
from .evidence import write_object
from .experiments import checkpoint
from .isolation import require
from .machine import CELLS
from .reports import compare, summarize


def selection(sub):
    sub.add_argument("--world", type=int, default=1, help="world number starting at 1")
    sub.add_argument(
        "--at", type=int, help="select memory after a committed transaction by serial"
    )


def commands(subs):
    inspect = subs.add_parser(
        "inspect", help="replay and inspect proposals, memory and writers"
    )
    inspect.add_argument("log", type=Path)
    inspect.add_argument("--parent", type=Path)
    selection(inspect)
    inspect.add_argument(
        "--address", type=int, default=0, help="first cell, 0 through 4095"
    )
    inspect.add_argument(
        "--length", type=int, help="number of cells, default up to 128"
    )
    inspect.add_argument(
        "--start", type=int, default=1, help="first proposal serial in page"
    )
    inspect.add_argument(
        "--limit", type=int, default=10, help="maximum proposals to show, 1 to 50"
    )
    pairs = subs.add_parser(
        "compare", help="compare matched inherited, empty and equipped outcomes"
    )
    pairs.add_argument("logs", type=Path, nargs="+")
    export = subs.add_parser(
        "export", help="write an inert snapshot after offline verification"
    )
    export.add_argument("log", type=Path)
    export.add_argument("destination", type=Path)
    selection(export)


def describe(row):
    a = row["answer"]
    r = row["receipt"]
    return dict(
        serial=row.get("serial", row.get("index")),
        world=row.get("world", 0) + 1,
        generation=row.get("generation", 0) + 1,
        worker=row["worker"] + 1 if row.get("worker") is not None else None,
        step=row.get("step", 0) + 1,
        arm=row.get("arm", "open"),
        turn=row.get("turn", 1),
        final=row.get("final", True),
        raw=a["raw"],
        tokens=a["input"] + a["output"],
        seconds=a["seconds"],
        passed=r["passed"],
        committed=r["committed"],
        output=r["output"],
        error=r["error"],
        fuel=r["fuel"],
        touched=r["touched"],
        reused=r["reused"],
        private_reused=r["private_reused"],
        calls=r["calls"],
        probes=r["probes"],
        checks=r["checks"],
    )


def inspect(
    path, *, world=1, at=None, address=0, length=None, start=1, limit=10, parent=None
):
    length = min(CELLS - address, 128) if length is None else length
    require(
        0 <= address < CELLS and 1 <= length <= CELLS - address,
        "memory range must fit 0 through 4095",
    )
    require(
        1 <= start <= 14000 and 1 <= limit <= 50,
        "use start 1 to 14000 and limit 1 to 50",
    )
    require(1 <= world <= 100, "world numbering starts at one")
    selected = None
    details = []
    next_start = None

    def capture(row):
        nonlocal next_start
        serial = row.get("serial", row.get("index"))
        if row.get("world", 0) + 1 != world or serial < start:
            return
        if len(details) < limit:
            details.append(describe(row))
        elif next_start is None:
            next_start = serial

    def commit(index, serial, state):
        nonlocal selected
        if index + 1 == world and serial == at:
            selected = state

    def finish(result):
        nonlocal selected
        require(world <= len(result.worlds), "no such world")
        if at is None:
            selected = result.worlds[world - 1]

    summary = summarize(path, parent, observe=capture, on_commit=commit, finish=finish)
    require(
        selected is not None,
        "select a committed training or open transaction for that world",
    )
    assert selected is not None
    values = list(selected.cells[address : address + length])
    memory = dict(
        world=world,
        at=at,
        address=address,
        values=values,
        ascii="".join(chr(n) if 32 <= n <= 126 else "." for n in values),
        writers=list(selected.writers[address : address + length]),
    )
    return summary | dict(memory=memory, details=details, next_start=next_start)


def dispatch(a):
    if a.command == "inspect":
        return inspect(
            a.log,
            world=a.world,
            at=a.at,
            address=a.address,
            length=a.length,
            start=a.start,
            limit=a.limit,
            parent=a.parent,
        )
    if a.command == "compare":
        return compare(a.logs)
    require(a.command == "export", "unknown offline operation")
    cp = checkpoint(a.log, a.world - 1, a.at)
    write_object(a.destination, dict(format="genesis-snapshot-v1", **cp))
    return dict(ok=True, status="Exported", digest=cp["digest"], world=a.world, at=a.at)


def display(data):
    if "runs" in data:
        for run in data["runs"]:
            display(run)
        return
    if data["status"] == "Exported":
        print(
            "Exported verified snapshot · world",
            data["world"],
            "· journal",
            data["digest"],
        )
        return
    print(
        "Verified",
        data["mission"],
        "·",
        data["client"],
        "·",
        data["model"],
        "·",
        data["calls"],
        "calls ·",
        round(data["elapsed"], 2),
        "s",
    )
    print(
        data["policy"],
        "·",
        data["dispatch"],
        "· reference",
        data["prompt_version"],
        "· image",
        data["image"],
    )
    print("Journal", data["digest"], "· parent", data["ancestry"])
    print(
        "Arm         Solved   Calls   Tokens     Fuel   Commits   Prior   Private   Probes"
    )
    for arm, s in data["arms"].items():
        score = "ungraded" if s["passed"] is None else f"{s['passed']}/{s['tasks']}"
        probes = f"{s['probes_passed']}/{s['probes']}" if s["probes"] else "-"
        print(
            f"{arm:9} {score:>8} {s['attempts']:7} {s['tokens']:8} {s['fuel']:8} {s['commits']:9} {s['prior_calls']:7} {s['private_prior_calls']:9} {probes:>8}"
        )
    if data["paired"]:
        print(
            "Training + inheritance tokens in this journal",
            data["token_cost_with_training"],
        )
        for arm, p in data["paired"].items():
            print(
                f"Inherit vs {arm} · {p['wins']} wins · {p['ties']} ties · {p['losses']} losses"
            )
    if "memory" in data:
        m = data["memory"]
        print(
            "World",
            m["world"],
            "· memory",
            m["at"] or "final",
            "· first address",
            m["address"],
        )
        print("ASCII", m["ascii"])
        print("Values", json.dumps(m["values"]))
        print("Writers", json.dumps(m["writers"]))
        for item in data["details"]:
            print(json.dumps(item, ensure_ascii=True))
        if data["next_start"] is not None:
            print("Next page · --start", data["next_start"])
