"""A single continuing Loom world, driven by isolated Codex turns."""

import fcntl
import json
import os
import re
import secrets
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

from . import astra, loom, portfolio
from .isolation import Refused, require
from .labclient import exchange
from .quarry import REF
from .quarry_run import atomic
from .transport import Docker

SIZE = 65536
STRIDE = SIZE + 4096
LEGACY = 104
TRIES = 24


def connect(root):
    db = sqlite3.connect(root / "world.sqlite", timeout=20)
    db.execute(
        "CREATE TABLE IF NOT EXISTS history(id INTEGER PRIMARY KEY, image BLOB NOT NULL, event TEXT NOT NULL)"
    )
    db.execute("CREATE TABLE IF NOT EXISTS settings(seed TEXT NOT NULL)")
    if not db.execute("SELECT 1 FROM settings").fetchone():
        with db:
            db.execute("INSERT INTO settings VALUES (?)", (secrets.token_hex(16),))
            m = bytes(SIZE)
            with (root.parent / "Quarry" / "actions.jsonl").open() as f:
                for line in f:
                    r = json.loads(line)["event"]
                    if r.get("kind") != "action":
                        continue
                    m = loom.execute(r["program"], [], m)["memory"]
                    import hashlib

                    require(
                        hashlib.sha256(m).hexdigest() == r["memory_sha256"],
                        "Quarry checkpoint mismatch",
                    )
                    db.execute(
                        "INSERT INTO history VALUES(?,?,?)",
                        (r["turn"], m, json.dumps({"program": r["program"]})),
                    )
            require(
                db.execute("SELECT count(*) FROM history").fetchone()[0] == LEGACY,
                "Incomplete Quarry history",
            )
    return db


class History:
    def __init__(self, db=None):
        self.blocks = []
        self.access = set()
        if db is None:
            return
        for i, m, event in db.execute("SELECT * FROM history ORDER BY id"):
            require(i == len(self.blocks) + 1, "Missing history")
            self.add(m, json.loads(event)["program"])

    def add(self, m, code):
        self.blocks.append(m + code.encode("ascii").ljust(4096, b"\0"))

    def __call__(self, a, n):
        i, offset = divmod(a - SIZE, STRIDE)
        if not 0 <= i < len(self.blocks) or offset + n > STRIDE:
            return None
        self.access.add(i + 1)
        return self.blocks[i][offset : offset + n]


def progress(events):
    queue = list(range(200))
    attempt = 0
    done = 0
    for e in events:
        require(queue[0] == e["job"], "Invalid project sequence")
        attempt += 1
        if e["passed"] or attempt >= TRIES:
            j = queue.pop(0)
            if e["passed"]:
                done += 1
            else:
                queue.append(j)
            attempt = 0
    return queue, attempt, done


def prompt(j, attempt, m, events, *, legacy=LEGACY):
    name, contract = portfolio.contract(j)
    intro = (
        f"Actions 1..{legacy} belong to Quarry, an earlier project. " if legacy else ""
    )
    header = f"""Assignment {j + 1} of 200. {name}
{contract}
Deliver a general solution for arbitrary valid input. Each customer invokes call(0) on a fresh copy of your current memory with their input list. Only exact integer outputs count. Engineering actions have empty inp. You have {TRIES - attempt} actions remaining in this visit. Passing all checks moves to the next assignment. Unfinished assignments return later. Working memory carries forward unchanged across assignments.
{REF}
Additional read-only addresses for get and read: for action id t from 1 through {legacy + len(events)}, starting at 65536+(t-1)*69632, the first 65536 bytes are memory after that action and the next 4096 bytes are its submitted source padded with zero bytes. No read may cross a block. {intro}Your first working image starts empty. Action {legacy + len(events) + 1} is next.
Reply with one raw Loom program, ASCII only, at most 4096 bytes. No Markdown.
"""
    history = []
    for r in events[-3:]:
        out = r["output"]
        if out and all(v in (9, 10) or 32 <= v < 127 for v in out):
            out = bytes(out).decode("ascii")
        history.append(
            f"Action {r['id']} project {r['job'] + 1}: {r['program'][:650]}\n{r['error'] or 'Committed'} output {str(out)[:4096]}\n{r['failure'] or 'Accepted'}"
        )
    chunks = [
        f"{a.start()}..{a.end() - 1} {ascii(a[0].decode('latin1'))[:4098]}"
        for a in re.finditer(b"[^\0]+", m)
    ]
    view = "\n".join(chunks)
    if len(view) > 8000:
        view = view[:5600] + "\n...partial...\n" + view[-2400:]
    return (
        header
        + "Recent results:\n"
        + "\n".join(history)[-7500:]
        + "\nCurrent nonzero memory by address:\n"
        + (view or "empty")
    )


