"""One strict action vocabulary for qualification, live worlds and replay."""

from .isolation import Refused, require
from .transport import decode


def parse_program(raw):
    require(type(raw) is str and 0 < len(raw) <= 65536, "expected a program submission")
    try:
        obj = decode(raw.encode())
    except UnicodeError:
        raise Refused("invalid program encoding") from None
    require(
        set(obj) == {"program"} and type(obj["program"]) is str,
        "submit exactly one JSON object containing a program string",
    )
    return obj["program"]


def preview(raw):
    """Only allow parsed, printable source in an opt-in program preview."""
    from .machine import valid_program

    try:
        program = parse_program(raw)
    except Refused:
        return ""
    return program if valid_program(program) else ""
