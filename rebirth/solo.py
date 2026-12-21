"""Cold-start solo workloads. Only committed actions enter the next request."""

import hashlib
import json
import os
import sqlite3
import time
from contextlib import closing, nullcontext

from genesis2 import continuum, loom, portfolio, quarry, quarry_run, rawc
from genesis2.isolation import require


def load_rows(root):
    path = root / "world.sqlite"
    if not path.exists():
        return []
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        return [
            json.loads(row[0])
            for row in db.execute("SELECT event FROM history ORDER BY id")
        ]


def run(root, config, agent, limit, vm):
    kind = config["experiment"]
    is_c = kind == "raw-c"
    sql = kind == "quarry"
    with closing(sqlite3.connect(root / "world.sqlite")) as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS history(id INTEGER PRIMARY KEY,image BLOB NOT NULL,binary BLOB NOT NULL,event TEXT NOT NULL)"
        )
        db.execute("CREATE TABLE IF NOT EXISTS settings(seed TEXT NOT NULL)")
        if not db.execute("SELECT 1 FROM settings").fetchone():
            with db:
                db.execute("INSERT INTO settings VALUES(?)", (config["seed"],))
        rows = load_rows(root)
        previous = db.execute(
            "SELECT image FROM history ORDER BY id DESC LIMIT 1"
        ).fetchone()
        memory = previous[0] if previous else bytes(loom.SIZE)
        archive = continuum.History()
        state = {
            "start": config["start"],
            "pid": os.getpid(),
            "participant": agent.name,
            "model": agent.name,
            "portable": True,
            "limit": limit,
            "total": len(rows),
            "best": 0,
        }

        def save(phase, ended=False):
            state.update(phase=phase, updated=time.time(), ended=ended)
            if sql:
                state.update(done=ended, reason=phase, turn=len(rows) + 1)
                if rows:
                    state["best"] = max(
                        rows, key=lambda r: (r["report"]["score"], r["report"]["steps"])
                    )["turn"]
            else:
                jobs, retry, done = continuum.progress(rows)
                state.update(
                    done=done, job=jobs[0] if jobs else None, attempt=retry + 1
                )
            quarry_run.atomic(root / "status.json", json.dumps(state).encode())

        save("Starting")
        try:
            with vm(root) if is_c else nullcontext() as machine:
                for i, old, binary in db.execute(
                    "SELECT id,image,binary FROM history ORDER BY id"
                ):
                    require(
                        len(rows) >= i and rows[i - 1]["id"] == i,
                        "Inconsistent history",
                    )
                    if is_c:
                        machine.append(old, rows[i - 1]["program"], binary)
                    elif not sql:
                        archive.add(old, rows[i - 1]["program"])
                while len(rows) < limit:
                    if (root / "STOP").exists():
                        return save("Stopped", True)
                    index = len(rows) + 1
                    if sql:
                        report = rows[-1]["report"] if rows else None
                        prompt = quarry.prompt(
                            memory, rows, report, index, None, action_limit=limit
                        )
                    else:
                        jobs, attempt, _ = continuum.progress(rows)
                        if not jobs:
                            return save("All projects passed", True)
                        job = jobs[0]
                        prompt = (
                            rawc.prompt(rows, job, attempt, memory)
                            + "\nReply with one raw C17 program. No Markdown or explanation."
                            if is_c
                            else continuum.prompt(job, attempt, memory, rows, legacy=0)
                        )
                    save("Waiting for " + agent.name)
                    start = time.time()
                    reply = agent.complete(prompt, raw_c=is_c)
                    code = reply["program"]
                    binary = b""
                    save("Evaluating")
                    if sql:
                        result, new = quarry_run.execute(memory, reply)
                        result.update(
                            report=quarry.grade(new, 1729),
                            turn=index,
                            seconds=round(time.time() - start, 3),
                        )
                    elif is_c:
                        require(
                            code.isascii() and 0 < len(code) <= rawc.SRC,
                            "Expected C source up to 16384 bytes",
                        )
                        new, binary, result = rawc.assess(
                            machine, code, memory, job, config["seed"]
                        )
                        result.update(
                            size=len(binary), digest=hashlib.sha256(binary).hexdigest()
                        )
                    else:
                        require(
                            code.isascii() and len(code) <= 4096,
                            "Expected Loom source up to 4096 bytes",
                        )
                        result = continuum.apply(memory, archive, reply)
                        new = result.pop("memory")
                        archive.access.clear()
                        count, fail = portfolio.grade(
                            job,
                            new,
                            archive,
                            [
                                config["seed"] + str(job) + "/" + str(i)
                                for i in range(3)
                            ],
                        )
                        result.update(
                            passed=result["ok"] and count == 24,
                            checks=count,
                            failure=fail,
                            customer_reads=sorted(archive.access),
                        )
                    if not sql:
                        result.update(job=job, attempt=attempt + 1)
                    result.update(
                        id=index,
                        at=time.time(),
                        began=start,
                        program=code,
                        input=reply["input"],
                        output_tokens=reply["output"],
                        tokens=reply["input"] + reply["output"],
                        occupied=loom.SIZE - new.count(0),
                        changed=sum(a != b for a, b in zip(memory, new, strict=True)),
                    )
                    with db:
                        db.execute(
                            "INSERT INTO history VALUES(?,?,?,?)",
                            (index, new, binary, json.dumps(result)),
                        )
                    memory = new
                    rows.append(result)
                    state["total"] = len(rows)
                    save("Committed")
                    print(
                        "action",
                        index,
                        "score",
                        result["report"]["score"]
                        if sql
                        else str(result["checks"]) + "/24",
                        flush=True,
                    )
                    if is_c:
                        machine.append(new, code, binary)
                    elif not sql:
                        archive.add(new, code)
                save(
                    "All projects passed"
                    if not sql and not continuum.progress(rows)[0]
                    else "Action limit reached",
                    True,
                )
        except BaseException as error:
            save("Paused · " + type(error).__name__, True)
            raise
