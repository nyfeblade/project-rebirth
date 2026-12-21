"""World scheduling and public observations. No host paths or grader calls in prompts."""

from copy import deepcopy
import json

from .projects import construct
from .workflows import perform
from .broker import validate_task
from .diagnostics import feedback as diagnostic
from .isolation import require
from .world import World, equipped, submit


LIMITS = dict(worlds=100, generations=20, workers=4, tries=4, budget=14000, seed=2**30)
ARMS = ("inherit", "empty", "equipped")
PROMPT_VERSION = 1
BARE_TOOLS = 4
REFERENCES = {"original": 1, "sequence": 2, "diagnostic": 3}
TOOL_REFERENCES = REFERENCES | {"bare": BARE_TOOLS}
SEQUENCE = "To emit 19 and then 4, write (do (out 19) (out 4)). Each out takes only one number. All actions must be within one top-level expression."
REFERENCE = """You have a small integer computer. Return one JSON object with one string field program. Write one executable S-expression. Do not include prose or placeholders. All instructions use prefix notation with parentheses.
For a different objective, emitting the fourth input plus nine, a valid reply is {"program":"(out (+ (in 3) 9))"}.
(out n) appends one integer to the output. Returning a number alone does not emit anything. (in i) reads input at zero-based index i. (size) is input length.
Signed 32-bit integers. For example (+ 4 6) returns 10. Binary operations + - * / % = < >. Comparisons yield 1 or 0. (if condition yes no) selects one branch. (do expr expr ...) runs in order. (while condition body) repeats while nonzero. x0 through x255 are integer registers reset each turn. (set x0 3) assigns 3 to x0.
There are 4096 persistent integer cells numbered 0 through 4095. (put 70 x0) writes x0 to cell 70; (get 70) reads cell 70. (store 100 expr) saves the given expression as zero-terminated ASCII at address 100 without executing it. (call 100) runs the code there and returns its value, sharing registers, input, output and memory. Choose your own conventions.
Use printable ASCII on one line, at most 4096 characters and 20000 fuel. No other operations."""


def open_goal(text, inputs):
    require(
        type(text) is str
        and text.strip()
        and len(text) <= 768
        and text.isascii()
        and text.isprintable(),
        "objective needs 1 to 768 printable ASCII characters",
    )
    require(
        type(inputs) is list
        and len(inputs) <= 32
        and all(type(n) is int and -(2**31) <= n < 2**31 for n in inputs),
        "use up to 32 signed integer inputs",
    )
    return dict(
        version=1,
        name="open",
        kit="",
        steps=[dict(role="open", objective=text, input=inputs)],
    )


def reserve(config, mission):
    require(
        type(config) is dict and config.keys() == LIMITS.keys(),
        "invalid world configuration",
    )
    for name, cap in LIMITS.items():
        v = config[name]
        require(
            type(v) is int and (0 if name == "seed" else 1) <= v <= cap,
            "invalid " + name,
        )
    per = sum(
        3 if step["role"] in ("test", "release", "work") else config["workers"]
        for step in mission["steps"]
    )
    count = config["worlds"] * config["generations"] * config["tries"] * per
    require(count <= config["budget"], f"need a budget of at least {count} calls")
    return count


def check_version(version, *, tools=False):
    allowed = TOOL_REFERENCES if tools else REFERENCES
    require(
        type(version) is int and version in allowed.values(),
        "unknown machine reference version",
    )
    return version


def _delivery_prompt(state, stage, feedback, version):
    def compact(vector):
        return json.dumps(vector, separators=(",", ":"))

    requests = [
        compact(r["input"]) + " -> " + compact(r["expected"]) for r in stage["public"]
    ]
    lines = [
        REFERENCE if version == 1 else REFERENCE + "\n" + SEQUENCE,
        "Occupied cells (unlisted cells default to zero unless view truncated):",
        state.view(),
        "Build a persistent executable in memory. The final value of your construction program must be the address where the new executable starts. Do not emit output during construction. The value returned by store is its address. The caller will invoke the code later.",
        "Construction has empty input. Valid writes persist. Each scenario starts from a copy of your delivery. Requests in a scenario share cells. Each starts with zero registers and empty output. A public pass locks delivery.",
    ]
    if feedback:
        lines.append(feedback[:900])
    lines += [
        "Objective: " + stage["objective"],
        "Public scenario, input -> output:",
        *requests,
    ]
    text = "\n".join(lines)
    validate_task(text)
    return text


def _repair(response, receipt, version):
    explain = diagnostic if version == 3 else correction
    if "entry" not in receipt:
        return explain(response, receipt)
    status = (
        "Valid writes retained."
        if receipt["committed"]
        else "Construction rolled back."
    )
    fail = receipt["failure"]
    if fail:
        status += (
            f" Caller request {fail['index']} emitted "
            + str(fail["output"])[:150]
            + "."
        )
    return status + "\n" + explain(response, receipt)


