"""Cost-sensitive practice and production on the same integer computer."""

from __future__ import annotations

import random

from .actions import parse_program
from .isolation import Refused, require
from .machine import SOURCE
from .objectives import validate as validate_mission
from .world import submit

VERSION = 3
CATALOG = ("orders", "rotation")


def _limit(value):
    require(
        type(value) is int and 1 <= value <= SOURCE,
        "use a source limit from 1 through 4096 bytes",
    )
    return value


def validate(obj):
    require(
        type(obj) is dict
        and set(obj) == {"version", "kit", "name", "steps"}
        and type(obj["version"]) is int
        and obj["version"] == VERSION,
        "invalid workflow",
    )
    stages = obj["steps"]
    require(
        type(stages) is list and 1 <= len(stages) <= 32, "expected 1..32 workflow steps"
    )
    # The existing mission validator owns vector checks and cross-stage
    # exclusion of all public inputs from the private grading cases.
    steps = []
    for stage in stages:
        require(
            type(stage) is dict and stage.get("role") in ("prepare", "work"),
            "invalid workflow role",
        )
        preparing = stage["role"] == "prepare"
        fields = {"role", "objective", "input", "limit"}
        if not preparing:
            fields.update(("expected", "checks"))
        require(set(stage) == fields, "invalid workflow fields")
        _limit(stage["limit"])
        steps.append(
            dict(
                role="train" if preparing else "test",
                objective=stage["objective"],
                input=stage["input"],
                expected=stage.get("expected", []),
                checks=stage.get("checks", []),
            )
        )
    require(
        any(s["role"] == "test" for s in steps), "workflow requires production work"
    )
    validate_mission(dict(obj, version=1, steps=steps))
    return obj


def perform(state, stage, raw, writer, arm):
    preparing = stage["role"] == "prepare"
    require(
        (preparing and arm == "prepare")
        or (stage["role"] == "work" and arm in ("inherit", "empty", "equipped")),
        "invalid workflow scope",
    )
    limit = _limit(stage["limit"])
    require(type(raw) is str, "expected a text submission")
    try:
        wire_bytes = len(raw.encode("utf-8"))
    except UnicodeError:
        raise Refused("invalid submission encoding") from None
    size = None
    try:
        size = len(parse_program(raw).encode("utf-8"))
    except (Refused, UnicodeError):
        # submit still reports the precise parse or source failure.
        pass
    over = size is not None and size > limit
    refused = f"program has {size} bytes, maximum {limit}" if over else ""
    stage = dict(stage, role="open" if preparing else "test")
    updated, r = submit(
        state, stage, raw, writer, refused=refused, publish=arm == "inherit"
    )
    r.update(
        source_bytes=size,
        wire_bytes=wire_bytes,
        over_limit=over,
        limit=limit,
        retained=r["committed"],
    )
    return updated, r


def build(name, seed, limit=SOURCE):
    require(type(name) is str and name in CATALOG, "unknown workflow")
    require(type(seed) is int and 0 <= seed <= 2**30, "invalid workflow seed")
    _limit(limit)
    rng = random.Random(seed)
    product = "Two signed integers arrive. Emit their product."
    fee = "Two signed integers arrive. Emit their product followed by that product plus 5."
    sequence = (
        [product] * 6
        if name == "orders"
        else [product, product, fee, fee, product, fee]
    )
    kit = "(store 800 (out (* (in 0) (in 1))))"
    if name == "rotation":
        kit = f"(do {kit} (store 900 (do (out (* (in 0) (in 1))) (out (+ (* (in 0) (in 1)) 5)))))"
    numbers = iter(rng.sample(range(11, 201), 64))

    def request(goal, sign, other):
        x = sign * next(numbers)
        total = x * other
        return dict(
            input=[x, other],
            expected=[total] if goal == product else [total, total + 5],
        )

    steps = []
    for i, goal in enumerate(sequence):
        if goal not in sequence[:i]:
            steps.append(
                dict(
                    role="prepare",
                    objective=goal,
                    input=[next(numbers), rng.randint(2, 9)],
                    limit=SOURCE,
                )
            )
        tasks = [
            request(goal, s, n)
            for s, n in ((1, 0), (1, -4), (-1, 7), (-1, -3), (1, 1), (1, 13))
        ]
        # Cover the other zero position without perturbing the public sequence.
        tasks.append(
            dict(input=[0, -(i + 1)], expected=[0] if goal == product else [0, 5])
        )
        example = request(goal, 1, rng.randint(2, 9))
        steps.append(
            dict(role="work", objective=goal, **example, checks=tasks, limit=limit)
        )
    return validate(dict(version=VERSION, name=name, steps=steps, kit=kit))
