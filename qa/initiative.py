"""Check early termination and budget exhaustion in real client binaries, offline."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from genesis2 import interactive, reports
from genesis2.cancellation import managed_stops
from genesis2.evidence import read_object
from genesis2.isolation import require
from genesis2.supervisor import Docker

QUEUE = dict(
    version=1,
    tasks=[
        dict(goal="First assignment", input=[8]),
        dict(goal="Next assignment", input=[-9]),
    ],
)
PROGRAMS = [
    ("(store 300 (out (+ (in 0) 11)))", False),
    ("(do (put 300 7) (/ 1 0))", True),
    ("(call 300)", True),
    ("(call 300)", True),
]


def check(d, lock, limit):
    with TemporaryDirectory() as tmp, patch.object(interactive, "Provider") as fixture:
        path = Path(tmp) / "session"
        fixture.return_value.ask.side_effect = [
            dict(
                raw=json.dumps(dict(program=p, finish=f)),
                input=0,
                output=0,
                seconds=0.0,
            )
            for p, f in PROGRAMS
        ]
        digest = interactive.run(
            path,
            d,
            lock,
            "qwen3:8b",
            queue=QUEUE,
            steps=limit,
            seed=1,
            version=3,
            self_direction=True,
        )
        rows = []
        result = reports.summarize(path, observe=rows.append)
        require(result["digest"] == digest, "session changed")
        require(
            [r["receipt"]["output"] for r in rows] == [[], [], [19], [2]][:limit],
            "wrong outputs",
        )
        require(
            result["session"]["declared"] == int(limit >= 3) + int(limit >= 4),
            "declaration mismatch",
        )
        require(
            result["session"]["reason"] == ("limit" if limit < 4 else "declared"),
            "wrong end",
        )
        require(
            len(rows) == fixture.return_value.ask.call_count == min(limit, 4),
            "unconfirmed request",
        )
        require(
            not rows[1]["receipt"]["committed"] and not rows[1]["advanced"],
            "fault advanced",
        )
        for row in rows[2:]:
            require(row["receipt"]["reused"][0]["authors"] == ["1"], "lost program")
        print(
            json.dumps(
                dict(
                    kind="fixture",
                    client=result["client"],
                    image=result["image"],
                    driver=result["driver"],
                    limit=limit,
                    session=result["session"],
                    model_calls=0,
                )
            ),
            flush=True,
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("lock", type=Path)
    args = p.parse_args()
    with managed_stops(), Docker() as docker:
        lock = read_object(args.lock)
        for ceiling in (10, 2, 4):
            check(docker, lock, ceiling)
