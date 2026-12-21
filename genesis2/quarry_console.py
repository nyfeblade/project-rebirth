"""Try a local copy of Quarry. SQL input only reaches the Loom interpreter."""

import sys
from pathlib import Path

from . import loom


def console(path):
    memory = path.read_bytes()
    if len(memory) != loom.SIZE:
        raise ValueError("Expected a 64 KiB checkpoint")
    if sys.stdin.isatty():
        print(
            "Temporary Quarry database. Enter one SQL statement per line. Ctrl-D to exit."
        )
    for line in sys.stdin:
        statement = line.strip().removesuffix(";")
        if not statement:
            continue
        if not statement.isascii() or len(statement) > 250:
            print("Use up to 250 ASCII characters.")
            continue
        result = loom.execute("call(0)", list(statement.encode("ascii")), memory)
        if result["ok"]:
            memory = result["memory"]
            print(result["output"])
        else:
            print("Loom error", result["error"])


if __name__ == "__main__":
    console(Path(sys.argv[1]))
