"""Public controller for a self-directed assignment queue. No interpreter privileges."""

import json

from .broker import _usage, text_id, validate_seed, validate_task
from .diagnostics import feedback
from .endpoint import observation
from .evidence import digest
from .isolation import require, Refused
from . import bare_reference
from .schedule import BARE_TOOLS, REFERENCE, SEQUENCE, check_version, open_goal
from .transport import decode, encode
from .world import submit

FORMAT = "genesis-tools-v3"


def queue_stages(queue):
    require(
        type(queue) is dict
        and set(queue) == {"version", "tasks"}
        and type(queue["version"]) is int
        and queue["version"] == 1,
        "invalid task queue",
    )
    items = queue["tasks"]
    require(
        type(items) is list and 1 <= len(items) <= 10, "use 1 through 10 queued tasks"
    )
    result = []
    for item in items:
        require(
            type(item) is dict and set(item) == {"goal", "input"}, "invalid queued task"
        )
        result.append(open_goal(item["goal"], item["input"])["steps"][0])
    return result


def stages(config):
    require(
        type(config) is dict
        and set(config) == {"queue", "steps", "self_direction", "seed"}
        and config["self_direction"] is True,
        "invalid self-directed session",
    )
    items = queue_stages(config["queue"])
    limit = config["steps"]
    require(
        type(limit) is int and len(items) <= limit <= 10,
        "reserve at least one action per goal and at most 10 in total",
    )
    validate_seed(config["seed"])
    validate_seed(config["seed"] + limit - 1)
    return items


def envelope(raw, *, choice=False):
    require(type(raw) is str and 0 < len(raw) <= 65536, "expected a decision")
    try:
        obj = decode(raw.encode())
    except UnicodeError:
        raise Refused("invalid decision encoding") from None
    keys = {"program", "finish", "task"} if choice else {"program", "finish"}
    require(
        set(obj) == keys and type(obj["finish"]) is bool,
        "one program and a boolean finish required",
    )
    program = obj["program"]
    require(
        type(program) is str
        and 1 <= len(program) <= 4096
        and program.isascii()
        and program.isprintable(),
        "model reply outside MCP program schema",
    )
    return obj


def parse(raw):
    obj = envelope(raw)
    return obj["program"], obj["finish"]


FIELDS = """You have a small integer computer. Return exactly one JSON object with two fields. program is one executable S-expression in prefix notation. finish is a boolean. No prose or placeholders."""
DEMO = """For a different objective, emitting the fourth input plus nine and finishing, a reply is {"program":"(out (+ (in 3) 9))","finish":true}."""
CONTROL = """You control how much time to spend on each assignment. Set finish to false to work further on this one. Set finish to true to move on after this program runs successfully. Faults roll back this action and keep you on this assignment. Only the cells persist across assignments. The action limit is shared."""
RULES = "\n".join((FIELDS, DEMO, CONTROL))
MACHINE = REFERENCE[REFERENCE.index("(out n)") :]


def instructions(version, rules, bare_rules):
    if version == BARE_TOOLS:
        return [bare_rules, "The program is " + bare_reference.EXPRESSION]
    return [rules, MACHINE] if version == 1 else [rules, MACHINE, SEQUENCE]


class Session:
    """Use the very same transitions in live execution and offline replay."""

    def __init__(self, config, world, version):
        self.jobs = stages(config)
        self.version = check_version(version, tools=True)
        self.world = world
        self.seed = config["seed"]
        self.limit = config["steps"]
        self.used = 0
        self.declared = 0
        self.turn = 1
        self.previous: dict | None = None

    @property
    def index(self):
        return self.used + 1

    @property
    def done(self):
        return self.used == self.limit or self.declared == len(self.jobs)

    def task(self):
        require(not self.done, "session already ended")
        stage = self.jobs[self.declared]
        lines = instructions(self.version, RULES, FIELDS + "\n" + CONTROL)
        lines.extend(
            [
                f"Action {self.index} of {self.limit}. Assignment {self.declared + 1} of {len(self.jobs)}.",
                "Occupied cells (unlisted cells default to zero unless view truncated):",
                self.world.view(),
            ]
        )
        if self.previous:
            last = self.previous
            r = last["receipt"]
            if self.version == 3 and not r["committed"]:
                # Diagnostics only need the machine program. The decision envelope
                # has a different schema and the VM never receives its finish flag.
                lines.append(
                    feedback(dict(raw=json.dumps(dict(program=last["program"]))), r)
                )
            else:
                lines.extend(
                    [
                        "Last program: " + last["program"][:500],
                        "Committed." if r["committed"] else "Discarded. " + r["error"],
                        "Last output: " + str(r["output"])[:500],
                        "Last value: " + str(r["value"]),
                    ]
                )
        lines.extend(
            ["Objective: " + stage["objective"], "Input: " + json.dumps(stage["input"])]
        )
        task = "\n".join(lines)
        validate_task(task)
        return task

    def accept(self, answer):
        task = self.task()
        _usage(answer)
        program, finish = parse(answer["raw"])
        event, value = self._run(
            task, answer, self.declared, self.turn, program, finish
        )
        if event["advanced"]:
            self.declared += 1
            self.turn = 1
            self.previous = None
        else:
            self.turn += 1
            self.previous = event
        return event, value

    def _run(self, task, answer, step, turn, program, finish):
        """The selected assignment determines input. Only program reaches the VM."""
        stage = self.jobs[step]
        world, receipt = submit(
            self.world, stage, json.dumps(dict(program=program)), str(self.index)
        )
        value = observation(world, receipt)
        advance = finish and receipt["committed"]
        event = dict(
            index=self.index,
            step=step,
            turn=turn,
            seed=self.seed + self.used,
            task_sha256=text_id(task),
            answer=answer,
            program=program,
            finish=finish,
            advanced=advance,
            final=advance or self.index == self.limit,
            receipt=receipt,
            returned=digest(encode(value)),
        )
        self.used += 1
        self.world = world
        return event, value

    def summary(self):
        require(self.done, "session still active")
        unstarted = len(self.jobs) - self.declared - int(self.previous is not None)
        return dict(
            reason="declared" if self.declared == len(self.jobs) else "limit",
            actions=self.used,
            declared=self.declared,
            goals=len(self.jobs),
            unstarted=unstarted,
        )
