"""Read-only observer for the continuing Codex run."""

import fcntl
import json
import os
import plistlib
import sqlite3
import sys
import time
from pathlib import Path

from .continuum import LEGACY, atomic
from .lab import preview
from .portfolio import contract
from .watch import Watch


def page(data=None, raw=False):
    def js(obj):
        return json.dumps(obj, ensure_ascii=True, separators=(",", ":")).replace(
            "<", r"\u003c"
        )

    return (
        Path(__file__)
        .with_name("continuum.html")
        .read_text()
        .replace("/*RAW*/false", "true" if raw else "false")
        .replace("/*JOBS*/[]", js([contract(j) for j in range(200)]))
        .replace("/*DATA*/null", js(data))
        .encode()
    )


def observe(root, raw=False):
    lock = (root / "observer.lock").open("a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        preview(plistlib.loads((root / "Watch.webloc").read_bytes())["URL"])
        return
    db = sqlite3.connect((root / "world.sqlite").as_uri() + "?mode=ro", uri=True)
    with Watch() as w:
        w.html = page(raw=raw)
        atomic(root / "Watch.webloc", plistlib.dumps({"URL": w.url}))
        print(w.url, flush=True)
        rows = []
        last = None
        stored = -1
        stored_end = None
        until = None
        while True:
            s = json.loads((root / "status.json").read_bytes())
            if not s.get("ended"):
                try:
                    os.kill(s["pid"], 0)
                except ProcessLookupError:
                    s.update(phase="Worker exited", ended=True)
            for (event,) in db.execute(
                "SELECT event FROM history WHERE id>? ORDER BY id",
                ((0 if raw else LEGACY) + len(rows),),
            ):
                r = json.loads(event)
                r.pop("proof", None)
                r.pop("original", None)
                rows.append(r)
                w.emit(r)
            if last != s:
                w.emit(s)
                last = s
                until = time.time() + 600 if s.get("ended") else None
            if len(rows) != stored or (s.get("ended") and stored_end != s):
                atomic(root / "Replay.html", page(rows + [s], raw=raw))
                stored = len(rows)
                stored_end = s
            if until and time.time() > until:
                return
            time.sleep(1)


if __name__ == "__main__":
    observe(Path(sys.argv[1]).resolve(), raw="--raw" in sys.argv)
