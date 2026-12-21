"""Pure scheduling and atomic delivery for optional agent-built automation."""

from dataclasses import dataclass
import re

from .actions import parse_program
from .evidence import digest
from .isolation import Refused, require
from .machine import VECTOR, execute
from .schedule import open_goal
from .transport import encode
from .world import World, _reused

MAX_REQUESTS = 256
MAX_SHEET = 1 << 20


def requests(plan):
    """Check the entire schedule before returning even the first request."""
    require(
        type(plan) is dict
        and set(plan) == {"version", "name", "blocks"}
        and type(plan["version"]) is int
        and plan["version"] == 1
        and type(plan["name"]) is str
        and re.fullmatch("[a-z][a-z0-9_]{0,39}", plan["name"])
        and type(plan["blocks"]) is list
        and 1 <= len(plan["blocks"]) <= 32,
        "use a named version 1 stream with 1 through 32 blocks",
    )
    tasks = []
    for block, item in enumerate(plan["blocks"], 1):
        require(
            type(item) is dict
            and set(item) == {"goal", "inputs"}
            and type(item["inputs"]) is list
            and 1 <= len(item["inputs"]) <= MAX_REQUESTS - len(tasks),
            "use nonempty blocks with at most 256 requests in total",
        )
        for i, inputs in enumerate(item["inputs"]):
            open_goal(item["goal"], inputs)
            tasks.append(
                dict(
                    serial=len(tasks) + 1,
                    block=block,
                    position=i + 1,
                    remaining=len(item["inputs"]) - i,
                    goal=item["goal"],
                    input=list(inputs),
                )
            )
    require(len(encode(plan)) <= 65536, "stream plan exceeds 65536 bytes")
    return iter(tasks)


def targets(plan, sheet):
    tasks = list(requests(plan))
    require(
        type(sheet) is dict
        and set(sheet) == {"version", "plan", "outputs"}
        and type(sheet["version"]) is int
        and sheet["version"] == 1
        and encode(sheet["plan"]) == encode(plan)
        and type(sheet["outputs"]) is list
        and len(sheet["outputs"]) == len(tasks),
        "supply a version 1 answer sheet for this exact plan",
    )
    for values in sheet["outputs"]:
        require(
            type(values) is list
            and 1 <= len(values) <= VECTOR
            and all(type(n) is int and -(2**31) <= n < 2**31 for n in values),
            "each expected output needs 1 through 256 signed integers",
        )
    require(len(encode(sheet)) <= MAX_SHEET, "answer sheet exceeds 1 MiB")
    return [list(v) for v in sheet["outputs"]]


@dataclass(frozen=True)
class State:
    world: World = World()
    address: int | None = None


def _run(world, task, kind, source, invalid=""):
    result = execute(source, task["input"], world.cells)
    error = invalid or result["error"]
    if kind != "model" and not error and not result["output"]:
        error = "handler gave no output"
    part = dict(
        kind=kind,
        receipt=digest(encode(result)),
        fuel=result["fuel"],
        writes=len(result["touched"]),
        error=error,
        value=result["value"],
        calls=result["calls"],
        retained=False,
    )
    return result, part


def _delivery(before, world, retained, parts, error):
    # Commit a whole request. An invocation following installation starts a
    # fresh VM transaction, so its local "inherited" origin may refer to bytes
    # written earlier in this same request. Exclude those bytes from credit.
    touched = set()
    eligible = []
    for result in retained:
        for call in result["calls"]:
            start = call["address"]
            if touched.isdisjoint(range(start, start + call["bytes"] + 1)):
                eligible.append(call)
        touched.update(result["touched"])
    fuel = sum(p["fuel"] for p in parts)
    return dict(
        before=before.identity(),
        after=world.identity(),
        passed=None,
        committed=bool(retained),
        locked=bool(retained),
        output=retained[-1]["output"] if retained else [],
        value=retained[-1]["value"] if retained else None,
        error=error,
        fuel=fuel,
        public_fuel=fuel,
        private_reused=[],
        probes=0,
        checks=[],
        calls=[c for p in parts for c in p["calls"]],
        touched=sorted(touched),
        changed={
            str(i): world.cells[i]
            for i in sorted(touched)
            if before.cells[i] != world.cells[i]
        },
        reused=_reused(before, eligible),
        occupancy=sum(n != 0 for n in world.cells),
    )


def step(state, task, choose, *, manual):
    """One request. An automatic miss spends fuel and cannot change the retry."""
    require(type(manual) is bool, "select the stream policy")
    before = state.world
    prior = state.address if task["position"] > 1 and not manual else None
    parts = []
    retained = []
    writer = str(task["serial"])
    answer = None
    world = before
    address = None
    reason = ""
    route = "failed"
    if prior is not None:
        automatic, part = _run(before, task, "automatic", f"(call {prior})")
        parts.append(part)
        reason = part["error"]
        if not reason:
            world = before.apply(automatic, writer)
            retained.append(automatic)
            address = prior
            route = "automatic"
    if not retained:
        answer = choose(reason)
        invalid = ""
        try:
            source = parse_program(answer["raw"])
        except Refused as exc:
            source = ""
            invalid = str(exc)
        proposal, part = _run(before, task, "model", source, invalid)
        parts.append(part)
        if not part["error"]:
            staged = before.apply(proposal, writer)
            if proposal["output"]:
                world = staged
                retained.append(proposal)
                route = "direct"
            elif manual:
                part["error"] = "manual request needs output"
            else:
                entry = proposal["value"]
                activation, part = _run(staged, task, "activate", f"(call {entry})")
                parts.append(part)
                if not part["error"]:
                    world = staged.apply(activation, writer)
                    retained.extend([proposal, activation])
                    address = entry
                    route = "install"
    for i in range(1, len(retained) + 1):
        parts[-i]["retained"] = True
    receipt = _delivery(before, world, retained, parts, parts[-1]["error"])
    event = dict(
        serial=task["serial"],
        step=task["serial"] - 1,
        block=task["block"],
        position=task["position"],
        route=route,
        prior=prior,
        handler=address,
        answer=answer,
        parts=parts,
        receipt=receipt,
    )
    return State(world, address), event
