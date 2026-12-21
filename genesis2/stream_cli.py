"""Operator entry point for bounded automation campaigns."""

import os
from pathlib import Path

from . import reports, stream, stream_core
from .evidence import read_object
from .isolation import require


def commands(subs, model_arg):
    sub = subs.add_parser(
        "stream", help="let the agent automate a stream of recurring requests"
    )
    sub.add_argument("lock", type=Path)
    sub.add_argument("plan", type=Path)
    sub.add_argument("log", type=Path, help="new private journal")
    sub.add_argument(
        "--manual", action="store_true", help="require one model decision per request"
    )
    sub.add_argument("--seed", type=int, default=7)
    sub.add_argument(
        "--dry-run",
        action="store_true",
        help="check the plan and limits without launching a guest",
    )
    model_arg(sub)


def dispatch(a, docker):
    require(a.log.parent.is_dir(), "journal parent directory is missing")
    if os.path.lexists(a.log):
        raise FileExistsError("choose a fresh journal path")
    identity = read_object(a.lock)
    plan = read_object(a.plan)
    meta = stream.header(identity, a.model, plan, manual=a.manual, seed=a.seed)
    n = len(list(stream_core.requests(plan)))
    blocks = len(plan["blocks"])
    reservation = dict(
        status="Planned",
        format=stream.FORMAT,
        ok=True,
        engine_checked=False,
        isolation="supervised",
        graded=False,
        model=a.model,
        model_digest=meta["digest"],
        driver=meta["driver"],
        image=identity["image"],
        client=identity["profile"]["name"],
        manual=a.manual,
        seed=a.seed,
        mission=plan["name"],
        blocks=blocks,
        requests=n,
        max_calls=n,
        max_generated_tokens=512 * n,
        max_transactions=n if a.manual else 3 * n - blocks,
    )
    if a.dry_run:
        return reservation

    def progress(row):
        receipt = row["receipt"]
        print(
            f"{row['serial']:>3}/{n} · block {row['block']} · {row['route']} · {len(row['parts'])} VM transactions · {receipt['fuel']} fuel",
            flush=True,
        )

    if not a.json:
        display(reservation)
    with docker(a.socket) as d:
        signature = stream.run(a.log, d, meta, observe=None if a.json else progress)
    summary = reports.summarize(a.log)
    require(summary["digest"] == signature, "stream changed after run")
    return summary


def display(data):
    mode = "manual" if data["manual"] else "agent choice"
    print(
        f"Planned · supervised · {data['client']} · {data['model']} · {mode} · ungraded"
    )
    print(
        f"{data['blocks']} blocks · {data['requests']} requests · at most {data['max_calls']} model decisions and {data['max_transactions']} VM transactions"
    )
    print(
        f"Up to {data['max_generated_tokens']} generated tokens · runtime checks pending",
        flush=True,
    )
