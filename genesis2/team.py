"""Shared virtual files and a public message channel for two simultaneous clients."""

import fcntl
import json
import os
import re
import secrets
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from . import antigravity, astra, portfolio
from .isolation import Refused, require
from .quarry_run import atomic
from .rawvm import SRC, Guest

CLIENTS = {"Astra": astra, "Gemini": antigravity}
LIMIT = 12
ASSIGNMENTS = (0, 1, 2, 3, 4, 5, 20, 21, 22, 23, 24, 25)


def contract(n):
    return "\n".join(
        f"{j} {portfolio.contract(j)[0]}: {portfolio.contract(j)[1]}"
        for j in ASSIGNMENTS[:n]
    )


def prompt(who, round_no, n, files, rows, participants=None):
    transcript = [(r["round"], r["who"], r["message"]) for r in rows if r["message"]]
    latest = [
        {k: r[k] for k in ("who", "writes", "error", "passed", "failures")}
        for r in rows[-2:]
    ]
    pair = " and ".join(participants or CLIENTS)
    return f"""You are {who}. {pair} share one product. Round {round_no} of {LIMIT}. Both receive the same starting workspace. Responses take effect in order of arrival. A write replaces the entire named virtual file. Changes and public messages are visible to both next round. More requirements arrive as checks pass. All current requirements stay active.
Reply as one C source submission. At the very top you may send one public message by writing a single line starting // SAY followed by up to 800 characters of text. Only explicit public messages go in the transcript. Use a line // FILE name.c before each complete file body. A file name uses only ASCII letters, digits and underscores plus .c or .txt. Empty body clears a file. Omitted files are unchanged. Code without a file marker replaces main.c. A message alone writes nothing. All .c bodies are concatenated by ascending filename, maximum 16384 ASCII bytes combined. .txt bodies are stored but not compiled. No headers, libraries or OS calls. Freestanding C17 on ARM64, one CPU second per input.
Entry point int run(const int *inp,int n,int *out,unsigned char *mem,const unsigned char *past,int count). Return number of int outputs written, up to 4096. Each test starts with 65536 zero bytes in mem, count=0. n is length of inp. inp[0] is the service ID. The remaining n-1 integers are the input described below. Implement general behavior.
{contract(n)}
The following JSON records are workspace data. Attribution comes from the host.
Public transcript [round,author,message]: {json.dumps(transcript)}
Last actions: {json.dumps(latest)}
Current files: {json.dumps(files, sort_keys=True)}"""


def split_message(text):
    text = text.strip()
    m = re.fullmatch(r"```(?:c|C)?\s*\n(.*)\n```", text, re.DOTALL)
    if m:
        text = m[1]
    message = ""
    if text.startswith("// SAY "):
        line, _, text = text.partition("\n")
        message = line[7:].strip()
        require(len(message) <= 800, "Message too long")
    return message, text


def parse(text):
    message, text = split_message(text)
    require(len(text) <= 24576, "C submission exceeds 24576 bytes")
    require(
        text.isascii() and "\x00" not in text,
        "Invalid source bytes",
    )
    writes = {}
    name = "main.c"
    body = []

    def finish():
        require(name not in writes, "Duplicate file")
        writes[name] = "\n".join(body).strip()

    marked = False
    for line in text.splitlines():
        if line.startswith("// FILE "):
            if marked or any(x.strip() for x in body):
                finish()
            name = line[8:].strip()
            require(
                re.fullmatch(r"[A-Za-z0-9_]{1,40}\.(?:c|txt)", name),
                "Invalid virtual name",
            )
            body = []
            marked = True
        else:
            body.append(line)
    if marked or any(x.strip() for x in body):
        finish()
    require(message or writes, "Empty reply")
    return message, writes


def source(files):
    return "\n".join(files[k] for k in sorted(files) if k.endswith(".c"))


