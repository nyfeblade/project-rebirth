"""A public set of assignments. The model selects one before every VM action."""

import json

from . import initiative
from .broker import _usage, validate_task
from .isolation import require

FORMAT = "genesis-tools-v4"
MAX_JOBS_BYTES = 1800
RULES = """You decide the order of the open assignments. On each action choose any one of their task numbers. You may switch between unfinished assignments. Reply with one JSON object with task (integer), program (one executable prefix expression as a string), finish (boolean). No prose.
Your program receives the chosen input. Successful actions share persistent cells. Set finish true if this action completes the chosen assignment or false to keep it open. Faults undo the action and keep the job open. No automatic grading. The action budget is shared."""


def stages(config):
    require(
        type(config) is dict
        and set(config) == {"choose_order", "queue", "steps", "seed"}
        and config["choose_order"] is True,
        "invalid order selection configuration",
    )
    jobs = initiative.stages(_ordered_config(config))
    require(len(jobs) >= 2, "provide at least two assignments for order selection")
    require(
        len(_visible(jobs, range(1, len(jobs) + 1)).encode()) <= MAX_JOBS_BYTES,
        "numbered public assignments exceed 1800 bytes",
    )
    return jobs


def _ordered_config(config):
    return dict(
        queue=config["queue"],
        steps=config["steps"],
        seed=config["seed"],
        self_direction=True,
    )


def _visible(jobs, choices):
    return json.dumps(
        [
            dict(task=i, goal=jobs[i - 1]["objective"], input=jobs[i - 1]["input"])
            for i in choices
        ],
        separators=(",", ":"),
    )


class Session(initiative.Session):
    def __init__(self, config, world, version):
        stages(config)
        super().__init__(_ordered_config(config), world, version)
        self.order: list[int] = []
        self.completed: list[int] = []

    @property
    def choices(self):
        return tuple(i for i in range(1, len(self.jobs) + 1) if i not in self.completed)

    def task(self):
        require(not self.done, "session already ended")
        lines = [RULES, initiative.MACHINE]
        if self.version != 1:
            lines.append(initiative.SEQUENCE)
        lines.extend(
            [
                f"Action {self.index} of {self.limit}. Occupied cells (others zero unless truncated):",
                self.world.view(),
            ]
        )
        if self.previous:
            prev = self.previous
            r = prev["receipt"]
            lines.append(f"Last choice: task {prev['step'] + 1}.")
            if self.version == 3 and not r["committed"]:
                lines.append(
                    initiative.feedback(
                        dict(raw=json.dumps(dict(program=prev["program"]))), r
                    )
                )
            else:
                lines.extend(
                    [
                        "Last program: " + prev["program"][:360],
                        "Committed." if r["committed"] else "Discarded. " + r["error"],
                        "Last output: " + str(r["output"])[:300],
                        "Last value: " + str(r["value"]),
                    ]
                )
            lines.append(
                f"{len(r['changed'])} cells changed. Assignment "
                + ("closed." if prev["advanced"] else "still open.")
            )
        lines.extend(["Open assignments:", _visible(self.jobs, self.choices)])
        text = "\n".join(lines)
        validate_task(text)
        return text

    def select(self, raw):
        obj = initiative.envelope(raw, choice=True)
        require(
            type(obj["task"]) is int and obj["task"] in self.choices,
            "choose an open assignment number",
        )
        return obj

    def accept(self, answer):
        task = self.task()
        _usage(answer)
        action = self.select(answer["raw"])
        job = action["task"]
        event, value = self._run(
            task,
            answer,
            job - 1,
            self.order.count(job) + 1,
            action["program"],
            action["finish"],
        )
        self.order.append(job)
        if event["advanced"]:
            self.completed.append(job)
            self.declared += 1
        self.previous = event
        return event, value

    def summary(self):
        require(self.done, "session still active")
        return dict(
            reason="limit" if self.choices else "declared",
            actions=self.used,
            goals=len(self.jobs),
            declared=self.declared,
            unstarted=len(self.jobs) - len(set(self.order)),
            order=list(self.order),
            completed=list(self.completed),
            pending=list(self.choices),
        )
