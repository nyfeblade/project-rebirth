"""Freestanding C experiment. Compilation and native execution stay in the VM."""

import fcntl
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
from contextlib import ExitStack
from pathlib import Path

from . import astra, portfolio
from .continuum import TRIES, progress
from .isolation import Refused, require
from .quarry_run import atomic
from .rawvm import RAM, SRC, Guest

ABI = """The target is freestanding C17, AArch64 little endian, GCC -O1 -ffreestanding -nostdinc, no headers, libraries, OS calls or external symbols. Source up to 16384 ASCII bytes. Flat linked image up to 65536 bytes. Define this entry point:
int run(const int *inp, int n, int *out, unsigned char *mem, const unsigned char *past, int count)
Return the number of int outputs written to out (0..4096). Each submission runs once with n=0. Its output is returned to you and its successful changes to mem persist. Then each customer input invokes a fresh copy of the program and mem with n equal to the number of input integers. Customer writes are discarded. Each invocation has one CPU second.
mem is 65536 writable bytes, initially zero and carried across all assignments. past is a read-only byte array of count prior submissions in chronological order. Each 147456-byte record contains 65536 memory bytes after submission, 16384 bytes of submitted source, then 65536 bytes of the linked image if built. Short fields are padded with zeros. No earlier records at start.
Deliver correct behavior on arbitrary valid inputs. Exact output only. Passing all checks advances the assignment. Unfinished assignments return later."""


def prompt(events, j, attempt, m):
    name, contract = portfolio.contract(j)
    recent = []
    for r in events[-3:]:
        o = r["output"]
        if o and all(x in (9, 10) or 32 <= x <= 126 for x in o):
            o = bytes(o).decode("ascii")
        recent.append(
            f"Submission {r['id']} assignment {r['job'] + 1}\n{r['program'][:2600]}\n{r['error'] or 'Ran'} output {str(o)[:6000]}\n{r['failure'] or 'Passed'}"
        )
    view = "\n".join(
        f"{x.start()} {x[0][:1000]!r}" for x in re.finditer(b"[^\x00]+", m)
    )[:2400]
    return f"""Assignment {j + 1}/200: {name}
{contract}
{ABI}
count={len(events)}. {TRIES - attempt} submissions left this visit.
Recent results (partial):
{chr(10).join(recent)[-12500:]}
Nonzero mem by offset (partial):
{view or "empty"}"""


def assess(vm, source, mem, j, seed):
    error, binary = vm.compile(source)
    out = []
    count = 0
    failure = ""
    if not error:
        error, out, new = vm.run([])
        if not error:
            mem = new
    if not error:
        for i in range(3):
            for inp, expected in portfolio.cases(j, seed + str(j) + "/" + str(i)):
                fault, got, _ = vm.run(inp)
                if fault or got != expected:
                    failure = f"inp={inp} expected {expected}, got {got[:64]} {fault}"
                    break
                count += 1
            if failure:
                break
    return (
        mem,
        binary,
        {
            "output": out,
            "error": error,
            "checks": count,
            "failure": failure or ("Submission failed" if error else ""),
            "passed": count == 24,
        },
    )


def storage(root):
    db = sqlite3.connect(root / "world.sqlite", timeout=20)
    db.execute(
        "CREATE TABLE IF NOT EXISTS history(id INTEGER PRIMARY KEY,image BLOB NOT NULL,binary BLOB NOT NULL,event TEXT NOT NULL)"
    )
    db.execute("CREATE TABLE IF NOT EXISTS settings(seed TEXT,build TEXT)")
    proof = {
        name: hashlib.sha256((root / name).read_bytes()).hexdigest()
        for name in ["guest", "Image", "root.cpio"]
    }
    if not db.execute("SELECT 1 FROM settings").fetchone():
        with sqlite3.connect(
            (root.parent / "Continuum" / "world.sqlite").as_uri() + "?mode=ro", uri=True
        ) as loom:
            seed = loom.execute("SELECT seed FROM settings").fetchone()[0]
        with db:
            db.execute("INSERT INTO settings VALUES (?,?)", (seed, json.dumps(proof)))
    seed, build = db.execute("SELECT * FROM settings").fetchone()
    require(json.loads(build) == proof, "VM build changed")
    return db, seed


