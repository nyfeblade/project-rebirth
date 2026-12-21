"""Bind operator expectations to open work after replay. Never feed results back."""

from copy import deepcopy
from pathlib import Path
import stat

from . import vm_calls
from . import interactive, series
from .evidence import digest, read_object
from .isolation import require
from .machine import VECTOR, execute
from .objectives import _vector
from .transport import encode

MAX_SHEET = 2 << 20
MAX_CHECKS = 256


def _tasks(config):
    if "queue" in config:
        return config["queue"]["tasks"]
    return [dict(goal=config["goal"], input=config["inputs"])] * config["steps"]


def _session(path, parent=None):
    actions = []

    def trace(row, before, after):
        # Retain no raw answers, VM call logs or writer arrays across sessions.
        receipt = row["receipt"]
        action = dict(
            index=row["index"],
            step=row.get("step"),
            advanced=row.get("advanced"),
            program=row["program"],
            committed=receipt["committed"],
            vm_calls=vm_calls.observe(receipt["calls"]),
            prior_calls=sum(entry["count"] for entry in receipt["reused"]),
            fuel=receipt["fuel"],
            output=receipt["output"],
            tokens=row["answer"]["input"] + row["answer"]["output"],
        )
        actions.append((action, before.cells))

    result = interactive.replay(path, on_trace=trace, parent_path=parent)
    config = result.header["config"]
    mode = (
        "choice"
        if config.get("choose_order")
        else "directed"
        if config.get("self_direction")
        else "fixed"
    )
    tasks = _tasks(config)
    jobs = [[] for _ in tasks]
    for row, cells in actions:
        index = row["index"] - 1 if mode == "fixed" else row["step"]
        jobs[index].append((row, cells))
    return result.digest, dict(
        mode=mode,
        tasks=tasks,
        jobs=jobs,
        parent=result.header.get("parent") is not None,
    )


def _source(path, parent):
    path = Path(path)
    if stat.S_ISDIR(path.lstat().st_mode):
        require(parent is None, "series already contains its parents")
        verified = series.replay(path)
        sessions = []
        for member in verified["sessions"]:
            actual, batch = _session(series.location(path, member["index"]))
            require(
                actual == member["digest"], "series member changed after verification"
            )
            sessions.append(batch)
        return verified["digest"], "series", sessions
    actual, batch = _session(path, parent)
    ancestry = (
        "verified"
        if parent is not None
        else "unconfirmed"
        if batch["parent"]
        else "root"
    )
    return actual, ancestry, [batch]


def rubric(path, *, kind="record", parent=None):
    if kind == "record":
        _, _, sessions = _source(path, parent)
        groups = [batch["tasks"] for batch in sessions]
    else:
        require(
            parent is None and kind in ("plan", "queue"),
            "select an existing queue or plan",
        )
        data = read_object(path)
        if kind == "plan":
            groups = [_tasks(c) for c in series.configs(data)]
        else:
            interactive.queue_stages(data)
            groups = [data["tasks"]]
    return dict(
        version=1,
        sessions=[
            [deepcopy(task) | dict(expect=None) for task in group] for group in groups
        ],
    )


def _output(values):
    require(
        type(values) is list
        and len(values) <= VECTOR
        and all(type(n) is int and -(2**31) <= n < 2**31 for n in values),
        "expected up to 256 signed output integers",
    )


def _checks(expected, inputs):
    require(
        type(expected) is dict
        and set(expected) == {"output", "checks"}
        and type(expected["checks"]) is list
        and len(expected["checks"]) <= 16,
        "supply an output and up to 16 additional checks",
    )
    _output(expected["output"])
    seen = {tuple(inputs)}
    for case in expected["checks"]:
        require(
            type(case) is dict and set(case) == {"input", "output"},
            "invalid additional check",
        )
        _vector(case["input"])
        _output(case["output"])
        key = tuple(case["input"])
        require(key not in seen, "use distinct additional inputs")
        seen.add(key)
    return len(expected["checks"])


