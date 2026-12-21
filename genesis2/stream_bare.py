"""Minimal public stream specification. No demonstrations or strategy menu."""

import json

from .actions import parse_program
from .bare_reference import REFERENCE as REFERENCE
from .broker import validate_task
from .isolation import Refused
from .machine import SOURCE, syntax_detail

AUTO = """If output is empty, the return value becomes the active code address. The machine calls that address on this input immediately and on each following input without a model decision. Each such call starts with zero registers and must emit output. Failure clears the address. A new job clears the address but keeps cells."""
MANUAL = "Every request needs a model decision. Empty output fails."


def prompt(task, state, reason, manual):
    lines = [
        REFERENCE,
        "Every request requires a nonempty output vector. Successful requests keep cell edits. Faults and failed deliveries roll back those edits.",
        MANUAL if manual else AUTO,
        "Maximize correct answers, then minimize model decisions.",
        f"Requests remaining in this job including this one: {task['remaining']}.",
    ]
    if reason:
        lines.append(f"Failed call at {state.address} on this input: {reason[:160]}")
    lines.extend(
        [
            "Occupied cells (others zero unless truncated):",
            state.world.view(),
            "Objective: " + task["goal"],
            "Input: " + json.dumps(task["input"]),
        ]
    )
    text = "\n".join(lines)
    validate_task(text)
    return text


def note(event):
    lines = [
        "Prior attempt on this input rolled back.",
        event["parts"][-1]["kind"] + ": " + event["receipt"]["error"][:160],
    ]
    try:
        program = parse_program(event["answer"]["raw"])
    except Refused:
        return "\n".join(lines)
    if 0 < len(program) <= SOURCE and program.isascii() and program.isprintable():
        detail = syntax_detail(program)
        if detail:
            lines.append(detail)
        lines.append("Prior source (up to 500 bytes): " + program[:500])
    return "\n".join(lines)[:1000].rstrip()
