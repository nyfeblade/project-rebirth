"""Reproduce the original 36-decision reference study, isolated from release defaults."""

from genesis2.cancellation import managed_stops
from genesis2.broker import (
    Broker,
    validate_answer,
    driver_id,
    validate_task,
    validate_lock,
)
from genesis2.evidence import read_object, Writer, Reader, opened
from genesis2.isolation import require
from genesis2.objectives import build
from genesis2.world import World, submit
from genesis2.schedule import prompt, REFERENCE
from genesis2.supervisor import Docker
from genesis2.transport import encode
from pathlib import Path
import argparse, json

EXAMPLES = [
    "To emit 19 and then 4, write (do (out 19) (out 4)). Each out takes only one number. All actions must be within one top-level expression.",
    "Memory example unrelated to the objective: (do (put 50 12) (store 90 (* (get 50) 3)) (out (call 90))) emits 36. A later transaction can read cell 50 and execute (call 90). Registers reset and cells persist.",
]


def change(text, v):
    if v == 0:
        return text
    examples = "\n".join(q for j, q in enumerate(EXAMPLES) if v & (1 << j))
    return text.replace(REFERENCE, REFERENCE + "\n" + examples)


def cases():
    fields = [
        ("workshop", 0),
        ("workshop", 1),
        ("workshop", 2),
        ("transfer", 2),
        ("recovery", 0),
        ("revisions", 0),
    ]
    for k, i in fields:
        yield k + "-" + str(i), build(k, 73)["steps"][i]
    for name, task, xs, fn in [
        (
            "pair",
            "Emit the second input twice, then the first input.",
            [8, 6],
            lambda a, b: [b, b, a],
        ),
        ("single", "Emit the second input times three.", [9, 5], lambda a, b: [3 * b]),
        (
            "mix",
            "Emit the product of the two inputs followed by the larger input.",
            [7, -1],
            lambda a, b: [a * b, max(a, b)],
        ),
    ]:
        yield (
            name,
            dict(
                role="test",
                objective=task,
                input=xs,
                expected=fn(*xs),
                checks=[
                    dict(input=p, expected=fn(*p))
                    for p in [[9, -5], [-7, 0], [4, 14], [0, 0]]
                ],
            ),
        )


def trials():
    for j, (label, stage) in enumerate(cases()):
        for i in range(4):
            v = (i + j) % 4
            p = change(prompt(World(), stage, "", version=1), v)
            validate_task(p)
            yield label, v, p, stage, 777 + j


def event(label, v, stage, answer):
    w, r = submit(World(), stage, answer["raw"], "1")
    return dict(case=label, variant=v, answer=answer, receipt=r)


MODEL = "qwen3:8b"


def run(path, docker, identity):
    validate_lock(identity)
    with Writer(path) as w:
        w.put(dict(model=MODEL, identity=identity, driver=driver_id()))
        b = Broker(docker, identity, MODEL, budget=36)
        for label, v, p, stage, seed in trials():
            a = b.ask(p, seed)
            validate_answer(a, p, seed, identity, MODEL, "machine", b.driver)
            w.put(event(label, v, stage, a))
        return w.commit()


def verify(path):
    totals = [
        dict(attempts=0, passes=0, tokens=0, persistent=0, cases={}) for _ in range(4)
    ]
    with opened(path) as f:
        reader = Reader(f)
        meta = reader.take()
        require(
            set(meta) == {"identity", "model", "driver"} and meta["model"] == MODEL,
            "wrong study",
        )
        for label, v, p, stage, seed in trials():
            row = reader.take()
            a = row.get("answer")
            validate_answer(
                a, p, seed, meta["identity"], MODEL, "machine", meta["driver"]
            )
            require(
                encode(event(label, v, stage, a)) == encode(row),
                "development study replay mismatch",
            )
            stats = totals[v]
            r = row["receipt"]
            stats["attempts"] += 1
            stats["passes"] += int(r["passed"])
            stats["tokens"] += a["input"] + a["output"]
            stats["persistent"] += int(r["committed"] and r["occupancy"] > 0)
            stats["cases"][label] = r["passed"]
        return dict(
            digest=reader.finish(),
            variants=totals,
            client=meta["identity"]["profile"]["name"],
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", type=Path)
    parser.add_argument(
        "--run",
        type=Path,
        metavar="LOCK",
        help="make 36 live decisions instead of offline replay alone",
    )
    args = parser.parse_args()
    if args.run:
        with managed_stops(), Docker() as d:
            fp = run(args.study, d, read_object(args.run))
        result = verify(args.study)
        require(fp == result["digest"], "study changed after run")
    else:
        result = verify(args.study)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
