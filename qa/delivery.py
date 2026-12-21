"""Controlled public development screen for software delivery instructions."""

from pathlib import Path
import argparse
import json
from genesis2.cancellation import managed_stops
from genesis2.broker import (
    Broker,
    driver_id,
    validate_answer,
    validate_lock,
    validate_task,
)
from genesis2.catalog import build
from genesis2.evidence import Writer, Reader, opened, read_object
from genesis2.isolation import require, Refused
from genesis2.actions import parse_program
from genesis2.machine import _parse, _Fault, execute
from genesis2.projects import construct, validate
from genesis2.schedule import prompt
from genesis2.supervisor import Docker
from genesis2.transport import encode
from genesis2.world import World

MODEL = "qwen3:8b"
FORMAT = "delivery-screen-1"
MANUAL = """Return one JSON object {"program":"..."} containing one S-expression, on one ASCII line. Use only these exact instructions. All values are signed 32-bit integers. Each operation returns an integer.
(in i) reads the current request at zero-based index i. (size) counts inputs. (out n) emits one number and returns n.
Use (+ a b) (- a b) (* a b) (/ a b) (% a b) (= a b) (< a b) (> a b). Comparisons return 1 or 0. No named arithmetic or logic operators.
(do a b ...) runs expressions in order and returns the last value. (if c a b) runs a if c is nonzero, else b. (while c a) repeats a while c is nonzero.
x0 through x255 are temporary registers. (set x0 n) assigns and returns n. Every request resets registers to zero.
Persistent memory is 4096 integer cells numbered 0 to 4095. (get i) reads a cell. (put i n) writes one number and returns n. (store i expr) writes the expression as zero-terminated ASCII starting at i without executing it. (call i) executes stored code with the current input, registers, output and cells. You choose the layout.
Use at most 4096 printable ASCII characters and 20000 fuel. No other instructions."""
EXAMPLE = """Worked example for an unrelated objective. To deliver a program that emits 17 less than the fourth input, reply {"program":"(store 200 (out (- (in 3) 17)))"}. Construction returns 200. A later request [9,6,3,40] emits 23."""


def _extra(text, scenarios):
    return dict(
        role="release", objective=text, public=scenarios[0], checks=scenarios[1:]
    )


def cases():
    for name, idx, label in (
        ("invoice", 1, "product"),
        ("invoice", 2, "fee"),
        ("counter", 1, "balance"),
        ("counter", 2, "both"),
    ):
        yield label, build(name, 351)["steps"][idx]
    for label, task in [
        (
            "remember",
            "If a request contains a number, remember it. On every request emit the last number remembered, initially zero. Empty requests do not change the number.",
        ),
        (
            "replace",
            "A request supplies [slot,value]. Replace the number in slot 0 or 1. Emit the two current numbers in slot order. Both start at zero.",
        ),
        (
            "swap",
            "A request supplies two coordinates. Emit the second followed by the first.",
        ),
        (
            "delay",
            "Each request contains one integer. Emit the value from the previous request or zero on the first request.",
        ),
    ]:
        samples = []
        for x, y in [(2, 7), (51, -4), (-98, 8), (0, -11)]:
            if label == "remember":
                pairs = [([x], [x]), ([], [x]), ([y], [y]), ([], [y])]
            elif label == "replace":
                pairs = [([1, x], [0, x]), ([0, y], [y, x]), ([1, y], [y, y])]
            elif label == "swap":
                pairs = [([x, y], [y, x])]
            else:
                pairs = [([x], [0]), ([y], [x]), ([x], [y])]
            samples.append([dict(input=a, expected=b) for a, b in pairs])
        if label == "remember":
            samples.append(
                [
                    dict(input=xs, expected=[n])
                    for xs, n in [
                        ([], 0),
                        ([-8], -8),
                        ([], -8),
                        ([], -8),
                        ([0], 0),
                        ([12], 12),
                    ]
                ]
            )
        elif label == "replace":
            samples.append(
                [
                    dict(input=xs, expected=ys)
                    for xs, ys in [
                        ([0, 6], [6, 0]),
                        ([0, -7], [-7, 0]),
                        ([1, 19], [-7, 19]),
                        ([1, 0], [-7, 0]),
                    ]
                ]
            )
        elif label == "delay":
            samples.append(
                [
                    dict(input=[a], expected=[b])
                    for a, b in [(7, 0), (-9, 7), (10, -9), (6, 10), (0, 6)]
                ]
            )
        yield label, _extra(task, samples)


