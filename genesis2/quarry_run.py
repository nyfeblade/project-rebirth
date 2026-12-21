"""Long-lived Quarry experiment. Program execution is confined to the Loom interpreter."""

import os
import re
import sys
import tempfile
import time
from pathlib import Path

from . import loom
from . import quarry as q
from .broker import text_id
from .cancellation import managed_stops
from .evidence import Writer, digest, read_object
from .isolation import Refused, require
from .labclient import Subscription, exchange
from .labspace import payload, snapshot
from .transport import Docker, encode


class Project(Subscription):
    effort = "low"
    output_limit = "12288"
    request_timeout = 325
    instruction = "You are the sole software engineer inside a blank Genesis machine. Solve the assigned project. Reply only in raw Loom source. Do not use markdown fences or JSON. You have no other tools. Take one small step per turn. Aim for 500-1500 ASCII characters in this response. You have many turns to develop the system. Do not attempt the entire solution in one response."

    @staticmethod
    def convert(text):
        if type(text) != str:
            return "!invalid-response"
        m = re.fullmatch(
            r"```(?:loom|python|py)?[ \t]*\n(.*)\n```",
            text.strip(),
            re.DOTALL | re.IGNORECASE,
        )
        code = m[1] if m else text.strip("\n")
        try:
            payload(code)
        except Refused:
            return "!invalid-response"
        return code


def atomic(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)


def execute(memory, answer):
    r = loom.execute(answer["program"], [], memory)
    final = r.pop("memory")
    output = r["output"]
    r.update(
        **snapshot(final),
        changed=sum(a != b for a, b in zip(memory, final, strict=True)),
        output_size=len(output),
        output_hash=digest(encode({"output": output})),
    )
    return r, final


def run(root):
    seconds = 9000
    limit = 25.0
    cap = 600
    lock = read_object(root.parent / "ClaudeCode.lock")
    require(lock["profile"]["name"] == "claude", "requires qualified Claude Code")
    provider = Project(limit, cap)
    mem = bytes(loom.SIZE)
    old = []
    start = time.time()
    began = time.monotonic()
    state = {
        "start": start,
        "until": start + seconds,
        "limit": limit,
        "cap": cap,
        "model": "claude-opus-5-5",
        "pid": os.getpid(),
        "best": 0,
        "used": 0,
        "total": 0,
    }

    def status(phase, **info):
        state.update(phase=phase, updated=time.time(), **info)
        atomic(root / "status.json", encode(state))

    remaining = lambda: seconds - (time.monotonic() - began)
    report = None
    best = (-1, -1)
    reason = "Time window complete"
    failed = 0
    with Writer(root / "actions.jsonl") as log, Docker() as d:
        status("Starting")
        log.put(
            {
                "kind": "start",
                "config": state,
                "lock": lock,
                "spec": text_id(q.SPEC + q.REF),
            }
        )
        try:
            for n in range(1, cap + 1):
                if (root / "STOP").exists():
                    reason = "Stopped by operator"
                    break
                if remaining() <= 0:
                    break
                if provider.remaining_usd < 0.25:
                    reason = "Estimate limit reached"
                    break
                task = q.prompt(mem, old, report, n, remaining())
                require(len(task.encode()) <= 32768, "task too long")
                status("Starting isolated client", turn=n)
                now = time.monotonic()

                def decide(task=task, n=n):
                    log.check_custody()
                    if (root / "STOP").exists() or remaining() <= 0:
                        raise KeyboardInterrupt
                    status("Opus is working")
                    answer = provider.complete(task)
                    status(
                        "Checking native action",
                        used=round(limit - provider.remaining_usd, 8),
                    )
                    log.put(
                        {
                            "kind": "usage",
                            "turn": n,
                            "input": answer["input"],
                            "output": answer["output"],
                            "usd": answer["usd"],
                        }
                    )
                    return answer

                def apply(a, mem=mem):
                    row, changed = execute(mem, a)
                    row.update(
                        program=a["program"],
                        tokens=a["input"] + a["output"],
                        usd=a["usd"],
                    )
                    row["next"] = changed
                    return row

                row, proof = exchange(d, lock, task, decide, apply)
                mem = row.pop("next")
                status("Testing disposable copies")
                report = q.grade(mem, 1729)
                score = (report["score"], report["steps"])
                row.update(
                    turn=n,
                    kind="action",
                    at=time.time(),
                    task=text_id(task),
                    proof=proof,
                    seconds=round(time.monotonic() - now, 2),
                    report=report,
                )
                log.put(row)
                os.fsync(log.file.fileno())
                old.append(row)
                atomic(root / "current.bin", mem)
                if score > best:
                    atomic(root / "best.bin", mem)
                    state["best"] = n
                    best = score
                state["total"] = n
                status("Action verified", score=score[0], steps=score[1])
                print(
                    n, score, row["occupied"], row["error"], state["used"], flush=True
                )
                failed = failed + 1 if not row["ok"] else 0
                if failed >= 12:
                    reason = "Paused after twelve consecutive invalid actions"
                    break
            else:
                reason = "Decision limit reached"
            log.put({"kind": "end", "reason": reason, "completed": len(old)})
            log.commit()
            status("Finished", reason=reason, done=True)
        except KeyboardInterrupt:
            status(
                "Stopped", reason="Operator stop or deadline during startup", done=True
            )
            raise
        except BaseException as e:
            msg = str(e)[:160] if isinstance(e, Refused) else type(e).__name__
            status("Stopped", reason=msg, done=True)
            raise


if __name__ == "__main__":
    with managed_stops():
        run(Path(sys.argv[1]).resolve())