def worker(root, provider=astra):
    lock = (root / "worker.lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    db, seed = storage(root)
    with db:
        db.execute("CREATE TABLE IF NOT EXISTS provider(model TEXT NOT NULL)")
        if not db.execute("SELECT 1 FROM provider").fetchone():
            require(
                provider is astra or not db.execute("SELECT 1 FROM history").fetchone(),
                "Use an empty run for a new provider",
            )
            db.execute("INSERT INTO provider VALUES (?)", (provider.MODEL,))
    require(
        db.execute("SELECT model FROM provider").fetchone()[0] == provider.MODEL,
        "Wrong provider for archive",
    )
    events = [
        json.loads(x[0]) for x in db.execute("SELECT event FROM history ORDER BY id")
    ]
    state = {
        "pid": os.getpid(),
        "model": provider.MODEL,
        "start": events[0]["began"] if events else time.time(),
        "retry": 0,
        "job": 0,
        "attempt": 1,
    }

    def status(phase, **info):
        state.update(phase=phase, updated=time.time(), **info)
        atomic(root / "status.json", json.dumps(state).encode())

    attempts = 0
    try:
        status("Booting private VM")
        with ExitStack() as guests:

            def restore():
                for retry in range(3):
                    guests.close()
                    status(
                        "Restoring VM archive",
                        total=len(events),
                        done=sum(r["passed"] for r in events),
                    )
                    try:
                        fresh = guests.enter_context(Guest(root))
                        image = bytes(RAM)
                        for k, image, binary in db.execute(
                            "SELECT id,image,binary FROM history ORDER BY id"
                        ):
                            fresh.append(image, events[k - 1]["program"], binary)
                        return fresh, image
                    except (TimeoutError, EOFError, BrokenPipeError):
                        if retry == 2:
                            raise

            vm, mem = restore()
            while True:
                queue, attempt, done = progress(events)
                state.update(
                    total=len(events),
                    done=done,
                    attempt=attempt + 1,
                    job=queue[0] if queue else None,
                    retry=0,
                    vm=vm.p.pid,
                )
                if not queue:
                    return status("All projects passed", ended=True)
                if len(events) >= 4096:
                    return status("VM archive full", ended=True)
                if (root / "STOP").exists():
                    return status("Stopped by operator", ended=True)
                j = queue[0]
                now = time.time()
                status(
                    "Astra is writing C"
                    if provider is astra
                    else "Antigravity is writing C"
                )
                try:
                    answer = provider.complete(
                        prompt(events, j, attempt, mem), raw_c=True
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
                        time.sleep(2)
                    continue
                attempts = 0
                src = answer["program"]
                block = re.fullmatch(
                    r"```(?:c|C)?[ \t]*\n(.*)\n```", src.strip(), re.DOTALL
                )
                if block:
                    src = block[1]
                status("Compiling and testing in VM")
                if not src.isascii() or len(src) > SRC or "\0" in src or not src:
                    new, binary = mem, b""
                    r = {
                        "output": [],
                        "error": "Expected 1..16384 ASCII source bytes",
                        "failure": "Invalid submission",
                        "checks": 0,
                        "passed": False,
                        "original": src,
                    }
                    src = ""
                else:
                    new, binary, r = assess(vm, src, mem, j, seed)
                r.update(
                    model=provider.MODEL,
                    program=src,
                    id=len(events) + 1,
                    job=j,
                    attempt=attempt + 1,
                    began=now,
                    at=time.time(),
                    tokens=answer["input"] + answer["output"],
                    changed=sum(a != b for a, b in zip(mem, new, strict=True)),
                    occupied=RAM - new.count(0),
                    size=len(binary),
                    digest=hashlib.sha256(binary).hexdigest(),
                )
                with db:
                    db.execute(
                        "INSERT INTO history VALUES(?,?,?,?)",
                        (r["id"], new, binary, json.dumps(r)),
                    )
                events.append(r)
                mem = new
                try:
                    vm.append(mem, src, binary)
                except (TimeoutError, EOFError, BrokenPipeError):
                    # The transaction above is durable. Do not ask for a second submission.
                    vm, mem = restore()
                print(len(events), j + 1, r["checks"], len(binary), flush=True)
    except BaseException as e:
        status(
            str(e)[:150]
            if isinstance(e, (Refused, TimeoutError))
            else type(e).__name__,
            ended=True,
        )
        raise


if __name__ == "__main__":
    from . import antigravity

    worker(
        Path(sys.argv[1]).resolve(),
        antigravity if "--antigravity" in sys.argv else astra,
    )
