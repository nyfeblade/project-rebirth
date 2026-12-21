"""Measure runtime dependence in a saved portfolio without invoking an agent."""

import hashlib
import json
import sqlite3
from contextlib import ExitStack, closing

from genesis2 import continuum, rawc, state_replay
from genesis2.isolation import require
from genesis2.quarry_run import atomic
from genesis2.rawvm import RAM

from . import guest


def audit(root, cfg, docker):
    kind = cfg["experiment"]
    require(kind in ("loom", "raw-c"), "Reset audit needs a Loom or raw C portfolio")
    rows = []
    seed = cfg["seed"]
    empty = bytes(RAM)
    archive = continuum.History()
    previous = empty
    with (
        closing(
            sqlite3.connect(
                (root / "world.sqlite").resolve().as_uri() + "?mode=ro", uri=True
            )
        ) as db,
        ExitStack() as stack,
    ):
        if kind == "raw-c":
            image = guest.identify(docker, "c")
            require(image == cfg["image"], "Mismatched audit machine")
            live = stack.enter_context(guest.LinuxGuest(docker, image))
            clean = stack.enter_context(ExitStack())
            test = None
        for i, m, binary, row in db.execute(
            "SELECT id,image,binary,event FROM history ORDER BY id"
        ):
            e = json.loads(row)
            require(e["id"] == i == 1 + len(rows), "Broken action index")
            if kind == "loom":
                archive.access.clear()
                full = state_replay.check_loom(e, seed, previous, archive)
                reset = state_replay.check_loom(e, seed, empty, None)
                require(
                    full[0] == m and full[1] == e["passed"], "Loom history mismatch"
                )
                archive.add(m, e["program"])
                blank = reset[1]
            else:
                if test is None:
                    test = clean.enter_context(guest.LinuxGuest(docker, image))
                source = e["program"]
                saved, code, score = rawc.assess(live, source, previous, e["job"], seed)
                fresh, other, trial = rawc.assess(test, source, empty, e["job"], seed)
                require(
                    saved == m
                    and code == other == binary
                    and score["passed"] == e["passed"],
                    "C history mismatch",
                )
                live.append(saved, source, code)
                blank = trial["passed"]
                if fresh != empty:
                    clean.close()
                    test = None
            rows.append(
                {
                    "id": i,
                    "job": e["job"],
                    "passed": e["passed"],
                    "blank": blank,
                    "source_sha256": hashlib.sha256(e["program"].encode()).hexdigest(),
                }
            )
            previous = m
    summary = {
        "actions": len(rows),
        "passed": sum(r["passed"] for r in rows),
        "retained": sum(r["passed"] and r["blank"] for r in rows),
        "lost": sum(r["passed"] and not r["blank"] for r in rows),
        "rescued": sum(not r["passed"] and r["blank"] for r in rows),
    }
    require(rows, "No committed actions")
    atomic(
        root / "Audit.json",
        json.dumps(
            {"protocol": cfg["protocol"], "summary": summary, "rows": rows}, indent=2
        ).encode(),
    )
    print(json.dumps(summary))
