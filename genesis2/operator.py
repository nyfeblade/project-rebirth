"""Reserve bounded supervised runs and replay them before reporting success."""

import json
import os
from pathlib import Path

from .bare_reference import TOOL_LABEL
from . import (
    catalog,
    experiments,
    interactive,
    objectives,
    reports,
    schedule,
    workflows,
)
from .broker import driver_id, validate_lock
from .evidence import read_object
from .models import policy
from .isolation import require
from .offline import selection

COMMANDS = {
    "run": "run a new isolated world study",
    "resume": "fork a verified source into a new isolated study",
    "tools": "run a supervised tool session",
}


def commands(subs, model_arg):
    subs.add_parser("catalog", help="list built-in studies without running one")
    for name, description in COMMANDS.items():
        sub = subs.add_parser(name, help=description)
        sub.add_argument("lock", type=Path)
        if name == "resume":
            sub.add_argument("source", type=Path)
            selection(sub)
        sub.add_argument("log", type=Path, help="must be a fresh path")
        sub.add_argument(
            "--dry-run",
            action="store_true",
            help="check inputs and print limits without contacting Docker or a model",
        )
        model_arg(sub)
        sub.add_argument(
            "--reference",
            choices=list(
                schedule.TOOL_REFERENCES if name == "tools" else schedule.REFERENCES
            ),
            default="original",
            help="instruction and repair policy",
        )
        sub.add_argument("--seed", type=int, default=7)
        sub.add_argument("--input", help="JSON array of up to 32 integers for --goal")
        if name == "tools":
            direction = sub.add_mutually_exclusive_group()
            direction.add_argument(
                "--choose-order",
                action="store_true",
                help="show the whole public queue and let the model choose any open job on each action",
            )
            direction.add_argument(
                "--self-directed",
                action="store_true",
                help="agent decides when to advance, --steps caps the entire session (default 10)",
            )
            choice = sub.add_mutually_exclusive_group(required=True)
            choice.add_argument("--goal", help="ungraded objective")
            choice.add_argument(
                "--queue", type=Path, help="one public goal and input per action"
            )
            sub.add_argument(
                "--source", type=Path, help="continue a verified retained world"
            )
            selection(sub)
            sub.set_defaults(world=None)
            sub.add_argument(
                "--steps",
                type=int,
                help="1 to 10 native dispatches, default 3 with --goal",
            )
            continue
        group = sub.add_mutually_exclusive_group(required=True)
        group.add_argument("--mission", choices=objectives.CATALOG)
        group.add_argument(
            "--project",
            choices=catalog.PROJECTS,
            help="deliver a persistent executable",
        )
        group.add_argument(
            "--workflow",
            choices=workflows.CATALOG,
            help="prepare freely for recurring production jobs",
        )
        sub.add_argument(
            "--limit-bytes",
            type=int,
            help="production source cap with --workflow, default 4096",
        )
        group.add_argument("--custom", type=Path, help="graded JSON mission")
        group.add_argument("--goal", help="ungraded objective")
        for key, value in dict(
            worlds=1, generations=1, workers=1, tries=2, budget=500
        ).items():
            sub.add_argument(
                "--" + key,
                type=int,
                default=value,
                help=f"default {value}, maximum {schedule.LIMITS[key]}",
            )


def mission(a):
    limit = getattr(a, "limit_bytes", None)
    require(limit is None or a.workflow, "--limit-bytes requires --workflow")
    if a.goal is not None:
        return schedule.open_goal(
            a.goal, json.loads(a.input if a.input is not None else "[]")
        )
    require(a.input is None, "--input requires --goal")
    if a.workflow:
        return workflows.build(a.workflow, a.seed, 4096 if limit is None else limit)
    if a.custom:
        obj = read_object(a.custom, limit=1 << 20)
        if obj.get("version") in (2, 3):
            return experiments.validate_mission(obj)
        return objectives.validate(obj)
    if a.project:
        return catalog.build(a.project, a.seed)
    return objectives.build(a.mission, a.seed)


def _tool_config(a):
    if a.choose_order:
        require(
            a.queue is not None and a.input is None,
            "--choose-order requires --queue and no separate input",
        )
        return dict(
            choose_order=True,
            queue=read_object(a.queue),
            seed=a.seed,
            steps=10 if a.steps is None else a.steps,
        )
    if a.self_directed:
        if a.queue is not None:
            require(a.input is None, "queue sets its own input")
            queue = read_object(a.queue)
        else:
            stage = mission(a)["steps"][0]
            queue = dict(version=1, tasks=[dict(goal=a.goal, input=stage["input"])])
        return dict(
            self_direction=True,
            queue=queue,
            seed=a.seed,
            steps=10 if a.steps is None else a.steps,
        )
    if a.queue is not None:
        require(
            a.steps is None and a.input is None, "queue sets its own steps and input"
        )
        queue = read_object(a.queue)
        stages = interactive.queue_stages(queue)
        return dict(queue=queue, seed=a.seed, steps=len(stages))
    inputs = mission(a)["steps"][0]["input"]
    return dict(
        steps=3 if a.steps is None else a.steps, goal=a.goal, inputs=inputs, seed=a.seed
    )


