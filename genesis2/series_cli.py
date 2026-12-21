"""Operator surface for a sequence of fresh supervised clients."""

import os
from pathlib import Path

from .bare_reference import TOOL_LABEL
from . import vm_calls
from . import operator, schedule, series
from .broker import driver_id
from .evidence import read_object
from .isolation import require


def commands(subs, model_arg):
    sub = subs.add_parser(
        "series", help="run fresh clients in order, passing only machine memory"
    )
    sub.add_argument("plan", type=Path)
    sub.add_argument("directory", type=Path, help="new directory for all evidence")
    sub.add_argument(
        "locks", nargs="+", type=Path, help="cycle through these client locks"
    )
    sub.add_argument(
        "--reference", choices=list(schedule.TOOL_REFERENCES), default="original"
    )
    sub.add_argument("--seed", type=int, default=7)
    sub.add_argument(
        "--dry-run", action="store_true", help="check plan and caps offline"
    )
    model_arg(sub)
    check = subs.add_parser(
        "verify-series", help="replay every session and handoff offline"
    )
    check.add_argument("directory", type=Path)


def dispatch(a, docker):
    if a.command == "verify-series":
        return series.replay(a.directory)
    require(a.directory.parent.is_dir(), "series parent directory is missing")
    if os.path.lexists(a.directory):
        raise FileExistsError("choose a fresh series directory")
    require(len(a.locks) <= series.MAX_CLIENTS, "provide at most 8 locks")
    meta = series.header(
        read_object(a.plan, series.MAX_PLAN),
        [read_object(p) for p in a.locks],
        a.model,
        a.seed,
        schedule.TOOL_REFERENCES[a.reference],
        driver_id(),
    )
    plan = series.summary(meta)
    if a.dry_run:
        return plan

    def announce(n, client):
        print(f"Session {n}/{plan['session_count']} · {client}", flush=True)

    if not a.json:
        display(plan)
    with docker(a.socket) as d:
        return series.run(
            a.directory,
            d,
            meta,
            observe=None if a.json else operator.progress,
            announce=None if a.json else announce,
        )


def display(data):
    print(
        f"{data['status']} · {data['session_count']} supervised sessions · ungraded · {data['model']}"
    )
    if data["prompt_version"] == schedule.BARE_TOOLS:
        print(TOOL_LABEL)
    print("Client rotation · " + " → ".join(data["clients"]))
    print(
        f"Up to {data['max_calls']} calls · {data['max_generated_tokens']} generated tokens",
        flush=True,
    )
    if data["status"] == "Planned":
        print("Runtime checks pending", flush=True)
        return
    print(
        "Session   Client             Mode       Actions    Declared   Prior   Earlier session"
    )
    for row in data["sessions"]:
        done = "–" if row["declared"] is None else f"{row['declared']}/{row['goals']}"
        used = f"{row['calls']}/{row['steps']}"
        print(
            f"{row['index']:>7}   {row['client']:<18} {row['mode']:<10} {used:>7}    {done:>8}   {row['prior_calls']:>5}   {row['cross_session_calls']:>15}"
        )
        vm_calls.display(row)
    totals = data["totals"]
    print(
        f"{totals['calls']} calls · {totals['tokens']} tokens · {totals['fuel']} fuel · {totals['elapsed']:.2f} s in sessions"
    )
    print("Series", data["digest"])
