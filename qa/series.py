"""Real clients, scripted decisions. Exercise all modes across a multi-hop handoff."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from genesis2 import interactive, series
from genesis2.cancellation import managed_stops
from genesis2.broker import driver_id
from genesis2.evidence import read_object
from genesis2.isolation import require
from genesis2.supervisor import Docker


def check(d, clients):
    steps = []
    answers = []
    expected = []
    for i in range(3 * len(clients)):
        # Shift the mode on each lap, giving every client all three modes.
        mode = (
            ("fixed", "directed", "choice")[(i + i // len(clients)) % 3]
            if len(clients) % 3 == 0
            else ("fixed", "directed", "choice")[i % 3]
        )
        goals = [dict(goal="Serve a signed value.", input=[n]) for n in (i + 1, -i - 1)]
        steps.append(dict(mode=mode, tasks=goals, steps=2 if mode == "fixed" else 6))
        first = "(do (store 64 (out (in 0))) (call 64))" if not i else "(call 64)"
        if mode == "fixed":
            actions = [dict(program=first), dict(program="(call 64)")]
            expected.append([[i + 1], [-i - 1]])
        elif mode == "directed":
            actions = [
                dict(program="(do (put 64 0) (/ 1 0))", finish=True),
                dict(program="(call 64)", finish=True),
                dict(program="(call 64)", finish=True),
            ]
            expected.append([[], [i + 1], [-i - 1]])
        else:
            actions = [
                dict(task=n, program="(call 64)", finish=t > 0)
                for t, n in enumerate((2, 1, 2))
            ]
            expected.append([[-i - 1], [i + 1], [-i - 1]])
        answers.extend(
            dict(raw=json.dumps(a), input=0, output=0, seconds=0.0) for a in actions
        )
    meta = series.header(
        dict(version=1, sessions=steps), clients, "qwen3:8b", 7, 3, driver_id()
    )
    with TemporaryDirectory() as tmp, patch.object(interactive, "Provider") as fixture:
        folder = Path(tmp) / "chain"
        fixture.return_value.ask.side_effect = answers
        result = series.run(
            folder, d, meta, announce=lambda n, c: print(n, c, flush=True)
        )
        require(result == series.replay(folder), "inconsistent replay")
        require(
            result["totals"]["calls"]
            == len(answers)
            == fixture.return_value.ask.call_count,
            "unexpected usage",
        )
        for n, outputs in enumerate(expected, 1):
            receipts = []
            interactive.replay(series.location(folder, n), receipts.append)
            require(
                [r["receipt"]["output"] for r in receipts] == outputs,
                "incorrect handoff",
            )
            require(
                result["sessions"][n - 1]["cross_session_calls"]
                == (sum(bool(x) for x in outputs) if n > 1 else 0),
                "unexpected provenance",
            )
        print(json.dumps(dict(kind="fixture", model_calls=0, **result)), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("locks", nargs="+", type=Path)
    args = parser.parse_args()
    with managed_stops(), Docker() as d:
        check(d, [read_object(p) for p in args.locks])
