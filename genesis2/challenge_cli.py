"""Operator interface for fresh-input tool checks."""

from pathlib import Path
import re
import os

from . import challenge
from .evidence import read_object, new_file
from .report import render
from .timeline import MAX_BYTES
from .isolation import Refused, require


def commands(subs):
    p = subs.add_parser(
        "challenge", help="compare stored tools on new scenarios offline"
    )
    p.add_argument("log", type=Path)
    p.add_argument("suite", type=Path)
    p.add_argument(
        "--tool",
        action="append",
        metavar="AT:ENTRY",
        required=True,
        help="retained serial or end, then a colon and cell address. Repeat for 1 to 4 tools",
    )
    p.add_argument(
        "--html",
        type=Path,
        metavar="FILE",
        help="create private offline comparison in a new file",
    )
    p.add_argument("--world", type=int, default=1)
    p.add_argument("--parent", type=Path, help="verify the immediate parent checkpoint")


def selection(value):
    match = re.fullmatch(r"(end|[1-9][0-9]{0,4}):(0|[1-9][0-9]{0,3})", value)
    if match is None:
        raise Refused("use retained serial:address or end:address")
    at, entry = match.groups()
    return (None if at == "end" else int(at), int(entry))


def dispatch(a):
    tools = [selection(v) for v in a.tool]
    result = challenge.assess(
        a.log,
        read_object(a.suite, challenge.MAX_BYTES),
        tools,
        world=a.world,
        parent=a.parent,
    )
    if a.html is not None:
        document = render(result, challenge=True).encode()
        require(len(document) <= MAX_BYTES, "tool report exceeds 8 MiB")
        with new_file(a.html) as out:
            out.write(document)
            out.flush()
            os.fsync(out.fileno())
        result["html_created"] = True
    return result


def display(data):
    print(
        f"Offline tool challenge · {data['suite']} · world {data['world']} · {data['client']} · {data['model']}"
    )
    print(
        f"{data['scenarios']} scenarios · {data['steps']} requests · {data['executions']} VM executions · no inference"
    )
    print("Journal", data["digest"], "· ancestry", data["ancestry"])
    print("Suite", data["suite_digest"])
    print(
        "Chained keeps edits per scenario. Reset starts each request from the checkpoint."
    )
    for index, tool in enumerate(data["tools"], 1):
        at = tool["at"] if tool["at"] is not None else "end"
        print(f"\nTool {index} · {at}:{tool['entry']} · snapshot {tool['snapshot']}")
        origin = tool["origin"]
        if origin["sha256"] is not None:
            print(
                f"Source {origin['sha256']} · {origin['bytes']} bytes · writer of first byte {origin['first_writer']} · {origin['author_count']} writer{'s' if origin['author_count'] != 1 else ''}"
            )
        else:
            print("No readable source at this entry")
        for label in ("Chained", "Reset"):
            t = tool[label.lower()]
            print(
                f"{label:7} {t['correct']}/{t['steps']} correct · {t['complete']}/{data['scenarios']} complete scenarios · {t['wrong']} wrong · {t['faulted']} faults · {t['fuel']} fuel · {t['writes']} writes"
            )
        p = tool["paired"]
        print(
            f"Both {p['both']} · chained only {p['chained_only']} · reset only {p['reset_only']} · neither {p['neither']}"
        )
        if tool["vs_first"]:
            p = tool["vs_first"]
            print(
                f"Chained vs tool 1 · first only {p['first_only']} · this only {p['this_only']} · both {p['both']} · neither {p['neither']}"
            )
        for case in tool["scenarios"]:
            n = len(case["steps"])
            scores = [
                sum(row[key]["correct"] for row in case["steps"])
                for key in ("chained", "reset")
            ]
            print(f"  {case['name']} · chained {scores[0]}/{n} · reset {scores[1]}/{n}")
    if data.get("html_created"):
        print("Offline comparison created")
