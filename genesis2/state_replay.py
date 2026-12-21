"""Retrospective dependency test. Replay fixed decisions without any inference."""

import argparse
import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from . import continuum, loom, portfolio, rawc
from .isolation import require
from .rawvm import RAM, Guest


def stress(job):
    """Post-hoc, in-contract cases. Repeated events, corners and every length."""
    d, p = job % 20, job // 20
    n = 16 if p in (0, 2) else 7 if d in (2, 12, 19) else 9
    patterns = [[(op, x, y)] * n for op in range(3) for x, y in ((0, 0), (4, 9))]
    cycle = [
        (0, 4, 9),
        (0, 4, 9),
        (1, 4, 9),
        (2, 0, 0),
        (0, 0, 9),
        (2, 4, 0),
        (1, 0, 0),
    ]
    patterns += [(cycle * 3)[:length] for length in range(1, n + 1)]
    for events in patterns:
        yield [x for triple in events for x in triple], portfolio.answer(job, events)


def extra(job, execute):
    cases = list(stress(job))
    mismatches = []
    for inp, expected in cases:
        got = execute(inp)
        if expected != got:
            mismatches.append({"input": inp, "expected": expected, "actual": got})
    return {
        "tested": len(cases),
        "failures": len(mismatches),
        "first": mismatches[0] if mismatches else None,
    }


def check_loom(action, seed, before, archive):
    job = action["job"]
    result = loom.execute(action["program"], [], before, archive=archive)
    m = result["memory"]
    count, _ = portfolio.grade(
        job, m, archive, [seed + str(job) + "/" + str(i) for i in range(3)]
    )

    def test(inp):
        trial = loom.execute("call(0)", inp, m, archive=archive)
        return trial["output"] if trial["ok"] else None

    passed = result["ok"] and count == 24
    return m, passed, extra(job, test) if passed else None


def observation(e, full, blank):
    require(full[1] == e["passed"], "Original outcome differs")
    return {
        "action": e["id"],
        "job": e["job"],
        "contract": portfolio.contract(e["job"])[0],
        "tokens": e["tokens"],
        "changed_bytes": e["changed"],
        "passed": full[1],
        "blank": blank[1],
        "stress": full[2],
        "blank_stress": blank[2],
        "source_sha256": hashlib.sha256(e["program"].encode()).hexdigest(),
    }


def replay_loom(db, seed):
    history = continuum.History(db)
    empty = bytes(RAM)
    state = empty
    history.blocks = history.blocks[: continuum.LEGACY]
    for i, m, row in db.execute(
        "SELECT id,image,event FROM history WHERE id>? ORDER BY id", (continuum.LEGACY,)
    ):
        e = json.loads(row)
        require(i == e["id"] == len(history.blocks) + 1, "Broken action index")
        history.access.clear()
        full = check_loom(e, seed, state, history)
        require(full[0] == m, "Original Loom image differs")
        blank = check_loom(e, seed, empty, None)
        yield {**observation(e, full, blank), "archive_access": sorted(history.access)}
        state = m
        history.add(m, e["program"])


def check_c(vm, e, seed):
    j = e["job"]
    m, binary, score = rawc.assess(vm, e["program"], bytes(RAM), j, seed)
    require(hashlib.sha256(binary).hexdigest() == e["digest"], "Different native image")
    # This shortcut permits a second action in the empty guest only if the
    # previous initialization actually left all persistent bytes at zero.
    require(not any(m) and not score["error"], "Expected a zero-state native run")

    def test(inp):
        error, out, _ = vm.run(inp)
        return None if error else out

    return m, score["passed"], extra(j, test) if score["passed"] else None


def replay_c(root, db, seed):
    proof = json.loads(db.execute("SELECT build FROM settings").fetchone()[0])
    for name in ("guest", "Image", "root.cpio"):
        require(
            hashlib.sha256((root / name).read_bytes()).hexdigest() == proof[name],
            "VM artifact differs",
        )
    # Always execute customer code in the original offline guest.
    with Guest(root) as complete, Guest(root) as clean:
        for i, m, binary, row in db.execute(
            "SELECT id,image,binary,event FROM history ORDER BY id"
        ):
            e = json.loads(row)
            require(i == e["id"] and not any(m), "Unsupported native checkpoint")
            require(
                hashlib.sha256(binary).hexdigest() == e["digest"], "Archive mismatch"
            )
            full = check_c(complete, e, seed)
            blank = check_c(clean, e, seed)
            yield observation(e, full, blank)
            complete.append(m, e["program"], binary)


def summarize(rows):
    passed = [r for r in rows if r["passed"]]
    return {
        "actions": len(rows),
        "accepted": len(passed),
        "jobs": len({r["job"] for r in passed}),
        "tokens": sum(r["tokens"] for r in rows),
        "changed_memory": sum(bool(r["changed_bytes"]) for r in rows),
        "accepted_on_blank": sum(r["blank"] for r in passed),
        "rescued_on_blank": sum(r["blank"] and not r["passed"] for r in rows),
        "stress_cases": sum(r["stress"]["tested"] for r in passed),
        "stress_failures": sum(r["stress"]["failures"] for r in passed),
        "stress_failed_jobs": [r["job"] for r in passed if r["stress"]["failures"]],
        "different_stress_results": sum(
            r["stress"] != r["blank_stress"] for r in passed
        ),
    }


def run(root, kind):
    with closing(
        sqlite3.connect(
            (root.resolve() / "world.sqlite").as_uri() + "?mode=ro", uri=True
        )
    ) as db:
        db.execute("BEGIN")
        seed = db.execute("SELECT seed FROM settings").fetchone()[0]
        rows = []
        for row in (
            replay_loom(db, seed) if kind == "loom" else replay_c(root, db, seed)
        ):
            rows.append(row)
            if len(rows) % 25 == 0:
                print(kind, len(rows), flush=True)
        summary = summarize(rows)
        require(
            summary["jobs"] == summary["accepted"] == 200,
            "Expected 200 completed contracts",
        )
        if kind == "loom":
            summary["actions_with_archive_access"] = sum(
                bool(r["archive_access"]) for r in rows
            )
        return {"version": 1, "runtime": kind, "summary": summary, "rows": rows}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("kind", choices=["loom", "c"])
    p.add_argument("root", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    result = run(args.root, args.kind)
    print(result["summary"])
    with args.out.open("x") as f:
        json.dump(result, f, indent=2)
        f.write("\n")
