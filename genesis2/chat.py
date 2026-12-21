"""Read-only Project Rebirth channel. Expose only public messages and session status."""

import fcntl
import json
import os
import plistlib
import sys
import time
from pathlib import Path

from .lab import preview
from .quarry_run import atomic
from .watch import Watch


def snapshot(root):
    sessions = []
    for folder in [root, *root.parent.glob("Team-*")]:
        path = folder / "session.json"
        if folder.is_symlink() or path.is_symlink() or not path.is_file():
            continue
        try:
            data = json.loads(path.read_bytes())
            msgs = [
                {k: r[k] for k in ("round", "who", "message", "at")}
                for r in data["rows"]
                if r["message"]
            ]
            ended = data["ended"]
            phase = data["phase"]
            if not ended:
                try:
                    os.kill(data["pid"], 0)
                except ProcessLookupError:
                    ended = True
                    phase = "Interrupted"
            sessions.append(
                {
                    "name": folder.name,
                    "start": data["start"],
                    "ended": ended,
                    "phase": phase,
                    "updated": data["updated"],
                    "messages": msgs,
                }
            )
        except (ValueError, KeyError, TypeError, FileNotFoundError):
            continue
    return sorted(sessions, key=lambda s: s["start"])


def page(data=None):
    payload = json.dumps(data, ensure_ascii=True).replace("<", r"\u003c")
    return (
        Path(__file__)
        .with_name("chat.html")
        .read_text()
        .replace("/*SNAPSHOT*/null", payload)
        .encode()
    )


def observe(root):
    lock = (root / "chat.lock").open("a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        preview(plistlib.loads((root / "Chat.webloc").read_bytes())["URL"])
        return
    with Watch() as w:
        w.html = page()
        atomic(root / "Chat.webloc", plistlib.dumps({"URL": w.url}))
        print(w.url, flush=True)
        if "--open" in sys.argv:
            preview(w.url)
        last = None
        started = time.monotonic()
        while True:
            data = snapshot(root)
            if data != last:
                w.rows = [json.dumps(data, ensure_ascii=True).encode()]
                atomic(root / "Chat.html", page(data))
                last = data
            if (
                not w.viewed
                and time.monotonic() - started > 1800
                and all(s["ended"] for s in data)
            ):
                return
            if w.viewed:
                w.viewed = False
                started = time.monotonic()
            time.sleep(1)


if __name__ == "__main__":
    observe(Path(sys.argv[1]).resolve())