def _bind(sessions, sheet):
    require(
        type(sheet) is dict
        and set(sheet) == {"version", "sessions"}
        and type(sheet["version"]) is int
        and sheet["version"] == 1
        and type(sheet["sessions"]) is list
        and len(sheet["sessions"]) == len(sessions)
        and len(encode(sheet)) <= MAX_SHEET,
        "use a matching version 1 rubric within 2 MiB",
    )
    count = checks = 0
    for session, group in zip(sessions, sheet["sessions"]):
        require(
            type(group) is list and len(group) == len(session["tasks"]),
            "assignment count mismatch",
        )
        for task, item in zip(session["tasks"], group):
            require(
                type(item) is dict
                and set(item) == {"goal", "input", "expect"}
                and encode(dict(goal=item["goal"], input=item["input"]))
                == encode(task),
                "rubric assignment mismatch",
            )
            if item["expect"] is not None:
                count += 1
                checks += _checks(item["expect"], task["input"])
    require(count > 0, "supply at least one expected output")
    require(checks <= MAX_CHECKS, "at most 256 additional checks")


def _probe(program, inputs, target, cells=None):
    outcome = execute(program, inputs, cells)
    return dict(
        match=outcome["ok"] and outcome["output"] == target,
        ok=outcome["ok"],
        output=outcome["output"],
        error=outcome["error"],
        fuel=outcome["fuel"],
    )


def _job(n, j, mode, item, actions):
    expected = item["expect"]
    selected = memory = None
    commits = tokens = fuel = prior = 0
    earlier = False
    for event, cells in actions:
        tokens += event["tokens"]
        fuel += event["fuel"]
        prior += event["prior_calls"]
        if event["committed"]:
            commits += 1
            if mode == "fixed" or event["advanced"]:
                selected, memory = event, cells
            elif expected is not None and event["output"] == expected["output"]:
                earlier = True
    output = selected["output"] if selected else None
    checks = []
    blank = None
    if selected is not None and expected is not None:
        program = selected["program"]
        blank = _probe(program, item["input"], expected["output"])
        for case in expected["checks"]:
            inputs, target = case["input"], case["output"]
            checks.append(
                dict(
                    original=_probe(program, inputs, target, memory),
                    blank=_probe(program, inputs, target),
                )
            )
    if expected is None:
        status = "unscored"
    elif not actions:
        status = "unstarted"
    elif selected is None:
        status = "unfinished"
    elif output != expected["output"]:
        status = "mismatch"
    else:
        status = "match"
    return dict(
        session=n,
        job=j,
        exposure=mode,
        status=status,
        attempts=len(actions),
        commits=commits,
        tokens=tokens,
        fuel=fuel,
        action=selected["index"] if selected else None,
        output=output,
        earlier_match=earlier,
        vm_calls=vm_calls.combine(event["vm_calls"] for event, _ in actions),
        prior_calls=prior,
        requested=len(expected["checks"]) if expected else 0,
        blank=blank,
        checks=checks,
        blank_fuel=(blank["fuel"] if blank else 0)
        + sum(c["blank"]["fuel"] for c in checks),
        check_fuel=sum(c["original"]["fuel"] for c in checks),
    )


def assess(path, sheet, *, parent=None):
    identity, ancestry, sessions = _source(path, parent)
    _bind(sessions, sheet)
    jobs = []
    for n, (session, group) in enumerate(zip(sessions, sheet["sessions"]), 1):
        for j, (item, actions) in enumerate(zip(group, session["jobs"]), 1):
            jobs.append(_job(n, j, session["mode"], item, actions))
    checks = [c for r in jobs for c in r["checks"]]
    totals = dict(
        calls=sum(r["attempts"] for r in jobs),
        tokens=sum(r["tokens"] for r in jobs),
        fuel=sum(r["fuel"] for r in jobs),
        scored=sum(r["status"] != "unscored" for r in jobs),
        matched=sum(r["status"] == "match" for r in jobs),
        vm_calls=vm_calls.combine(r["vm_calls"] for r in jobs),
        prior_calls=sum(r["prior_calls"] for r in jobs),
        requires_memory=sum(
            r["status"] == "match" and not r["blank"]["match"] for r in jobs
        ),
        checks=sum(r["requested"] for r in jobs),
        tested=len(checks),
        passed=sum(c["original"]["match"] for c in checks),
        check_requires_memory=sum(
            c["original"]["match"] and not c["blank"]["match"] for c in checks
        ),
        check_fuel=sum(r["check_fuel"] for r in jobs),
        blank_fuel=sum(r["blank_fuel"] for r in jobs),
    )
    return dict(
        ok=True,
        status="Assessed",
        digest=identity,
        rubric_digest=digest(encode(sheet)),
        ancestry=ancestry,
        jobs=jobs,
        totals=totals,
    )
