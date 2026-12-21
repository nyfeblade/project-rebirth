"""Public software delivery and disposable, stateful customer scenarios."""

from __future__ import annotations

import re

from .evidence import digest
from .isolation import require
from .machine import CELLS, execute
from .objectives import _vector
from .transport import encode
from .world import World, _reused, submit

VERSION = 2


def _scenario(case):
    require(type(case) is list and 1 <= len(case) <= 16, "expected 1..16 requests")
    for request in case:
        require(
            type(request) is dict and set(request) == {"input", "expected"},
            "invalid project request",
        )
        _vector(request["input"])
        _vector(request["expected"])
    return tuple(tuple(r["input"]) for r in case)


def validate(obj):
    require(
        type(obj) is dict and set(obj) == {"version", "name", "kit", "steps"},
        "invalid project fields",
    )
    require(
        type(obj["version"]) is int and obj["version"] == VERSION,
        "unsupported project version",
    )
    require(
        type(obj["name"]) is str and re.fullmatch("[a-z][a-z0-9_]{0,39}", obj["name"]),
        "invalid project name",
    )
    require(
        type(obj["kit"]) is str and (not obj["kit"] or execute(obj["kit"])["ok"]),
        "invalid project kit",
    )
    steps = obj["steps"]
    require(
        type(steps) is list and 1 <= len(steps) <= 32, "expected 1..32 project steps"
    )
    public = set()
    private = set()
    for stage in steps:
        require(
            type(stage) is dict
            and set(stage) == {"role", "objective", "public", "checks"},
            "invalid project stage",
        )
        role, text, cases = stage["role"], stage["objective"], stage["checks"]
        require(role in ("build", "release"), "invalid project role")
        require(
            type(text) is str
            and text.isascii()
            and text.isprintable()
            and text.strip()
            and len(text) <= 768,
            "invalid project objective",
        )
        public.add(_scenario(stage["public"]))
        require(
            len(encode(dict(public=stage["public"]))) <= 1152,
            "public scenario too long",
        )
        require(type(cases) is list, "invalid private scenarios")
        if role == "build":
            require(not cases, "build steps use only the public scenario")
            continue
        require(2 <= len(cases) <= 8, "expected 2..8 private scenarios")
        answers = set()
        for case in cases:
            key = _scenario(case)
            require(key not in private, "duplicate private scenario")
            private.add(key)
            answers.add(tuple(tuple(r["expected"]) for r in case))
        require(len(answers) >= 2, "private scenarios must expect distinct responses")
        require(sum(map(len, cases)) <= 64, "too many private requests")
    require(public.isdisjoint(private), "a private scenario is public")
    require(len(encode(obj)) <= 65536, "project exceeds 64 KiB")
    return obj


def _credit(state, calls, written, totals):
    # A source rewritten to identical bytes still belongs to the new transaction.
    eligible = []
    for call in calls:
        start = call["address"]
        if written.isdisjoint(range(start, start + call["bytes"] + 1)):
            eligible.append(call)
    for use in _reused(state, eligible):
        key = (use["address"], use["sha256"])
        if key in totals:
            totals[key]["count"] += use["count"]
        else:
            totals[key] = use


def _exercise(state, setup, entry, case, prior=None):
    """Copy a delivery. Requests share only this customer's evolving cells."""
    memory = state.cells
    written = set(setup)
    evidence = []
    fuel = calls = 0
    error = ""
    failure = None
    for i, request in enumerate(case, 1):
        receipt = execute(f"(call {entry})", request["input"], memory)
        fuel += receipt["fuel"]
        calls += len(receipt["calls"])
        evidence.append(digest(encode(receipt)))
        if not receipt["ok"] or receipt["output"] != request["expected"]:
            error = receipt["error"] or "public output mismatch"
            failure = dict(index=i, output=receipt["output"])
            break
        if prior is not None:
            _credit(state, receipt["calls"][:1], written, prior[0])
            _credit(state, receipt["calls"][1:], written, prior[1])
        written.update(receipt["touched"])
        memory = receipt["memory"]
    result = dict(
        passed=not error,
        requests=len(evidence),
        fuel=fuel,
        calls=calls,
        receipt=digest(encode(dict(trace=evidence))),
    )
    return result, error, failure


def construct(state: World, stage, raw, writer, *, earlier=()):
    """Commit valid construction. Judge only a copy. No private result gates edits."""
    current, r = submit(state, dict(role="open", input=[]), raw, writer)
    error = r["error"]
    entry = None
    example = None
    failure = None
    if not error:
        if r["output"]:
            error = "construction emitted scratch output; return the entry address without out"
        elif not 0 <= r["value"] < CELLS:
            error = "return an entry address from 0 through 4095"
        else:
            entry = r["value"]
            example, error, failure = _exercise(
                current, r["touched"], entry, stage["public"]
            )
            r["public_fuel"] += example["fuel"]
    locked = not error
    written = set(earlier)
    # Construction can also call code while testing or preparing a release.
    # Do not label a helper written on an earlier retry as inherited.
    if written and r["reused"]:
        uses: dict[tuple, dict] = {}
        _credit(state, r["calls"], written, uses)
        r["reused"] = list(uses.values())
    written.update(r["touched"])
    checks = []
    entries: dict[tuple, dict] = {}
    helpers: dict[tuple, dict] = {}
    if locked:
        for case in stage["checks"]:
            check, _, _ = _exercise(current, written, entry, case, (entries, helpers))
            checks.append(check)
        if not all(check["passed"] for check in checks):
            error = "held-out failure"
    r.update(
        entry=entry,
        locked=locked,
        error=error,
        passed=not error,
        example=example,
        failure=failure,
        checks=checks,
        probes=len(checks),
        fuel=r["public_fuel"] + sum(c["fuel"] for c in checks),
        entry_reused=list(entries.values()) if not error else [],
        private_reused=list(helpers.values()) if not error else [],
    )
    return current, r