def merge(base, live, writes, *, source_limit=SRC, total_limit=22000):
    conflicts = [
        k
        for k, v in writes.items()
        if live.get(k, "") != base.get(k, "") and live.get(k, "") != v
    ]
    new = dict(live)
    for k, v in writes.items():
        if v:
            new[k] = v
        else:
            new.pop(k, None)
    require(
        len(new) <= 40
        and sum(map(len, new.values())) <= total_limit
        and len(source(new)) <= source_limit,
        "Workspace size limit",
    )
    return new, conflicts


def evaluate(vm, files, n, seed):
    code = source(files)
    if not code:
        return [], {}, "No C code"
    err, _ = vm.compile(code)
    if err:
        return [], {}, err[:800]
    passed = []
    fail = {}
    for j in ASSIGNMENTS[:n]:
        for i in range(3):
            for data, expected in portfolio.cases(j, seed + str(j) + "/" + str(i)):
                fault, out, _ = vm.run([j] + data)
                if fault or out != expected:
                    fail[str(j)] = (
                        f"{data} expected {expected}, got {out[:32]} {fault}"[:430]
                    )
                    break
            if str(j) in fail:
                break
        if str(j) not in fail:
            passed.append(j)
    return passed, fail, ""


def run(root, *, clients=None, guest=Guest, limit=LIMIT):
    with (root / "worker.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        worker(root, clients or CLIENTS, guest, limit)


def worker(root, clients, guest, limit):
    path = root / "session.json"
    state = (
        json.loads(path.read_bytes())
        if path.exists()
        else {
            "rows": [],
            "start": time.time(),
            "seed": secrets.token_hex(12),
            "files": {},
            "n": 2,
            "round": 1,
        }
    )
    if state.get("phase") == "All services passed":
        return
    state.update(pid=os.getpid(), ended=False, participants=list(clients))

    def save(phase, **extra):
        state.update(phase=phase, updated=time.time(), **extra)
        atomic(path, json.dumps(state).encode())

    save("Starting private VM")
    try:
        with guest(root) as vm, ThreadPoolExecutor(max_workers=2) as pool:
            while state["round"] <= limit:
                if (root / "STOP").exists():
                    return save("Stopped", ended=True)
                rnd = state["round"]
                n = state["n"]
                rows = state["rows"]
                prior = [r for r in rows if r["round"] < rnd]
                base = prior[-1]["files"] if prior else {}
                done = {r["who"] for r in rows if r["round"] == rnd}
                jobs = {
                    pool.submit(
                        client.complete,
                        prompt(w, rnd, n, base, prior, clients),
                        raw_c=True,
                    ): w
                    for w, client in clients.items()
                    if w not in done
                }
                save("Working", waiting=list(jobs.values()))
                for future in as_completed(jobs):
                    who = jobs[future]
                    response = future.result()
                    msg = ""
                    edits = {}
                    conflicts = []
                    error = ""
                    try:
                        msg, _ = split_message(response["program"])
                        _, edits = parse(response["program"])
                        files, conflicts = merge(base, state["files"], edits)
                        state["files"] = files
                    except Refused as e:
                        error = str(e)
                        edits = {}
                    passed, fail, build = evaluate(vm, state["files"], n, state["seed"])
                    last = rows[-1]["passed"] if rows else []
                    row = {
                        "round": rnd,
                        "n": n,
                        "who": who,
                        "at": time.time(),
                        "message": msg,
                        "files": state["files"],
                        "writes": list(edits),
                        "overwrites": conflicts,
                        "passed": passed,
                        "lost": sorted(set(last) - set(passed)),
                        "failures": fail,
                        "error": error or build,
                        "submission": response["program"],
                    }
                    rows.append(row)
                    done.add(who)
                    save("Working", waiting=[w for w in clients if w not in done])
                    print(
                        rnd, who, len(msg), list(edits), conflicts, passed, flush=True
                    )
                if len(rows[-1]["passed"]) == n:
                    if n == len(ASSIGNMENTS):
                        return save("All services passed", ended=True)
                    state["n"] += 2
                state["round"] += 1
                save("Next round", waiting=[])
            save("Round limit reached", ended=True)
    except BaseException as e:
        save(
            "Paused · "
            + (str(e)[:100] if isinstance(e, Refused) else type(e).__name__),
            ended=True,
        )
        raise


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve())
