"""Follow a Quarry journal over a private loopback feed and save a portable replay."""

import json
import os
import plistlib
import sys
import time
from pathlib import Path

from .quarry import grade
from .quarry_run import atomic
from .watch import Watch


def page(events=None):
    data = json.dumps(events, ensure_ascii=True, separators=(",", ":")).replace(
        "<", r"\u003c"
    )
    return (
        Path(__file__)
        .with_name("quarry.html")
        .read_text()
        .replace("/*FEED*/null", data)
        .encode()
    )


def observe(root):
    with Watch() as w, (root / "actions.jsonl").open("rb") as log:
        w.html = page()
        atomic(root / "Watch.webloc", plistlib.dumps({"URL": w.url}))
        print(w.url, flush=True)
        last = None
        actions = []
        while True:
            s = json.loads((root / "status.json").read_bytes())
            if not s.get("done"):
                try:
                    os.kill(s["pid"], 0)
                except ProcessLookupError:
                    s.update(done=True, phase="Interrupted", reason="Worker exited")
            if s != last:
                while len(actions) < s["total"]:
                    row = json.loads(log.readline())["event"]
                    if row.get("kind") == "action":
                        item = {
                            k: row[k]
                            for k in [
                                "turn",
                                "program",
                                "output",
                                "error",
                                "seconds",
                                "changed",
                                "occupied",
                                "blocks",
                                "report",
                                "at",
                                "ok",
                            ]
                        }
                        actions.append(item)
                        w.emit(item)
                if s.get("done") and actions:
                    best = (root / "best.bin").read_bytes()
                    results = [grade(best, i) for i in (7713, 2709, 82942)]
                    atomic(
                        root / "validation.json", json.dumps(results, indent=2).encode()
                    )
                    s["validation"] = [v["score"] for v in results]
                w.emit(s)
                if not last or s["total"] != last["total"] or s.get("done"):
                    atomic(root / "Replay.html", page(actions + [s]))
                last = s
                if s.get("done"):
                    time.sleep(300)
                    return
            time.sleep(1)


if __name__ == "__main__":
    observe(Path(sys.argv[1]).resolve())
