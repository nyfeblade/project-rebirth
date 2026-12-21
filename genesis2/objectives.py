"""Version 1 mission schema and host-side reference oracles.

The runner owns exposure. Only a step's public fields belong in a prompt.
The human control kit is a separate setup transaction on its own blank world.
"""

import random
import re

from .isolation import require
from .machine import execute

CATALOG = ("workshop", "revisions", "transfer", "recovery", "holdout")


def _vector(v):
    require(
        type(v) is list
        and len(v) <= 32
        and all(type(n) is int and -(1 << 31) <= n < (1 << 31) for n in v),
        "expected up to 32 signed integer values",
    )


def validate(obj):
    """Check plain JSON values. A custom operator supplies the grading oracle."""
    require(
        type(obj) is dict and obj.keys() == {"version", "name", "kit", "steps"},
        "invalid mission fields",
    )
    require(
        type(obj["version"]) is int and obj["version"] == 1,
        "unsupported mission version",
    )
    name, kit, steps = obj["name"], obj["kit"], obj["steps"]
    require(
        type(name) is str and re.fullmatch(r"[a-z][a-z0-9_]{0,39}", name),
        "invalid mission name",
    )
    require(type(steps) is list and 1 <= len(steps) <= 32, "expected 1..32 steps")
    public = set()
    private = set()
    for step in steps:
        require(
            type(step) is dict
            and step.keys() == {"role", "input", "expected", "objective", "checks"},
            "invalid mission step fields",
        )
        role, objective, checks = step["role"], step["objective"], step["checks"]
        require(type(role) is str and role in ("train", "test"), "invalid step role")
        require(
            type(objective) is str
            and len(objective) <= 768
            and objective.isascii()
            and objective.isprintable()
            and objective.strip(),
            "invalid objective text",
        )
        _vector(step["input"])
        _vector(step["expected"])
        public.add(tuple(step["input"]))
        require(type(checks) is list, "invalid private checks")
        if role == "train":
            require(not checks, "training must have no private checks")
            continue
        require(2 <= len(checks) <= 12, "expected 2..12 private checks")
        outputs = set()
        for check in checks:
            require(
                type(check) is dict and check.keys() == {"input", "expected"},
                "invalid private case fields",
            )
            _vector(check["input"])
            _vector(check["expected"])
            key = tuple(check["input"])
            require(key not in private, "duplicate private input")
            private.add(key)
            outputs.add(tuple(check["expected"]))
        require(len(outputs) >= 2, "private checks must require different outputs")
    require(public.isdisjoint(private), "a private input is public")
    require(
        type(kit) is str and (not kit or execute(kit)["ok"]),
        "kit must run on a blank machine",
    )
    return obj


def _train(objective, values, expected):
    return dict(
        role="train", objective=objective, input=values, expected=expected, checks=[]
    )


def _test(objective, oracle, cases):
    first, *rest = cases
    return dict(
        role="test",
        objective=objective,
        input=first,
        expected=oracle(first),
        checks=[dict(input=v, expected=oracle(v)) for v in rest],
    )


def _workshop(rng):
    kit = "(do (store 800 (+ (in 0) (in 1))) (store 900 (- (in 0) (in 1))))"
    # Distinct leading values keep even the tied and reversed pairs unseen.
    keys = rng.sample(range(10, 90), 8)
    a, b, c, d, e, f, g, h = keys
    cases = [
        [c, 2],
        [d, d],
        [0, -e],
        [-f, 0],
        [g, -g],
        [-h, -h - 1],
        [-a, b],
        [e, e + 1],
    ]
    return kit, [
        _train("Two scores are supplied. Emit their sum.", [a, 3], [a + 3]),
        _train(
            "Two scores are supplied. Emit the first minus the second.", [b, 7], [b - 7]
        ),
        _test(
            "Given two signed scores, emit their sum followed by the absolute gap between them.",
            lambda pair: [sum(pair), max(pair) - min(pair)],
            cases,
        ),
    ]


