"""Minimal public stream specification. No demonstrations or strategy menu."""

import json

from .actions import parse_program
from .broker import validate_task
from .isolation import Refused
from .machine import SOURCE, syntax_detail

REFERENCE = """Return one JSON object with a single string field program. Its value is one prefix expression in printable ASCII. Separate tokens with spaces. Operands are expressions unless specified. Evaluation is left to right.
Values: signed 32-bit decimal integers, no leading zeroes. Arithmetic wraps. Zero is false. Tests return 1 or 0.
(+ a b) sum; (- a b) difference; (* a b) product; (/ a b) integer quotient toward zero; (% a b) remainder. Zero divisor faults.
(= a b) equal; (< a b) less; (> a b) greater.
(if c a b) evaluate only a if c is nonzero, otherwise b.
(do a ...) evaluate one or more in order and return last. (while c a) repeat a while c, return zero.
x0 through x255 read registers initially zero per execution. (set r a) assign literal register r and return a's value.
(size) input length. (in i) read zero-based input i. (out a) append one output integer and return it.
(get i) read persistent cell i, addresses 0 through 4095. (put i a) write an integer and return it.
(store i a) write unevaluated a as canonical ASCII and a zero terminator starting at i. Return i.
(call i) execute zero-terminated code from i and return its value, sharing registers, input, output and cells.
These are all operations. Per execution: 4096 source bytes, 1024 syntax nodes, expression depth 40, call depth 24, 256 output integers, 20000 fuel."""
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
