"""Seeded project specifications. All reference behavior lives outside the agent."""

import random

from .isolation import require
from .histories import archive, quotes
from .projects import VERSION, validate

PROJECTS = ("invoice", "counter", "edits", "quotes", "archive")


def _stage(objective, public, checks=None):
    return dict(
        role="release" if checks else "build",
        objective=objective,
        public=public,
        checks=checks or [],
    )


def _invoice(rng):
    numbers = iter(rng.sample(range(11, 100), 30))
    goal = "Each request gives two signed integers, quantity and price. Emit their product."

    def make(price, fee=None, sign=1):
        a = next(numbers) * sign
        total = a * price
        return [
            dict(input=[a, price], expected=[total])
            if fee is None
            else dict(input=[a, price, fee], expected=[total, total + fee])
        ]

    def plain():
        return [
            make(n, sign=-1 if n in (-1, 7) else 1) for n in (1, -1, 0, 7, -9, 17)
        ] + [make(next(numbers), sign=0)]

    kit = "(store 800 (* (in 0) (in 1)))"
    return kit, [
        _stage(goal, make(2)),
        _stage(goal, make(3), plain()),
        _stage(
            "Each request gives three signed integers, quantity, price and fee. Emit the product of quantity and price followed by that product plus the fee.",
            make(4, 3),
            [
                make(n, m, sign=-1 if n in (-1, 8) else 0 if n == 10 else 1)
                for n, m in [(0, 1), (-1, 0), (8, -3), (10, 7), (-7, -8), (1, 19)]
            ],
        ),
        _stage(goal, make(-4), plain()),
    ]


def _counter(rng):
    starts = iter(rng.sample(range(11, 80), 15))

    def case(tail, previous=False):
        result = []
        balance = 0
        start = next(starts)
        for n in [-start if tail in ([0], [-99, 2]) else start, *tail]:
            new = balance + n
            result.append(
                dict(input=[n], expected=[balance, new] if previous else [new])
            )
            balance = new
        return result

    def checks(both=False):
        return [
            case(tail, both)
            for tail in ([], [0], [-1, 3, 0], [-99, 2], [-7, 7, 3, -3], [3] * 9)
        ]

    goal = "Each request gives a single signed change. Keep a running balance starting at zero. Emit the new balance."
    return "(store 800 (+ (get 900) (in 0)))", [
        _stage(goal, case([2, -4])),
        _stage(goal, case([-7, 1]), checks()),
        _stage(
            "Each request gives a single signed change. Keep a running balance starting at zero. Emit the previous balance followed by the new balance.",
            case([1, -2], True),
            checks(True),
        ),
    ]


def _edit_responses(requests):
    files = [[0] * 4 for _ in range(3)]
    base = []
    result = []
    for row in requests:
        output = 0
        if row[0] == 0:
            _, output, pos, value = row
            files[output][pos] = value
        elif row[0] == 1:
            base = files[0][:]
            files = [base[:] for _ in range(3)]
        elif row[0] == 2:
            for pos, value in enumerate(base):
                edits = {file[pos] for file in files[1:]} - {value}
                files[0][pos] = next(iter(edits)) if len(edits) == 1 else value
        else:
            files[0] = (base if row[1] == 0 else files[3 - row[1]])[:]
        result.append(dict(input=row, expected=files[output][:]))
    return result


def _edits(rng):
    keys = iter(rng.sample(range(1, 200), 16))

    def case(phase, n):
        a = next(keys)
        i, j, k, h = rng.sample(range(4), 4)
        rows = [[0, 0, i, a], [0, 0, j, 201], [0, 0, k, 255]]
        if phase >= 1:
            rows.extend([[1], [0, 1, j, 0], [0, 2, k, 17]])
        if phase >= 2:
            # Independent, matching, conflicting and unchanged contributions.
            if n % 4 == 0:
                rows.extend([[0, 1, i, 209], [0, 2, i, 208]])
            elif n % 4 == 1:
                rows.extend([[0, 2, j, 0], [0, 1, h, 255]])
            elif n % 4 == 2:
                rows.extend([[0, 1, i, a], [0, 2, i, 0]])
            else:
                rows.extend([[0, 2, h, 99], [0, 1, h, 99]])
            rows.append([2])
        if phase >= 3:
            rows.append([3, n % 3])
        return _edit_responses(rows)

    clauses = [
        "Files 0 main, 1 left and 2 right each start as four zero bytes. Emit four bytes after every request. [0,file,index,byte] overwrites a zero-based position and emits that file.",
        "[1] saves main as base, copies it to left and right, and emits main. After that only left and right receive writes.",
        "[2] merges left and right into main. At each position keep a single change from base or identical edits. Conflicting changes restore the base byte. Emit main.",
        "After merge [3,n] withdraws side n, emitting the other side as main. For n=0 withdraw both and emit base.",
    ]
    kit = "(store 800 (do (out (get x0)) (out (get (+ x0 1))) (out (get (+ x0 2))) (out (get (+ x0 3)))))"
    steps = []
    for phase in range(4):
        text = " ".join(clauses[: phase + 1])
        public = case(phase, 0)
        checks = [case(phase, n) for n in range(6)] if phase >= 2 else []
        steps.append(_stage(text, public, checks))
    return kit, steps


def build(name, seed):
    require(type(name) is str and name in PROJECTS, "unknown project")
    require(type(seed) is int and 0 <= seed <= 2**30, "invalid project seed")
    make = {
        "invoice": _invoice,
        "counter": _counter,
        "edits": _edits,
        "quotes": quotes,
        "archive": archive,
    }[name]
    kit, steps = make(random.Random(seed))
    return validate(dict(version=VERSION, name=name, kit=kit, steps=steps))
