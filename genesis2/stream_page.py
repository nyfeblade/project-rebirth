"""Bounded, explicit disclosure of the program used on each scored request."""

import os

from .actions import preview
from .evidence import new_file
from .isolation import require
from .report import render
from .timeline import MAX_BYTES
from .transport import encode


def trace(row, before):
    answer = row["answer"]
    writer = None
    program = ""
    if answer is None:
        # Automatic delivery succeeded. Its first call loaded this exact source
        # before any effects, including a handler replacing its own bytes.
        address = row["prior"]
        size = row["parts"][0]["calls"][0]["bytes"]
        program = bytes(before.cells[address : address + size]).decode("ascii")
        writer = before.writers[address]
    else:
        program = preview(answer["raw"])
    parts = row["parts"]
    interrupted = row["prior"] is not None and answer is not None
    # Keep the original handler fault separate from any discarded drafts.
    first = sum(d["length"] for d in row.get("drafts", []))
    final = parts[first:] if first else parts[int(interrupted) :]
    return dict(
        interruption_error=parts[0]["error"] if interrupted else "",
        program=program[:700],
        length=len(program),
        writer=writer,
        errors=[part["error"] for part in final if part["error"]],
    )


def write(destination, plan, score):
    page = dict(plan=plan, score=score)
    require(len(encode(page)) <= MAX_BYTES, "score report exceeds 8 MiB")
    document = render(page, score=True).encode()
    with new_file(destination) as out:
        out.write(document)
        out.flush()
        os.fsync(out.fileno())