def apply(m, archive, a):
    archive.access.clear()
    r = loom.execute(a["program"], [], m, archive=archive)
    r.update(
        program=a["program"],
        tokens=a["input"] + a["output"],
        changed=sum(x != y for x, y in zip(m, r["memory"], strict=True)),
        reads=sorted(archive.access),
    )
    return r


def worker(root):
    lockfile = (root / "worker.lock").open("a")
    fcntl.flock(lockfile, fcntl.LOCK_EX | fcntl.LOCK_NB)
    db = connect(root)
    seed = db.execute("SELECT seed FROM settings").fetchone()[0]
    archive = History(db)
    events = [
        json.loads(x[0])
        for x in db.execute(
            "SELECT event FROM history WHERE id>? ORDER BY id", (LEGACY,)
        )
    ]
    mem = archive.blocks[-1][:SIZE] if events else bytes(SIZE)
    lock = json.loads((root / "codex.lock").read_bytes())
    require(lock["profile"]["name"] == "codex", "Codex client required")
    state = {
        "pid": os.getpid(),
        "model": astra.MODEL,
        "start": events[0]["began"] if events else time.time(),
        "retry": 0,
    }

    def status(phase, **info):
        state.update(phase=phase, updated=time.time(), **info)
        atomic(root / "status.json", json.dumps(state).encode())

    attempts = 0
    try:
        with Docker() as d:
            while True:
                queue, attempt, done = progress(events)
                state.update(
                    total=len(events),
                    done=done,
                    attempt=attempt + 1,
                    job=queue[0] if queue else None,
                    retry=0,
                )
                if not queue:
                    return status("All projects passed", ended=True)
                if (root / "STOP").exists():
                    return status("Stopped by operator", ended=True)
                j = queue[0]
                now = time.time()
                task = prompt(j, attempt, mem, events)
                require(len(task.encode()) <= 32768, "Prompt too long")
                status("Starting isolated Codex")

                def decide(task=task):
                    status("Astra is working")
                    return astra.complete(task)

                try:
                    r, proof = exchange(
                        d, lock, task, decide, lambda a, m=mem: apply(m, archive, a)
                    )
                except (astra.Throttle, TimeoutError, subprocess.TimeoutExpired) as exc:
                    attempts += 1
                    delay = (
                        min(3600, 900 * attempts)
                        if isinstance(exc, astra.Throttle)
                        else 90
                    )
                    if not isinstance(exc, astra.Throttle) and attempts > 3:
                        raise
                    status(
                        "Account limit · waiting"
                        if isinstance(exc, astra.Throttle)
                        else "Timeout · waiting",
                        retry=time.time() + delay,
                    )
                    while time.time() < state["retry"] and not (root / "STOP").exists():
                        time.sleep(3)
                    continue
                attempts = 0
                new = r.pop("memory")
                status("Testing disposable copies")
                archive.access.clear()
                count, failure = portfolio.grade(
                    j, new, archive, [seed + str(j) + "/" + str(i) for i in range(3)]
                )
                r.update(
                    id=len(archive.blocks) + 1,
                    job=j,
                    began=now,
                    at=time.time(),
                    attempt=attempt + 1,
                    proof=proof,
                    passed=r["ok"] and count == 24,
                    checks=count,
                    failure=failure,
                    customer_reads=sorted(archive.access),
                    occupied=SIZE - new.count(0),
                )
                with db:
                    db.execute(
                        "INSERT INTO history VALUES(?,?,?)",
                        (r["id"], new, json.dumps(r)),
                    )
                events.append(r)
                archive.add(new, r["program"])
                mem = new
                print(len(events), j + 1, count, r["error"], flush=True)
    except BaseException as e:
        status(str(e)[:150] if isinstance(e, Refused) else type(e).__name__, ended=True)
        raise


if __name__ == "__main__":
    worker(Path(sys.argv[1]).resolve())
