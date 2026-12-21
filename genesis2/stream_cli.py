"""Operator entry point for bounded automation campaigns."""

import os
from pathlib import Path

from . import reports, strategies, stream, stream_core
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
        "--manual",
        action="store_true",
        help="require one initial code decision per request with optional repairs",
    )
    sub.add_argument(
        "--plan-first",
        choices=strategies.ORDERS,
        dest="order",
        help="ask the agent for a strategy before each block, in this option order (with --manual, label a matching control without planning)",
    )
    sub.add_argument(
        "--repairs",
        type=int,
        choices=(0, 1, 2),
        default=0,
        help="extra code decisions allowed per failed request after VM failure or missing output",
    )
    sub.add_argument(
        "--bare",
        action="store_true",
        help="only machine rules, work and state, no worked examples or planning menu",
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
    meta = stream.header(
        identity,
        a.model,
        plan,
        manual=a.manual,
        seed=a.seed,
        order=a.order,
        repairs=a.repairs,
        bare=a.bare,
    )
    n = len(list(stream_core.requests(plan)))
    blocks = len(plan["blocks"])
    planning = stream.planning_calls(meta)
    code = n * (1 + a.repairs)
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
        prompt_version=meta["prompt_version"],
        order=a.order,
        max_planning_calls=planning,
        repairs=a.repairs,
        bare=a.bare,
        max_calls=code + planning,
        max_generated_tokens=512 * (code + planning),
        max_transactions=code if a.manual else 2 * code + n - blocks,
    )
    if a.dry_run:
        return reservation

    def progress(row):
        receipt = row["receipt"]
        if row.get("drafts"):
            print(
                f"Request {row['serial']} · {len(row['drafts'])} repair attempts",
                flush=True,
            )
        if row.get("planning") is not None:
            print(
                f"Block {row['block']} · strategy {row['strategy']} · planning seed {row['planning']['seed']}",
                flush=True,
            )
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
    if data.get("bare"):
        print("Bare reference · no worked examples or planning menu")
    mode = "manual" if data["manual"] else "agent choice"
    if data["repairs"]:
        print(
            f"Up to {data['repairs']} extra code decisions per failed request included"
        )
    if data["order"]:
        print(
            f"Strategy order {data['order']} · {data['max_planning_calls']} planning decisions included"
            if not data["manual"]
            else f"Manual control for {data['order']} · no planner"
        )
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