def progress(row):
    serial = row.get("serial", row.get("index"))
    arm = row.get("arm", "open")
    r = row["receipt"]
    outcome = (
        "committed"
        if r["committed"]
        else "passed"
        if r["passed"]
        else ascii(r["error"])
    )
    if "advanced" in row:
        status = (
            "declared done"
            if row["advanced"]
            else "finish ignored"
            if row["finish"]
            else "action limit reached"
            if row["final"]
            else "continue"
        )
        outcome = f"goal {row['step'] + 1} · {outcome} · {status}"
    if "source_bytes" in r:
        outcome = (
            "retained" if r["retained"] else "temporary" if r["locked"] else "rejected"
        )
        if r["passed"] or r["error"]:
            outcome += " · " + ("passed" if r["passed"] else ascii(r["error"]))
        outcome += f" · {r['source_bytes'] if r['source_bytes'] is not None else '?'}/{r['limit']} bytes"
    elif "retained" in r:
        action = (
            "retained"
            if r["retained"]
            else "temporary"
            if r["committed"]
            else "rolled back"
        )
        outcome = action + " · " + ("passed" if r["passed"] else ascii(r["error"]))
    print(
        f"{serial:4} · world {row.get('world', 0) + 1} · {arm:8} · {outcome} · fuel {r['fuel']} · {len(r['touched'])} cells touched",
        flush=True,
    )


def dispatch(a, docker):
    if a.command == "catalog":
        return dict(
            ok=True,
            status="Available",
            missions=list(objectives.CATALOG),
            projects=list(catalog.PROJECTS),
            workflows=list(workflows.CATALOG),
        )
    require(a.log.parent.is_dir(), "journal parent directory is missing")
    if os.path.lexists(a.log):
        raise FileExistsError("choose a fresh journal path")
    identity = validate_lock(read_object(a.lock))
    references = (
        schedule.TOOL_REFERENCES if a.command == "tools" else schedule.REFERENCES
    )
    version = references[a.reference]
    parent = None
    source = None
    if a.command in ("resume", "tools"):
        source = a.source
        if source is not None:
            world = 1 if a.world is None else a.world
            parent = experiments.checkpoint(source, world - 1, a.at)
        else:
            require(
                a.at is None and a.world is None, "--at and --world require --source"
            )
    if a.command == "tools":
        config = _tool_config(a)
        meta = interactive.header(
            identity, a.model, config, driver_id(), version, parent=parent
        )
        maximum = config["steps"]
        label = "tools"
        kind = meta["format"]
        study = None
    else:
        study = mission(a)
        config = {key: getattr(a, key) for key in schedule.LIMITS}
        maximum = schedule.reserve(config, study)
        label = study["name"]
        kind = experiments.mission_format(study)
    plan = dict(
        ok=True,
        status="Planned",
        prompt_version=version,
        client=identity["profile"]["name"],
        model=a.model,
        weight_policy=policy(a.model),
        mission=label,
        format=kind,
        max_calls=maximum,
        max_generated_tokens=512 * maximum,
        image=identity["image"],
        parent_digest=parent["digest"] if parent else None,
        isolation="supervised",
        engine_checked=False,
    )
    if config.get("self_direction") or config.get("choose_order"):
        plan["goals"] = len(config["queue"]["tasks"])
        if config.get("choose_order"):
            plan["choose_order"] = True
    if study and kind == experiments.WORKFLOW:
        plan["production_limits"] = sorted(
            {s["limit"] for s in study["steps"] if s["role"] == "work"}
        )
    if a.dry_run:
        return plan
    if not a.json:
        display(plan)
    observe = None if a.json else progress
    with docker(a.socket) as d:
        if a.command == "tools":
            fp = interactive.run(
                a.log,
                d,
                identity,
                a.model,
                **config,
                observe=observe,
                version=version,
                parent=parent,
            )
        else:
            fp = experiments.run(
                a.log,
                d,
                identity,
                a.model,
                config,
                study,
                observe,
                parent=parent,
                version=version,
            )
    result = reports.summarize(a.log, source)
    require(result["digest"] == fp, "journal changed after run")
    return result


def display(data):
    if data["status"] == "Available":
        print("Available studies ·", ", ".join(data["missions"]))
        print("Persistent software · --project", ", ".join(data["projects"]))
        print("Recurring work · --workflow", ", ".join(data["workflows"]))
        print("Use --goal for open work or --custom for a graded JSON mission")
    else:
        print(
            data["client"],
            "·",
            data["model"],
            data["weight_policy"],
            "weights",
            "·",
            data["mission"],
            "· supervised container required",
            flush=True,
        )
        if data["prompt_version"] == schedule.BARE_TOOLS:
            print(TOOL_LABEL)
        if data.get("choose_order"):
            print("Model chooses order · all public requests visible")
        if "goals" in data:
            print(data["goals"], "self-directed goals · shared budget · ungraded")
        print(
            "Up to",
            data["max_calls"],
            "model calls ·",
            data["max_generated_tokens"],
            "generated tokens · preflight pending",
            flush=True,
        )
