"""Check a supervised tool client's long histories. Four guests, zero model calls."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from genesis2 import broker, interactive
from genesis2.evidence import read_object
from genesis2.isolation import require
from genesis2.transport import Docker

MIN = -(2**31)
FILL = (
    "(do (while (< x0 270) (do (put x0 -2147483648) (set x0 (+ x0 1)))) "
    "(while (< x1 256) (do (out -2147483648) (set x1 (+ x1 1)))))"
).ljust(4096)


def fixture(program):
    return dict(
        raw=json.dumps(dict(program=program)), input=8192, output=512, seconds=0.0
    )


def check(docker, identity):
    broker.validate_lock(identity)
    for prompt in ("a" * 7168, '"\\' * 3584):
        reply = fixture(FILL)
        result = broker._exchange(docker, identity, prompt, lambda: reply, 120)
        require(
            result["raw"] == reply["raw"]
            and result["task_sha256"] == broker.text_id(prompt),
            "text stress mismatch",
        )
    for mixed in (False, True):
        programs = [FILL] * 10
        if mixed:
            programs[1::2] = [
                '"' * 4096,
                "\\" * 4096,
                "(" * 4096,
                "?" * 4096,
                "  1".ljust(4096),
            ]
        with (
            TemporaryDirectory() as root,
            patch.object(interactive, "Provider") as model,
        ):
            path = Path(root) / "actions"
            model.return_value.ask.side_effect = [fixture(p) for p in programs]
            sig = interactive.run(
                path,
                docker,
                identity,
                "qwen3:8b",
                goal='"\\<' * 256,
                inputs=[MIN] * 32,
                steps=10,
                seed=2**31 - 10,
                version=3,
            )
            events = []
            result = interactive.replay(path, events.append)
            require(
                sig == result.digest and len(events) == 10, "missing client actions"
            )
            for text, event in zip(programs, events):
                receipt = event["receipt"]
                require(event["program"] == text, "program changed")
                if text == FILL:
                    require(receipt["output"] == [MIN] * 256, "truncated output vector")
                else:
                    require(
                        not receipt["output"]
                        and receipt["committed"] == (text.strip() == "1"),
                        "fault handling mismatch",
                    )
            require(result.worlds[0].cells[:270] == (MIN,) * 270, "memory changed")
    return dict(
        kind="fixture",
        client=identity["profile"]["name"],
        image=identity["image"],
        driver=broker.driver_id(),
        model_calls=0,
        text_requests=2,
        dispatches=20,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lock", type=Path)
    args = parser.parse_args()
    with Docker() as docker:
        print(json.dumps(check(docker, read_object(args.lock))))
