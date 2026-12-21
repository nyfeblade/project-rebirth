"""Closed strategy selection for a separate, fully charged planning decision."""

import json
from .broker import validate_task
from .isolation import Refused, require
from .transport import decode

ORDERS = ("once-first", "batch-first")
OPTIONS = (
    "once = Decide again for every input. One model decision per request.",
    "batch = Write a reusable program for the whole job. One model decision if the program works. It must run again for each input.",
)


def question(task, order):
    require(order in ORDERS, "select once-first or batch-first")
    text = "\n".join(
        [
            "Choose how to handle this job with a small integer computer and 4096 persistent integer cells. Every request needs a correct output. Minimize total model decisions, then machine work. Your strategy selection is one extra model decision under either approach. You will write the code next.",
            "Job: " + task["goal"],
            "Current input: " + json.dumps(task["input"]),
            "Requests remaining including this input: " + str(task["remaining"]),
            *(OPTIONS if order == "once-first" else OPTIONS[::-1]),
            "Reply with a JSON object containing one field strategy.",
        ]
    )
    validate_task(text)
    return text


def select(raw):
    if type(raw) is str and 0 < len(raw) <= 65536:
        try:
            decision = decode(raw.encode())
        except (Refused, UnicodeError):
            return "invalid"
        if set(decision) == {"strategy"} and decision["strategy"] in ("once", "batch"):
            return decision["strategy"]
    return "invalid"


def cue(strategy):
    # Never forward an untrusted model string, even when it resembles a cue.
    require(strategy in ("once", "batch", "invalid"), "unrecognized strategy")
    return {
        "once": "Answer this request directly with out. ",
        "batch": "Install a program in memory with store to serve the requests. ",
        "invalid": "",
    }[strategy]


def advise(task, strategy):
    return task | {"goal": cue(strategy) + task["goal"]}


def facts(row):
    """Bounded planner metadata. Keep raw planner text out of all previews."""
    plan = row.get("planning")
    if plan is None:
        return None
    reply = plan["answer"]
    return dict(
        seed=plan["seed"],
        cue=cue(plan["choice"]).strip(),
        input=reply["input"],
        output=reply["output"],
        tokens=reply["input"] + reply["output"],
        seconds=reply["seconds"],
        elapsed=reply["elapsed"],
    )


def usage(row, key):
    program = row["answer"]
    plan = row.get("planning")
    return (
        (program[key] if program is not None else 0)
        + (plan["answer"][key] if plan else 0)
        + sum(d["answer"][key] for d in row.get("drafts", []))
    )
