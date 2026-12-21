"""Offline operator commands for world and native-session journals."""

import json
from pathlib import Path
from .bare_reference import TOOL_LABEL
from .schedule import BARE_TOOLS
from . import stream_repairs
from . import strategies
from . import vm_calls
from .evidence import write_object
from .experiments import checkpoint
from .isolation import require
from .machine import CELLS, execute
from .objectives import _vector
from .reports import compare, summarize


def selection(sub):
    sub.add_argument("--world", type=int, default=1, help="world number starting at 1")
    sub.add_argument(
        "--at", type=int, help="select memory after a retained transaction by serial"
    )


def commands(subs):
    probe = subs.add_parser(
        "opportunities",
        help="test whether single calls to stored programs could solve prior workflow jobs",
    )
    probe.add_argument("log", type=Path)
    probe.add_argument("--parent", type=Path)
    probe.add_argument("--entry", type=int)
    probe.add_argument("--world", type=int, default=1)
    probe.add_argument("--generation", type=int, default=1)
    report = subs.add_parser(
        "report", help="write a self-contained offline HTML timeline"
    )
    report.add_argument("log", type=Path)
    report.add_argument("destination", type=Path, help="fresh HTML path")
    report.add_argument("--parent", type=Path)
    report.add_argument("--world", type=int, default=1)
    report.add_argument("--start", type=int, default=1, help="first serial to include")
    report.add_argument(
        "--limit", type=int, default=64, help="1..256 actions, default 64"
    )
    call = subs.add_parser(
        "call", help="run stored code offline on a disposable verified copy"
    )
    call.add_argument("log", type=Path)
    selection(call)
    call.add_argument(
        "--entry", type=int, required=True, help="address of the stored expression"
    )
    call.add_argument(
        "--requests",
        required=True,
        help="JSON list of 1..16 integer vectors of up to 32 inputs each",
    )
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
    stream_fields = {}
    if "route" in row:
        stream_fields = {
            k: row[k]
            for k in ("block", "position", "route", "prior", "handler", "parts")
        }
        if "drafts" in row:
            stream_fields.update(
                drafts=stream_repairs.describe(row, explain=True),
                seed=row["seed"],
                **stream_repairs.costs(row),
            )
        if "strategy" in row:
            stream_fields.update(
                strategy=row["strategy"], planning=strategies.facts(row)
            )
        if a is None:
            stream_fields["program"] = f"(call {row['prior']})"
    r = row["receipt"]
    return dict(
        **stream_fields,
        **{
            k: r[k]
            for k in (
                "source_bytes",
                "wire_bytes",
                "limit",
                "over_limit",
                "entry",
                "entry_reused",
                "retained",
                "example",
                "failure",
                "locked",
                "value",
            )
            if k in r
        },
        **{
            key: row[key]
            for key in ("finish", "advanced", "program")
            if key in row and "finish" in row
        },
        serial=row.get("serial", row.get("index")),
        world=row.get("world", 0) + 1,
        generation=row.get("generation", 0) + 1,
        worker=row["worker"] + 1 if row.get("worker") is not None else None,
        step=row.get("step", 0) + 1,
        arm=row.get("arm", "open"),
        turn=row.get("turn", 1),
        final=row.get("final", True),
        raw=a["raw"] if a is not None else None,
        tokens=strategies.usage(row, "input") + strategies.usage(row, "output"),
        seconds=strategies.usage(row, "seconds"),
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
            item = describe(row)
            for draft, source in zip(
                item.get("drafts", []), row.get("drafts", []), strict=True
            ):
                draft["raw"] = source["answer"]["raw"]
            details.append(item)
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
        "select a retained world transaction for that world",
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


def call(path, world, at, entry, requests):
    require(type(entry) is int and 0 <= entry < CELLS, "invalid entry address")
    require(
        type(requests) is list and 1 <= len(requests) <= 16, "expected 1..16 requests"
    )
    for request in requests:
        _vector(request)
    point = checkpoint(path, world - 1, at)
    cells = point["snapshot"]["cells"]
    responses = []
    for request in requests:
        response = execute(f"(call {entry})", request, cells)
        cells = response.pop("memory")
        responses.append(response)
        if not response["ok"]:
            break
    return dict(
        ok=True,
        status="Called",
        completed=responses[-1]["ok"],
        digest=point["digest"],
        world=world,
        at=at,
        entry=entry,
        responses=responses,
    )


def dispatch(a):
    if a.command == "opportunities":
        from .opportunities import assess

        return assess(
            a.log,
            world=a.world,
            generation=a.generation,
            entry=a.entry,
            parent=a.parent,
        )
    if a.command == "report":
        from .report import write

        return write(
            a.log,
            a.destination,
            parent=a.parent,
            world=a.world,
            start=a.start,
            limit=a.limit,
        )
    if a.command == "call":
        return call(a.log, a.world, a.at, a.entry, json.loads(a.requests))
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
    if data["status"] == "Hypothetical":
        from .opportunities import display as show

        return show(data)
    if data["status"] == "Reported":
        print(
            "Wrote offline report · world",
            data["world"],
            "·",
            data["actions"],
            "actions · journal",
            data["digest"],
        )
        if data["next_start"] is not None:
            print("Next page · --start", data["next_start"])
        return
    if data["status"] == "Called":
        print(
            "Verified journal", data["digest"], "· disposable calls at", data["entry"]
        )
        for i, response in enumerate(data["responses"], 1):
            print(
                i,
                "· output",
                response["output"],
                "· fuel",
                response["fuel"],
                "· writes",
                len(response["touched"]),
                "· calls",
                [c["address"] for c in response["calls"]],
            )
            if not response["ok"]:
                print("Stopped on guest fault", ascii(response["error"]))
        return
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
        data["weight_policy"],
        "weights",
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
    if data.get("config", {}).get("bare"):
        print("Bare reference · no worked examples or planning menu")
    elif data["mission"] == "tools" and data["prompt_version"] == BARE_TOOLS:
        print(TOOL_LABEL)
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
        vm_calls.display(s)
        if "source_bytes" in s:
            print(
                f"          {s['source_bytes']} source bytes · {s['wire_bytes']} reply bytes · {s['over_limit']} over limit · {s['unmeasured']} unmeasurable"
            )
        if "private_requests" in s:
            print(
                f"          {s['retained']} retained · {s['public_deliveries']} public passes · {s['private_requests']} private requests · {s['private_entry_calls']} prior entry calls · {s['private_prior_calls']} prior nested calls"
            )
    if "stream" in data:
        stream = data["stream"]
        label = "manual" if data["config"]["manual"] else "agent choice"
        if data["config"].get("repairs"):
            print(
                f"{stream['repair_calls']} repair decisions · {stream['repair_tokens']} repair tokens · {stream['repaired']}/{stream['retried']} retried requests delivered"
            )
        if "order" in data["config"]:
            print(
                f"Strategy order {data['config']['order']} · {stream['planning_calls']} planning decisions · {stream['planning_tokens']} planning tokens · {stream['code_calls']} code decisions"
            )
        print(
            f"Stream · {label} · {stream['requests']} requests · {stream['automatic']} without inference · ungraded"
        )
        print(
            f"{stream['direct']} direct · {stream['install']} installations · {stream['failed']} failed deliveries"
        )
        print(
            f"{stream['transactions']} VM transactions · {stream['discarded_transactions']} discarded · {stream['recoveries']}/{stream['interruptions']} interruptions recovered"
        )
        print(
            f"{stream['activations']} activations · {stream['component_errors']} component errors"
        )
    if "session" in data:
        session = data["session"]
        ceiling = data["config"]["steps"]
        print(
            f"{session['actions']}/{ceiling} actions · {ceiling - session['actions']} unused"
        )
        stop = "all declared" if session["reason"] == "declared" else "budget exhausted"
        print(
            f"Self-directed · {session['declared']}/{session['goals']} goals declared done · {session['unstarted']} unstarted · {stop} · ungraded"
        )
        if "order" in session:
            print("Agent's order ·", " → ".join(map(str, session["order"])))
            if session["pending"]:
                print("Open assignments ·", ", ".join(map(str, session["pending"])))
            else:
                print("No open assignments")
    if "workflow_cost" in data:
        c = data["workflow_cost"]
        kit = c["kit"]
        print(
            f"Operator kit · {kit['source_bytes']} source bytes · {kit['public_fuel']} fuel · {kit['writes']} cells"
        )
        print("Including preparation for inherit and one kit setup for equipped")
        for arm in ("inherit", "empty", "equipped"):
            cost = c[arm]
            print(
                f"  {arm:9} {cost['source_bytes']} source bytes · {cost['unmeasured']} unmeasurable · {cost['tokens']} tokens · {cost['public_fuel']} public fuel · {cost['writes']} writes"
            )
        if c["prior_investment_unknown"]:
            print("Parent investment unknown and excluded")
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