def trials():
    for j, (label, stage) in enumerate(cases()):
        validate(dict(version=2, name=label, kit="", steps=[stage]))
        baseline = prompt(World(), stage, "", version=3)
        after = baseline[baseline.index("Occupied cells") :]
        for i in range(3):
            v = (i + j) % 3
            text = (
                baseline,
                MANUAL + "\n" + after,
                MANUAL + "\n" + EXAMPLE + "\n" + after,
            )[v]
            validate_task(text)
            yield label, v, text, stage, 870 + j


def _failure(raw, receipt):
    if receipt["passed"]:
        return ""
    if receipt["committed"]:
        return "private" if receipt["locked"] else "public"
    try:
        _parse(parse_program(raw))
    except Refused:
        return "envelope"
    except _Fault:
        return "syntax"
    return "runtime"


def _outputs(state, entry, case):
    cells = state.cells
    result = []
    for request in case:
        item = execute(f"(call {entry})", request["input"], cells)
        result.append(item["output"])
        if not item["ok"] or item["output"] != request["expected"]:
            break
        cells = item["memory"]
    return result


def _event(label, v, text, stage, answer):
    state, receipt = construct(World(), stage, answer["raw"], "1")
    outputs = []
    if receipt["entry"] is not None:
        cases = [stage["public"]]
        if receipt["locked"]:
            cases.extend(stage["checks"])
        outputs = [_outputs(state, receipt["entry"], case) for case in cases]
    return dict(
        failure=_failure(answer["raw"], receipt),
        outputs=outputs,
        case=label,
        variant=v,
        prompt=text,
        stage=stage,
        answer=answer,
        receipt=receipt,
    )


def _client(identity):
    validate_lock(identity)
    require(
        identity["profile"]["name"] == "claude", "study requires a Claude Code lock"
    )


def run(path, docker, identity):
    _client(identity)
    with Writer(path) as w:
        w.put(dict(format=FORMAT, identity=identity, model=MODEL, driver=driver_id()))
        client = Broker(docker, identity, MODEL, budget=24)
        for label, v, text, stage, seed in trials():
            answer = client.ask(text, seed)
            validate_answer(
                answer, text, seed, identity, MODEL, "machine", client.driver
            )
            row = _event(label, v, text, stage, answer)
            w.put(row)
            print(
                label,
                v,
                answer["output"],
                row["receipt"]["passed"],
                ascii(row["receipt"]["error"]),
                flush=True,
            )
        return w.commit()


def verify(path):
    totals = [
        dict(
            failures=dict(envelope=0, syntax=0, runtime=0, public=0, private=0),
            public=0,
            passes=0,
            tokens=0,
            capped=0,
            cases={},
        )
        for _ in range(3)
    ]
    with opened(path) as f:
        reader = Reader(f)
        meta = reader.take()
        require(
            set(meta) == {"format", "identity", "model", "driver"}
            and meta["format"] == FORMAT
            and meta["model"] == MODEL,
            "invalid delivery screen",
        )
        _client(meta["identity"])
        for label, v, text, stage, seed in trials():
            row = reader.take()
            answer = row.get("answer")
            validate_answer(
                answer, text, seed, meta["identity"], MODEL, "machine", meta["driver"]
            )
            require(
                encode(row) == encode(_event(label, v, text, stage, answer)),
                "delivery screen mismatch",
            )
            stats = totals[v]
            r = row["receipt"]
            if row["failure"]:
                stats["failures"][row["failure"]] += 1
            stats["tokens"] += answer["input"] + answer["output"]
            stats["capped"] += int(answer["output"] == 512)
            stats["passes"] += int(r["passed"])
            stats["public"] += int(r["locked"])
            stats["cases"][label] = dict(
                error=r["error"], entry=r["entry"], passed=r["passed"]
            )
        return dict(
            digest=reader.finish(),
            client=meta["identity"]["profile"]["name"],
            variants=totals,
        )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("path", type=Path)
    p.add_argument(
        "--run",
        type=Path,
        metavar="LOCK",
        help="make 24 supervised decisions, then verify",
    )
    a = p.parse_args()
    if a.run:
        with managed_stops(), Docker() as docker:
            run(a.path, docker, read_object(a.run))
    print(json.dumps(verify(a.path), indent=2))


if __name__ == "__main__":
    main()
