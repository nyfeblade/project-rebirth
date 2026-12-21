"""Audit a sequence of clean, supervised clients sharing only VM memory."""

from pathlib import Path
import stat

from . import interactive, reports
from .broker import validate_seed
from .evidence import Reader, opened
from .isolation import require
from .transport import encode

FORMAT = "genesis-series-v1"
INDEX = "series.jsonl"
MAX_PLAN = 65536
MAX_SESSIONS = 64
MAX_CLIENTS = 8


def header(plan, clients, model, seed, version, driver):
    require(
        type(plan) is dict
        and set(plan) == {"version", "sessions"}
        and type(plan["version"]) is int
        and plan["version"] == 1
        and type(plan["sessions"]) is list
        and 2 <= len(plan["sessions"]) <= MAX_SESSIONS
        and len(encode(plan)) <= MAX_PLAN,
        "use a version 1 plan of 2 through 64 sessions within 65536 bytes",
    )
    require(
        type(clients) is list
        and 1 <= len(clients) <= min(MAX_CLIENTS, len(plan["sessions"])),
        "provide 1 through 8 locks and no more locks than sessions",
    )
    validate_seed(seed)
    meta = dict(
        format=FORMAT,
        plan=plan,
        clients=clients,
        model=model,
        seed=seed,
        prompt_version=version,
        driver=driver,
    )
    # Validate even the final reservation and client before starting any work.
    for _ in slots(meta):
        pass
    return meta


def slots(meta):
    """Yield the canonical session headers before attaching any parent snapshot."""
    seed = meta["seed"]
    clients = meta["clients"]
    for i, item in enumerate(meta["plan"]["sessions"]):
        require(
            type(item) is dict
            and set(item) == {"mode", "tasks", "steps"}
            and item["mode"] in ("fixed", "directed", "choice"),
            "each session needs mode fixed, directed or choice, steps and tasks",
        )
        config = dict(
            queue=dict(version=1, tasks=item["tasks"]), steps=item["steps"], seed=seed
        )
        if item["mode"] == "directed":
            config["self_direction"] = True
        elif item["mode"] == "choice":
            config["choose_order"] = True
        yield interactive.header(
            clients[i % len(clients)],
            meta["model"],
            config,
            meta["driver"],
            meta["prompt_version"],
        )
        # Early completion leaves an unused gap rather than changing future seeds.
        seed += item["steps"]


def _index(reader):
    row = reader.take()
    meta = header(
        row.get("plan"),
        row.get("clients"),
        row.get("model"),
        row.get("seed"),
        row.get("prompt_version"),
        row.get("driver"),
    )
    require(encode(row) == encode(meta), "unsupported series index")
    return meta


def location(folder, number):
    return folder / f"{number:03}.jsonl"


def _member(folder, number, slot, parent, mode):
    stats = reports.counters(False)
    cross_session = 0

    def count(event, before, after):
        nonlocal cross_session
        receipt = event["receipt"]
        reports.add(stats, event["answer"], receipt, event.get("final", True))
        for use in receipt["reused"]:
            start = use["address"]
            # The stored authors list in a receipt shows just the first author.
            # Consult the complete pre-action provenance, including the terminator.
            writers = before.writers[start : start + use["bytes"] + 1]
            if any(author and ":" in author for author in writers):
                cross_session += use["count"]

    result = interactive.replay(location(folder, number), on_trace=count)
    require(
        encode(result.header) == encode(slot | dict(parent=parent)),
        "series session or handoff mismatch",
    )
    world = result.worlds[0]
    task = slot["config"]
    summary = result.session_summary
    row = dict(
        index=number,
        client=slot["identity"]["profile"]["name"],
        digest=result.digest,
        seed=task["seed"],
        mode=mode,
        steps=task["steps"],
        goals=len(task["queue"]["tasks"]),
        declared=summary["declared"] if summary else None,
        reason=summary["reason"] if summary else "fixed",
        calls=stats["attempts"],
        commits=stats["commits"],
        tokens=stats["tokens"],
        fuel=stats["fuel"],
        prior_calls=stats["prior_calls"],
        cross_session_calls=cross_session,
        elapsed=result.session_elapsed,
        occupied=sum(n != 0 for n in world.cells),
    )
    checkpoint = dict(world=0, at=None, digest=result.digest, snapshot=world.snapshot())
    return row, checkpoint


def summary(meta):
    count = sum(s["steps"] for s in meta["plan"]["sessions"])
    return dict(
        ok=True,
        status="Planned",
        format=FORMAT,
        model=meta["model"],
        clients=[c["profile"]["name"] for c in meta["clients"]],
        images=[c["image"] for c in meta["clients"]],
        driver=meta["driver"],
        prompt_version=meta["prompt_version"],
        seed=meta["seed"],
        session_count=len(meta["plan"]["sessions"]),
        max_calls=count,
        max_generated_tokens=512 * count,
        graded=False,
        isolation="supervised",
    )


def replay(folder):
    folder = Path(folder)
    require(stat.S_ISDIR(folder.lstat().st_mode), "select a series directory")
    sessions = []
    parent = None
    with opened(folder / INDEX) as source:
        reader = Reader(source)
        meta = _index(reader)
        for n, slot in enumerate(slots(meta), 1):
            record = reader.take()
            mode = meta["plan"]["sessions"][n - 1]["mode"]
            row, parent = _member(folder, n, slot, parent, mode)
            require(
                encode(record) == encode(dict(index=n, digest=row["digest"])),
                "series index mismatch",
            )
            sessions.append(row)
        digest = reader.finish()
    totals = {
        key: sum(s[key] for s in sessions)
        for key in (
            "calls",
            "commits",
            "tokens",
            "fuel",
            "prior_calls",
            "cross_session_calls",
            "elapsed",
        )
    }
    return summary(meta) | dict(
        status="Verified", digest=digest, sessions=sessions, totals=totals
    )
