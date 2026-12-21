"""Bounded, explicit disclosure of the program used on each scored request."""

import os

from .actions import parse_program
from .evidence import new_file
from .isolation import Refused, require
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
        try:
            program = parse_program(answer["raw"])
        except Refused:
            pass
        if len(program) > 4096 or not program.isascii() or not program.isprintable():
            program = ""
    return dict(
        program=program[:700],
        length=len(program),
        writer=writer,
        errors=[part["error"] for part in row["parts"] if part["error"]],
    )


def write(destination, plan, score):
    page = dict(plan=plan, score=score)
    require(len(encode(page)) <= MAX_BYTES, "score report exceeds 8 MiB")
    document = render(page, score=True).encode()
    with new_file(destination) as out:
        out.write(document)
        out.flush()
        os.fsync(out.fileno())
