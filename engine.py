"""Frozen-model worlds. Only prompt() crosses the inference boundary."""

import json
import random

from vm import judge

# name, problem, reference implementation for equipped and scripted arms, oracle
TASKS = (
    (
        "total",
        "Sum all integers in x. The empty list totals 0.",
        "x[0]+total(x[1:]) if len(x) else 0",
        sum,
    ),
    ("flip", "Reverse the sequence of changes x.", "x[::-1]", lambda x: x[::-1]),
    (
        "clean",
        "Remove every rejected change (value 0), preserving order.",
        "((x[:1] if x[0] else [])+clean(x[1:])) if len(x) else []",
        lambda x: [v for v in x if v],
    ),
    (
        "join",
        "Combine two interleaved histories. Return even-indexed changes followed by odd-indexed changes, counting from zero.",
        "x[::2]+x[1::2]",
        lambda x: x[::2] + x[1::2],
    ),
    (
        "undo",
        "Restore the prefix before the final two changes. Return [] if too short.",
        "x[:-2]",
        lambda x: x[:-2],
    ),
)
KIT = {name: body for name, _, body, _ in TASKS}
ARMS = ["inherit", "empty", "equipped"]
LIMITS = dict(worlds=100, generations=20, workers=4, tries=4, seed=2**30, budget=14000)


def validate(c):
    if set(c) != set(LIMITS) | {"select"} or type(c["select"]) is not bool:
        raise ValueError("invalid configuration")
    for key, upper in LIMITS.items():
        if (
            type(c[key]) is not int
            or not (0 if key == "seed" else 1) <= c[key] <= upper
        ):
            raise ValueError("invalid " + key)
    calls = c["worlds"] * c["generations"] * (c["workers"] + 3) * c["tries"]
    if calls > c["budget"]:
        raise ValueError(f"needs budget of {calls} calls")
    return calls


def parents(scores):
    sources = list(range(len(scores)))
    for i in range(0, len(scores) - 1, 2):
        if scores[i] != scores[i + 1]:
            winner = i if scores[i] > scores[i + 1] else i + 1
            sources[i : i + 2] = [winner, winner]
    return sources


def problem(index, seed, test):
    name, instruction, _, solve = TASKS[index]
    rng = random.Random(seed)
    if test:
        instruction += " Then " + (
            "multiply the result by 2."
            if index == 0
            else "append the sum of the ORIGINAL input as one final integer."
        )

    def case(x):
        result = solve(x)
        if test:
            result = result * 2 if index == 0 else result + [sum(x)]
        return x, result

    public = [case(x) for x in ([], [0], [3, 0, -1, 2], [-3, 4, 0, 0, 1])]
    public[-1] = case([rng.randint(-13, 5), 4, 0, 0, 1])
    hidden = (
        [
            case([rng.choice([0, rng.randint(-30, 30)]) for _ in range(n)])
            for n in range(6, 18)
        ]
        if test
        else []
    )
    return name, instruction, public, hidden


def prompt(bank, instruction, public, error):
    return f"""Solve this task for any integer list x. Only JSON. The write object defines unary functions with implicit parameter x. Each key is a name, its value a Python expression string for the body or null to delete. run is a string expression computing the answer from x.
Example for a DIFFERENT problem: {{"write":{{"triple":"3*x"}},"run":"triple(x)"}}.
Available operations ONLY: integers, flat lists, + - * // %, comparisons, list indexing and slicing, len(x), calls to defined functions, a if condition else b. No other builtins, lambda, loops or comprehensions. For recursion use len(x) for the base case. Each expression <=240 characters. Names start lowercase. Passing definitions persist in training. You may use existing functions with write {{}}.
Existing definitions: {json.dumps(bank, sort_keys=True)}
TASK: {instruction}
Examples [input, expected]: {json.dumps(public)}
{error}
Every function except len must be defined. No sum builtin. Recursion must terminate."""


def demo(message, seed):
    """Transparent positive control. Never selected on inference failure."""
    bank = json.loads(message.split("Existing definitions: ")[1].splitlines()[0])
    name = next(n for n, task, _, _ in TASKS if "TASK: " + task in message)
    write = {} if name in bank else {name: KIT[name]}
    expr = name + "(x)"
    if " Then " in message.split("TASK: ")[1].splitlines()[0]:
        if name != "total" and "total" not in bank:
            write["total"] = KIT["total"]
        expr += "*2" if name == "total" else "+[total(x)]"
    return dict(
        raw=json.dumps(dict(write=write, run=expr)), input=0, output=0, seconds=0.0
    )


def attempt(c, ask, emit, bank, index, seed, arm, world, generation, worker):
    name, instruction, public, hidden = problem(index, seed, arm != "train")
    feedback = ""
    for turn in range(1, c["tries"] + 1):
        answer = ask(prompt(bank, instruction, public, feedback), seed + turn)
        result = judge(bank, answer["raw"], public)
        locked = result["ok"]
        if locked and hidden:
            private = judge(bank, answer["raw"], hidden)
            result["fuel"] += private["fuel"]
            result["used"] = sorted(set(result["used"] + private["used"]))
            if not private["ok"]:
                result.update(ok=False, error="held-out failure", bank=bank)
        final = locked or turn == c["tries"]
        emit(
            dict(
                world=world,
                generation=generation,
                worker=worker,
                arm=arm,
                task=name,
                seed=seed + turn,
                turn=turn,
                final=final,
                before=bank,
                answer=answer,
                **result,
            )
        )
        if final:
            return result
        feedback = (
            "Previous proposal (discarded): "
            + ascii(answer["raw"][:650])
            + "\nCorrect this error: "
            + ascii(result["error"][:300])
        )


def Play(config, ask, emit):
    validate(config)
    worlds = [{} for _ in range(config["worlds"])]
    for g in range(config["generations"]):
        scores = []
        for w, bank in enumerate(worlds):
            seed = config["seed"] + (100 * g + w) * 100
            score = 0
            for worker in range(config["workers"]):
                index = (g * config["workers"] + worker) % len(TASKS)
                result = attempt(
                    config,
                    ask,
                    emit,
                    bank,
                    index,
                    seed + 10 * worker,
                    "train",
                    w,
                    g,
                    worker,
                )
                bank = result["bank"]
                score += int(result["ok"])
            worlds[w] = bank
            scores.append(score)
            offset = (g + w) % 3
            for arm in ARMS[offset:] + ARMS[:offset]:
                initial = {"inherit": bank, "empty": {}, "equipped": KIT}[arm]
                attempt(config, ask, emit, initial, index, seed + 50, arm, w, g, None)
        if config["select"]:
            sources = parents(scores)
            emit(dict(arm="selection", generation=g, parents=sources, scores=scores))
            worlds = [worlds[i].copy() for i in sources]