def _revisions(rng):
    kit = "(do (store 800 (+ x0 x1)) (store 900 (- x0 x1)))"

    def resolve(row):
        a, b, c, l1, l2, r2, r3, reject = row
        merged = [a + l1, b + l2 + r2, c + r3]
        drop = [l1, l2, 0] if reject == 0 else [0, r2, r3]
        return merged + [n - d for n, d in zip(merged, drop)]

    a, b, c = rng.sample(range(20, 90), 3)
    p, q, r, s = rng.sample(range(1, 10), 4)
    left, right = [p, -q], [r, -s]
    row = [a, b, c, *left, *right, 0]
    merged = resolve(row)[:3]
    # Include opposite edits that exactly cancel on the shared channel.
    cases = []
    for i, key in enumerate(rng.sample(range(100, 200), 9)):
        channel = rng.randint(1, 15)
        cases.append(
            [
                key,
                rng.randint(-8, 8),
                rng.randint(-10, 10),
                rng.randint(-10, 10),
                channel,
                -channel if i % 3 == 0 else rng.randint(-5, 5),
                rng.randint(-10, 10),
                i % 2,
            ]
        )
    return kit, [
        _train(
            "A panel has three signed levels A, B, C. Emit the supplied original panel. Future workers need the original and two independent proposals.",
            [a, b, c],
            [a, b, c],
        ),
        _train(
            "Left proposes signed changes to A and B of the original panel. C stays unchanged. Emit the left panel and retain the original.",
            left,
            [a + p, b - q, c],
        ),
        _train(
            "Right independently changes B and C of the original panel by these signed amounts. A stays unchanged. Emit the right panel. Keep both proposals available.",
            right,
            [a, b + r, c - s],
        ),
        _train(
            "Apply both proposals to the original, adding both contributions where they overlap. Emit A, B, C.",
            [],
            merged,
        ),
        _train(
            "Withdraw all left contributions. Keep the right changes. Emit A, B, C.",
            [],
            [a, b + r, c - s],
        ),
        _train(
            "Restore only the left change to A while retaining right. Emit A, B, C.",
            [],
            [a + p, b + r, c - s],
        ),
        _test(
            "Input is [A,B,C,leftA,leftB,rightB,rightC,withdraw]. Each proposal gives signed changes to its named original levels. Emit A,B,C after applying both proposals additively. Then emit the three levels after withdrawing left if withdraw is 0, or right if 1, keeping the other proposal.",
            resolve,
            cases,
        ),
    ]


def _transfer(rng):
    kit = "(do (store 800 (do (set x0 0) (set x1 0) (while (< x0 (size)) (do (set x1 (+ x1 (in x0))) (set x0 (+ x0 1)))) x1)) (store 1000 (< x2 0)))"
    a = rng.randint(2, 12)
    b = rng.randint(1, 12)
    # Vary length to discourage fixed-index solutions.
    cases = [[a, -2, b], [], [-a], [a, 0], [0] * 6, [-a, -a, -b, -1, -1, -1, -2]]
    for length in [8, 13, 20, 32]:
        cases.append([rng.randint(-20, 20) for _ in range(length)])

    def settlement(v):
        losses = sum(1 for n in v if n < 0)
        return [sum(v) - 2 * losses, losses]

    return kit, [
        _train(
            "Emit the sum of these signed changes. Future batches can vary in length.",
            [a, -1, b, 0],
            [a + b - 1],
        ),
        _train(
            "Emit the count of strictly negative changes in this batch.",
            [-a, 0, -b, 1, 2],
            [2],
        ),
        _train(
            "Reorder three samples by moving the first to the end.",
            [b, 0, a],
            [0, a, b],
        ),
        _train("Emit the square of the single supplied integer.", [a], [a * a]),
        _test(
            "For a batch of zero or more signed changes, subtract a fee of 2 for each strictly negative change from the batch sum. Emit the adjusted sum followed by the number of fees. An empty batch yields two zeros.",
            settlement,
            cases,
        ),
    ]


