"""Reserve bounded supervised runs and replay them before reporting success."""

import json
import os
from pathlib import Path

from . import catalog, experiments, interactive, objectives, reports, schedule
from .broker import driver_id, validate_lock
from .evidence import read_object
from .isolation import require
from .offline import selection

COMMANDS = {
    "run": "run a new isolated world study",
    "resume": "fork a verified source into a new isolated study",
    "tools": "run a supervised native MCP session",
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
            choices=list(schedule.REFERENCES),
            default="original",
            help="instruction and repair policy",
        )
        sub.add_argument("--seed", type=int, default=7)
        sub.add_argument("--input", help="JSON array of up to 32 integers for --goal")
        if name == "tools":
            sub.add_argument("--goal", required=True, help="ungraded objective")
            sub.add_argument(
                "--steps", type=int, default=3, help="1 to 10 native dispatches"
            )
            continue
        group = sub.add_mutually_exclusive_group(required=True)
        group.add_argument("--mission", choices=objectives.CATALOG)
        group.add_argument(
            "--project",
            choices=catalog.PROJECTS,
            help="deliver a persistent executable",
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
    if a.goal is not None:
        return schedule.open_goal(
            a.goal, json.loads(a.input if a.input is not None else "[]")
        )
    require(a.input is None, "--input requires --goal")
    if a.custom:
        obj = read_object(a.custom, limit=1 << 20)
        if obj.get("version") == 2:
            return experiments.validate_mission(obj)
        return objectives.validate(obj)
    if a.project:
        return catalog.build(a.project, a.seed)
    return objectives.build(a.mission, a.seed)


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
    if "retained" in r:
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
        )
    require(a.log.parent.is_dir(), "journal parent directory is missing")
    if os.path.lexists(a.log):
        raise FileExistsError("choose a fresh journal path")
    identity = validate_lock(read_object(a.lock))
    version = schedule.REFERENCES[a.reference]
    study = mission(a)
    parent = None
    source = None
    if a.command == "resume":
        source = a.source
        parent = experiments.checkpoint(source, a.world - 1, a.at)
    if a.command == "tools":
        config = dict(
            steps=a.steps, goal=a.goal, inputs=study["steps"][0]["input"], seed=a.seed
        )
        interactive.header(identity, a.model, config, driver_id(), version)
        maximum = a.steps
        label = "tools"
    else:
        config = {key: getattr(a, key) for key in schedule.LIMITS}
        maximum = schedule.reserve(config, study)
        label = study["name"]
    plan = dict(
        ok=True,
        status="Planned",
        prompt_version=version,
        client=identity["profile"]["name"],
        model=a.model,
        mission=label,
        format=interactive.FORMAT
        if a.command == "tools"
        else experiments.DELIVERY
        if study["version"] == 2
        else experiments.FORMAT,
        max_calls=maximum,
        max_generated_tokens=512 * maximum,
        image=identity["image"],
        parent_digest=parent["digest"] if parent else None,
        isolation="supervised",
        engine_checked=False,
    )
    if a.dry_run:
        return plan
    if not a.json:
        display(plan)
    observe = None if a.json else progress
    with docker(a.socket) as d:
        if a.command == "tools":
            fp = interactive.run(
                a.log, d, identity, a.model, **config, observe=observe, version=version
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
        print("Use --goal for open work or --custom for a graded JSON mission")
    else:
        print(
            data["client"],
            "·",
            data["model"],
            "·",
            data["mission"],
            "· supervised container required",
            flush=True,
        )
        print(
            "Up to",
            data["max_calls"],
            "model calls ·",
            data["max_generated_tokens"],
            "generated tokens · preflight pending",
            flush=True,
        )