def prompt(state, stage, feedback, *, version=PROMPT_VERSION, upcoming=()):
    """Use only selected public fields. The tests themselves never enter this path."""
    check_version(version)
    mode = stage["role"]
    if mode in ("build", "release"):
        return _delivery_prompt(state, stage, feedback, version)
    instructions = {
        "train": "Correct output commits your edits for future work. The target is not shown.",
        "test": "Solve for all valid inputs. A public success locks the program for fresh examples. Edits here are temporary.",
        "open": "Explore freely. Valid edits persist for future turns. There is no automated score.",
    }
    if mode in ("prepare", "work"):
        tip = "Minimize total program bytes over these jobs while solving as many as possible. Correctness comes first."
        if mode == "prepare":
            notice = "Preparation turn. Use this turn however you want. Sample input available. No output required. Valid writes persist."
            if upcoming:
                notice += (
                    f" Next {len(upcoming)} production jobs have program limits, in order, of "
                    + ", ".join(str(n) + " bytes" for n in upcoming)
                    + "."
                )
        else:
            notice = "Production job. Solve for all valid inputs. Public success locks the submission. No second attempt after that."
        instructions[mode] = (
            f"{notice} {tip} This turn's program limit is {stage['limit']} bytes including spaces. Longer programs will not run."
        )
    lines = [
        REFERENCE if version == 1 else REFERENCE + "\n" + SEQUENCE,
        instructions[mode],
        "Occupied cells (unlisted cells default to zero unless view truncated):",
        state.view(),
    ]
    if feedback:
        lines.extend(["Previous transaction discarded. Repair it.", feedback[:900]])
    lines.extend(
        ["Objective: " + stage["objective"], "Input: " + json.dumps(stage["input"])]
    )
    if mode in ("test", "work"):
        lines.append("Expected output: " + json.dumps(stage["expected"]))
    text = "\n".join(lines)
    validate_task(text)
    return text


def correction(response, receipt):
    # Retry feedback is discarded between workers and after any hidden grading.
    return (
        "Error: "
        + receipt["error"]
        + "\nEmitted: "
        + str(receipt["output"])[:240]
        + "\nSubmitted: "
        + ascii(response["raw"][:450])[:500]
    )


def play(
    config,
    mission,
    ask,
    emit,
    *,
    initial=None,
    on_commit=None,
    on_trace=None,
    version=PROMPT_VERSION,
):
    # Keep reservations and retry state private from caller-owned containers.
    config, mission = deepcopy((config, mission))
    reserve(config, mission)
    start = initial if initial is not None else World()
    worlds = [start] * config["worlds"]
    control = equipped(mission["kit"])
    serial = 0
    for generation in range(config["generations"]):
        for world, state in enumerate(worlds):
            for index, stage in enumerate(mission["steps"]):
                testing = stage["role"] in ("test", "release", "work")
                delivery = stage["role"] in ("build", "release")
                workflow = stage["role"] in ("prepare", "work")
                upcoming = []
                if stage["role"] == "prepare":
                    for following in mission["steps"][index + 1 :]:
                        if following["role"] == "prepare":
                            break
                        upcoming.append(following["limit"])
                shift = (generation + world + index) % 3
                order = (
                    ARMS[shift:] + ARMS[:shift]
                    if testing
                    else (stage["role"],) * config["workers"]
                )
                for worker, arm in enumerate(order):
                    scope = {
                        "inherit": state,
                        "empty": World(),
                        "equipped": control,
                    }.get(arm, state)
                    feedback = ""
                    written: set[int] = set()
                    for turn in range(1, config["tries"] + 1):
                        serial += 1
                        # Consecutive turns have unique seeds; the three arms are paired.
                        seed = (
                            config["seed"]
                            + (
                                ((generation * 100 + world) * 32 + index) * 4
                                + (0 if testing else worker)
                            )
                            * 4
                            + turn
                        )
                        text = prompt(
                            scope, stage, feedback, version=version, upcoming=upcoming
                        )
                        response = ask(text, seed)
                        if workflow:
                            updated, receipt = perform(
                                scope, stage, response["raw"], str(serial), arm
                            )
                        elif delivery:
                            updated, receipt = construct(
                                scope,
                                stage,
                                response["raw"],
                                str(serial),
                                earlier=written,
                            )
                            if receipt["committed"]:
                                written.update(receipt["touched"])
                            receipt["retained"] = receipt["committed"] and arm in (
                                "inherit",
                                "build",
                            )
                        else:
                            updated, receipt = submit(
                                scope, stage, response["raw"], str(serial)
                            )
                        final = receipt["locked"] or turn == config["tries"]
                        row = dict(
                            kind="attempt",
                            serial=serial,
                            world=world,
                            generation=generation,
                            worker=None if testing else worker,
                            step=index,
                            arm=arm,
                            seed=seed,
                            turn=turn,
                            final=final,
                            answer=response,
                            receipt=receipt,
                        )
                        emit(deepcopy(row))
                        if on_trace is not None:
                            on_trace(deepcopy(row), scope, updated)
                        if delivery or workflow:
                            scope = updated
                            retained = receipt["retained"]
                        else:
                            retained = not testing and receipt["committed"]
                        if retained:
                            state = updated
                            worlds[world] = state
                            if on_commit is not None:
                                on_commit(world, serial, state)
                        if final:
                            break
                        feedback = _repair(response, receipt, version)
    return worlds
