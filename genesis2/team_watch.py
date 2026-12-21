"""Read-only team observer and portable replay."""

import fcntl
import json
import os
import plistlib
import sys
import time
from pathlib import Path

from .lab import preview
from .portfolio import contract
from .quarry_run import atomic
from .team import ASSIGNMENTS
from .watch import Watch


def page(data=None):
    payload = json.dumps(data, ensure_ascii=True).replace("<", r"\u003c")
    return (
        Path(__file__)
        .with_name("team.html")
        .read_text()
        .replace("/*DATA*/null", payload)
        .encode()
    )


def observe(root):
    lock = (root / "viewer.lock").open("a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        preview(plistlib.loads((root / "Watch.webloc").read_bytes())["URL"])
        return
    with Watch() as w:
        w.html = page()
        atomic(root / "Watch.webloc", plistlib.dumps({"URL": w.url}))
        print(w.url, flush=True)
        last = None
        deadline = None
        while True:
            data = json.loads((root / "session.json").read_bytes())
            data.pop("seed")
            data["names"] = {str(j): contract(j)[0] for j in ASSIGNMENTS}
            if not data["ended"]:
                try:
                    os.kill(data["pid"], 0)
                except ProcessLookupError:
                    data.update(ended=True, phase="Interrupted")
            if last != data:
                w.emit(data)
                atomic(root / "Replay.html", page(data))
                last = data
                deadline = time.time() + 600 if data["ended"] else None
            if deadline and time.time() > deadline:
                return
            time.sleep(1)


if __name__ == "__main__":
    observe(Path(sys.argv[1]).resolve())
