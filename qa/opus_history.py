"""Independent post-run exercise of the program in the supplied Opus desk journal."""

import argparse
import random
from pathlib import Path

from genesis2 import lab, loom
from genesis2.evidence import digest
from genesis2.isolation import require

SOURCE = "a06b1ac9199f5c9d1fa6c0d556029f8e90aa7ded5ff006e467826135b46ad3ae"


def challenge(start, count):
    requests = 0
    peak = 0
    for seed in range(count):
        rng = random.Random(89121 + seed)
        ids = rng.sample(range(1, 100), 99)
        expected = {}
        cells = start

        def submit(data, target):
            nonlocal cells, requests, peak
            result = loom.execute("call(1000)", data, cells)
            require(result["ok"] and result["output"] == target, "incorrect result")
            cells = result["memory"]
            require(
                cells[100:] == start[100:] and cells[0] == 0,
                "writes outside price area",
            )
            require(all(cells[i] == v for i, v in expected.items()), "lost approval")
            peak = max(peak, result["fuel"])
            requests += 1

        for n, i in enumerate(ids):
            if n < 4 or n % 4 == 0:
                price = [1, 220, 110][n] if n < 3 else rng.randint(1, 220)
                data = [0, i, price]
            elif n % 4 == 3:
                # Use the same parent's two immediate revisions below.
                parent, left, right = ids[n - 3 : n]
                delta = (
                    expected[left]
                    - expected[parent]
                    + expected[right]
                    - expected[parent]
                )
                price = expected[parent] + delta
                data = [3, i, parent, left, right]
            else:
                parent = ids[n - n % 4]
                price = rng.randint(56, 164)
                if n % 4 == 2:
                    left = expected[ids[n - 1]]
                    price = rng.randint(
                        max(1, 1 + expected[parent] - left),
                        min(220, 220 + expected[parent] - left),
                    )
                data = [1, i, parent, price - expected[parent]]
            require(1 <= price <= 220, "bad generator")
            expected[i] = price
            submit(data, [price])
        for n, i in enumerate(reversed(ids)):
            if n % 2:
                submit([2, i], [expected[i]])
            else:
                j = rng.choice(ids)
                submit([4, i, j], [expected[i], expected[j]])
    return dict(histories=count, requests=requests, peak_fuel=peak)


def run(path):
    meta, first, *rest = lab.verify(path)
    require(
        meta.get("history")
        and meta["mode"] == "subscription"
        and meta["arms"] == ["B"],
        "expected the single-arm history run",
    )
    memory = loom.execute(first["program"], first["inputs"], bytes(loom.SIZE))["memory"]
    code = memory[1000:].split(b"\x00", 1)[0]
    require(digest(code) == SOURCE, "different stored program")
    require(
        len(rest) == 9
        and all(
            e["program"].strip() == "call(1000)"
            and e["passed"]
            and e["blank_public"] is False
            for e in rest[:-1]
        ),
        "unexpected calls",
    )
    fresh = bytearray(loom.SIZE)
    fresh[1000 : 1000 + len(code)] = code
    return dict(
        body_sha256=SOURCE, source_bytes=len(code), **challenge(bytes(fresh), 20)
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("journal", type=Path)
    print(run(parser.parse_args().journal))
