"""Use a real native CLI and scripted model to check the native dispatch loop."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from genesis2 import interactive
from genesis2.cancellation import managed_stops
from genesis2.evidence import read_object
from genesis2.isolation import require
from genesis2.supervisor import Docker


def check(docker, identity):
    programs = ["(store 100 (+ (in 0) 11))", "(do (put 100 1) (/ 1 0))"] + [
        "(out (call 100))"
    ] * 8
    with TemporaryDirectory() as root, patch.object(interactive, "Provider") as fixture:
        path = Path(root) / "temporary"
        fixture.return_value.ask.side_effect = [
            dict(raw=json.dumps(dict(program=p)), input=0, output=0, seconds=0.0)
            for p in programs
        ]
        digest = interactive.run(
            path,
            docker,
            identity,
            "qwen3:8b",
            goal="Check transport",
            inputs=[15],
            steps=len(programs),
            seed=1,
        )
        events = []
        result = interactive.replay(path, events.append)
        require(
            result.digest == digest and len(events) == len(programs),
            "incomplete tool session",
        )
        require(not events[1]["receipt"]["committed"], "failed rollback")
        for row in events[2:]:
            receipt = row["receipt"]
            require(
                receipt["output"] == [26] and receipt["reused"][0]["authors"] == ["1"],
                "lost tool",
            )
        print(
            json.dumps(
                dict(
                    kind="fixture",
                    model_calls=0,
                    dispatches=len(events),
                    verified_uses=len(events) - 2,
                    driver=result.header["driver"],
                    image=identity["image"],
                )
            )
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("lock", type=Path)
    args = parser.parse_args()
    with managed_stops(), Docker() as d:
        check(d, read_object(args.lock))