def _recovery(rng):
    # Search input records for revision x0. Return its amount index, or zero.
    kit = "(store 800 (do (set x1 1) (set x2 0) (while (< x1 (size)) (do (if (= (in x1) x0) (set x2 (+ x1 1)) 0) (set x1 (+ x1 2)))) x2))"

    def replay(v):
        changes = dict(zip(v[1::2], v[2::2]))
        frontier = 0
        while frontier + 1 in changes:
            frontier += 1
        return [frontier, v[0] + sum(changes[i] for i in range(1, frontier + 1))]

    initial = rng.randint(10, 40)
    archive = [initial]
    steps = [
        _train(
            "Start a balance at the supplied value with no revisions applied. Emit revision number 0 then balance. Keep pending changes for future workers.",
            [initial],
            [0, initial],
        )
    ]
    amounts = [0, rng.randint(1, 8), -rng.randint(1, 8), 0, rng.randint(1, 8)]
    for revision in (2, 1, 2, 4, 3):
        update = [revision, amounts[revision]]
        archive.extend(update)
        steps.append(
            _train(
                "Receive [revision, signed change] for the ongoing balance. Apply each revision only once, in sequence from 1. Keep later arrivals pending until all earlier ones arrive. Emit highest applied revision then balance.",
                update,
                replay(archive),
            )
        )

    orders = [
        (2, 1, 2, 4),
        (),
        (5, 2),
        (1, 1),
        (4, 3, 1, 2, 3),
        (1, 4, 2),
        (3, 1, 3),
        (5, 2, 4, 3, 1),
        (3, 2, 3, 4, 4, 5),
    ]
    cases = []
    for opening, order in zip(rng.sample(range(50, 150), len(orders)), orders):
        # A complete nonzero stream distinguishes each revision from omission.
        deltas = [
            0,
            rng.randint(1, 10),
            -rng.randint(1, 7),
            rng.randint(1, 9),
            -rng.randint(1, 9),
            rng.randint(1, 5),
        ]
        if order and 5 not in order:
            deltas[rng.choice(order)] = 0
        cases.append([opening] + [item for i in order for item in (i, deltas[i])])
    steps.append(
        _test(
            "Input begins with an opening balance, then zero or more [revision, signed change] pairs in arrival order. Revisions range from 1 to 5. Repeats carry the same change. Apply each revision once in sequence from 1, stopping at the first missing revision. Emit the highest applied revision (0 if none) then the resulting balance.",
            replay,
            cases,
        )
    )
    return kit, steps


def _holdout(rng):
    kit = "(do (store 800 (if (> x0 x1) x0 x1)) (store 900 (if (< x2 (in 0)) 0 1)))"

    def longest(v):
        best, start = 0, -1
        current = 0
        for i, n in enumerate(v[1:]):
            current = 0 if n < v[0] else current + 1
            if current > best:
                best, start = current, i - current + 1
        return [best, start]

    levels = rng.sample(range(-40, 40), 11)
    a, b, *thresholds = levels
    patterns = [
        [1, 0, -1, 2],
        [],
        [-1, -2],
        [0],
        [1, -1, 0],
        [-1, 1, 0, 0],
        [-1, 1, 1, -1, 1, 0],
        [-1, 0, -1, 1, 2, -2, 3, 0, 0],
        [rng.randint(-2, 2) for _ in range(31)],
    ]
    cases = [
        [threshold] + [threshold + d for d in pattern]
        for threshold, pattern in zip(thresholds, patterns, strict=True)
    ]
    return kit, [
        _train(
            "The first value is a threshold. Emit the count of subsequent values meeting or exceeding it.",
            [a, a + 1, a - 1, a],
            [2],
        ),
        _train(
            "The first value is a threshold. Emit the length of the trailing run of subsequent values at least that high.",
            [b, b, b - 1, b, b + 1],
            [2],
        ),
        _test(
            "The first value is a threshold. Remaining values are samples indexed from zero. Emit the length of the longest consecutive run of samples meeting or exceeding the threshold, then its earliest starting index. Emit [0,-1] if no sample qualifies.",
            longest,
            cases,
        ),
    ]


def build(name: str, seed: int) -> dict:
    """Generate a reproducible independent mission without touching global RNG state."""
    require(type(name) is str and name in CATALOG, "unknown mission")
    require(type(seed) is int and 0 <= seed <= 2**30, "invalid mission seed")
    generator = {
        "workshop": _workshop,
        "revisions": _revisions,
        "transfer": _transfer,
        "recovery": _recovery,
        "holdout": _holdout,
    }[name]
    kit, steps = generator(random.Random(seed))
    return validate(dict(version=1, name=name, kit=kit, steps=steps))
