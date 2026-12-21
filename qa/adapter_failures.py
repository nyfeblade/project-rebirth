"""Exercise failing portable adapters in a disposable image with scripted decisions."""

import json
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch

from .adapters import EXAMPLES, build
from genesis2.cancellation import managed_stops
from genesis2.broker import validate_lock
from genesis2.evidence import read_object
from genesis2.interactive import run, replay
from genesis2.isolation import Refused, require
from genesis2.supervisor import Docker

CLIENT = r"""#!/usr/local/bin/python3 -I
import json,sys
def send(**kw):
    print(json.dumps(kw),flush=True)
def read():
    return json.loads(sys.stdin.readline())
s=read()
mode=s["text"].split("Objective: ")[-1].splitlines()[0]
if mode=="early":
    send(type="step",index=1,program="0")
    sys.exit(0)
send(type="infer",text=s["text"])
for i in range(1,s["steps"]+1):
    action=read()
    if mode=="extra":
        send(type="infer",text=s["text"])
        sys.exit(0)
    if mode=="oversized":
        print("x"*65537,flush=True)
        sys.exit(0)
    send(type="step",index=i,program="0" if mode=="change" else action["program"])
    result=read()
    if mode=="alter":
        result["value"]["output"]=[10]
    send(type="observed",index=i,value=result["value"])
ack=read()
send(text=ack["text"])
if mode=="late":
    print("trailing output")
if mode=="bad_exit":
    sys.exit(5)
"""


def exercise(docker, identity, folder, case, expected):
    path = folder / case
    with patch("genesis2.interactive.Provider") as scripted:
        model = scripted.return_value
        model.ask.return_value = dict(
            raw='{"program":"(out 1)"}', input=0, output=0, seconds=0.0
        )
        try:
            run(
                path,
                docker,
                identity,
                "qwen3:8b",
                goal=case,
                inputs=[],
                steps=2,
                seed=1,
            )
        except Refused as exc:
            if case == "ok" or "cleanup" in str(exc):
                raise
            try:
                replay(path)
            except Refused:
                pass
            else:
                raise RuntimeError("accepted incomplete evidence")
        else:
            require(case == "ok", "accepted failing client")
            replay(path)
        require(model.ask.call_count == expected, "unexpected model calls")
        print(
            json.dumps(
                dict(case=case, scripted_requests=expected, accepted=case == "ok")
            ),
            flush=True,
        )


def main():
    with managed_stops(), Docker() as d, TemporaryDirectory() as temp:
        image = build(d, "stdio", None, wrapper=CLIENT)
        identity = validate_lock(
            dict(
                format="genesis-client-v1",
                image=image,
                profile=read_object(EXAMPLES / "stdio" / "profile.json"),
            )
        )
        cases = dict(
            ok=2, early=0, extra=1, oversized=1, change=1, alter=1, late=2, bad_exit=2
        )
        for k, v in cases.items():
            exercise(d, identity, Path(temp), k, v)


if __name__ == "__main__":
    main()
