"""Supervised assignment selection and return to earlier jobs, zero inference."""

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

QUEUE: dict = dict(
    version=1,
    tasks=[
        dict(goal="First request", input=[8]),
        dict(goal="Second request", input=[-42]),
        dict(goal="Third request", input=[777]),
    ],
)
PROGRAMS = [
    (3, "(store 500 (out (in 0)))", False),
    (1, "(call 500)", True),
    (2, "(do (put 500 0) (/ 1 0))", True),
    (3, "(call 500)", True),
    (2, "(call 500)", True),
]


def check(d, lock, limit, *, extend=False):
    with TemporaryDirectory() as tmp, patch.object(interactive, "Provider") as fixture:
        actions = (
            PROGRAMS[:4] + [(2, "(call 500)", False)] * 5 + PROGRAMS[4:]
            if extend
            else PROGRAMS
        )
        path = Path(tmp) / "board"
        fixture.return_value.ask.side_effect = [
            dict(
                raw=json.dumps(dict(task=n, program=program, finish=finish)),
                input=0,
                output=0,
                seconds=0.0,
            )
            for n, program, finish in actions
        ]
        sig = interactive.run(
            path,
            d,
            lock,
            "qwen3:8b",
            queue=QUEUE,
            choose_order=True,
            steps=limit,
            seed=11,
            version=3,
        )
        rows = []
        result = reports.summarize(path, observe=rows.append)
        require(result["digest"] == sig, "journal changed")
        summary = result["session"]
        expected = [a[0] for a in actions[:limit]]
        require(summary["order"] == expected, "wrong task choices")
        require(
            summary["reason"] == ("limit" if limit < len(actions) else "declared"),
            "unexpected termination",
        )
        require(
            summary["completed"]
            == [
                n
                for i, (n, _, finish) in enumerate(actions[:limit])
                if finish and i != 2
            ],
            "wrong completion order",
        )
        require(
            len(expected) == len(rows) == fixture.return_value.ask.call_count,
            "missing or excess calls",
        )
        for i, r in enumerate(rows):
            answer = r["receipt"]
            if i in (0, 2):
                require(
                    answer["output"] == [] and answer["committed"] == (i == 0),
                    "unexpected VM result",
                )
            else:
                require(
                    answer["output"] == QUEUE["tasks"][expected[i] - 1]["input"],
                    "incorrect selected input",
                )
                require(answer["reused"][0]["authors"] == ["1"], "lost stored program")
        print(
            json.dumps(
                dict(
                    kind="fixture",
                    client=result["client"],
                    driver=result["driver"],
                    image=result["image"],
                    limit=limit,
                    session=summary,
                    model_calls=0,
                )
            ),
            flush=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lock", type=Path)
    args = parser.parse_args()
    with managed_stops(), Docker() as d:
        lock = read_object(args.lock)
        check(d, lock, 10)
        check(d, lock, 3)
        check(d, lock, 10, extend=True)
