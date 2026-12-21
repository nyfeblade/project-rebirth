#!/usr/local/bin/python3 -I
"""In-image reference transport only. Provides no tools of its own."""

import json
import os
import sys


def read(kind):
    line = sys.stdin.buffer.readline(65537)
    if len(line) > 65536 or not line.endswith(b"\n"):
        raise ValueError("invalid driver record")
    data = json.loads(line)
    if data["type"] not in kind.split("|"):
        raise ValueError("out of order")
    return data


def send(**fields):
    print(json.dumps(fields), flush=True)


first = json.loads(sys.stdin.buffer.readline(65537))
if first["type"] not in ("task", "session"):
    raise ValueError("unknown task type")
send(type="infer", text=first["text"])
if first["type"] == "session":
    for i in range(1, first["steps"] + 1):
        can_finish = i > 1 and os.environ.get("GENESIS_EARLY_ACK") == "1"
        action = read("action|completion" if can_finish else "action")
        if action["type"] == "completion":
            send(text=action["text"])
            sys.exit(0)
        if action["index"] != i:
            raise ValueError("wrong index")
        send(type="step", index=i, program=action["program"])
        result = read("result")
        if result["index"] != i:
            raise ValueError("wrong result")
        send(type="observed", index=i, value=result["value"])
send(text=read("completion")["text"])
