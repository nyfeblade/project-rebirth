"""Operator entry point for supervised Genesis experiments."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

import engine
from .models import argument, policy
from . import (
    benchmark,
    experiments,
    offline,
    reports,
    operator,
    series_cli,
    stream_cli,
    stream_score,
    assessment_cli,
    challenge_cli,
    qualification,
    pack,
    pinned,
    request_audit,
    evidence,
    transport,
    interactive,
)
from .cancellation import managed_stops
from .broker import Broker, lock, qualify, validate_lock
from .evidence import read_object, write_object
from .isolation import Refused, require
from .machine import execute
from .actions import parse_program
from .provision import setup, PACKAGES, PI_FILES
from .supervisor import Docker, probe, recover

LIVE_TASK = """Return JSON containing a nonempty S-expression string in program. Build one executable expression, using only decimal integer literals, in, out, +. Input indices are integers starting at 0. An answer must emit its result. The machine has no predefined words for variables. A valid answer to a different problem (emit the fourth input) would be {"program":"(out (in 3))"}.
Objective: Emit the first input value unchanged. The output must depend on the input."""


class _Scalar(argparse.Action):
    """Check options argparse actually consumed, never scan literal task text."""

    def __call__(self, parser, namespace, values, option_string=None):
        if option_string is not None:
            require(self.dest not in parser.seen, f"duplicate option {option_string}")
            parser.seen.add(self.dest)
        setattr(namespace, self.dest, values)


class Parser(argparse.ArgumentParser):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, allow_abbrev=False, **kwargs)
        # Replace only the default store action. Lists and switches keep their
        # declared semantics. Each subparser maintains its own option scope.
        self.register("action", None, _Scalar)

    def parse_known_args(self, args=None, namespace=None):
        self.seen: set[str] = set()
        return super().parse_known_args(args, namespace)

    def error(self, message):
        raise Refused(message)


def _prefix(argv):
    """Inspect only the global option prefix, never task or file names."""
    mode = False
    it = iter(argv)
    for arg in it:
        if arg == "--json":
            mode = True
        elif arg == "--socket":
            next(it, None)
        elif arg.startswith("--socket="):
            continue
        else:
            return mode, arg
    return mode, None


def json_errors(argv):
    mode, command = _prefix(argv)
    return mode and command != "mcp"


def parser():
    root = Parser(prog="genesis2", description=__doc__)
    root.add_argument("--json", action="store_true", help="print a JSON result")
    root.add_argument("--socket", help="local Docker Unix socket only")
    subs = root.add_subparsers(dest="command", required=True)
    pack.parser(subs)
    challenge_cli.commands(subs)
    request_audit.commands(subs)
    sub = subs.add_parser(
        "setup", help="build a pinned local client image and create a lock"
    )
    sub.add_argument("client", choices=PACKAGES)
    sub.add_argument("lock", type=Path)
    sub.add_argument(
        "--cache",
        type=Path,
        help="offline archive directory with base image already present",
    )
    sub = subs.add_parser(
        "register", help="qualify an existing image with a portable client profile"
    )
    sub.add_argument("profile", type=Path)
    sub.add_argument("image", help="full immutable Docker image ID")
    sub.add_argument("lock", type=Path)
    sub = subs.add_parser(
        "doctor", help="check the engine and live process controls without inference"
    )
    sub.add_argument("lock", type=Path)
    sub = subs.add_parser("qualify", help="require verified client round trip")
    sub.add_argument("lock", type=Path)
    sub.add_argument(
        "--live",
        action="store_true",
        help="include one real pinned model call, plus two with --tools",
    )
    sub.add_argument(
        "--tools",
        action="store_true",
        help="test fixed, directed and free-order dispatch in three fresh guests",
    )
    model_arg(sub)
    sub = subs.add_parser(
        "benchmark", help="run the original matched benchmark under supervision"
    )
    sub.add_argument("lock", type=Path)
    sub.add_argument("log", type=Path)
    model_arg(sub)
    for name, default in dict(
        seed=7, worlds=1, generations=1, workers=1, tries=2, budget=500
    ).items():
        sub.add_argument(
            "--" + name,
            type=int,
            default=default,
            help=f"default {default}, maximum {engine.LIMITS[name]}",
        )
    sub.add_argument("--select", action="store_true")
    sub = subs.add_parser(
        "verify", help="replay a run offline and display measured results"
    )
    sub.add_argument("log", type=Path)
    pinned.options(sub)
    sub.add_argument("--inspect", action="store_true")
    sub.add_argument(
        "--parent", type=Path, help="confirm immediate parent against its full journal"
    )
    sub = subs.add_parser(
        "cleanup", help="remove one stopped Genesis guest after interrupted cleanup"
    )
    sub.add_argument("lock", type=Path)
    sub.add_argument(
        "owner", help="exact 32-character session marker from the cleanup error"
    )
    offline.commands(subs)
    stream_cli.commands(subs, model_arg)
    stream_score.parser(subs)
    operator.commands(subs, model_arg)
    series_cli.commands(subs, model_arg)
    assessment_cli.commands(subs)
    sub = subs.add_parser(
        "mcp", help="serve a temporary world on stdio (external client, unsupervised)"
    )
    sub.add_argument("--input", default="[]", help="JSON array of signed integers")
    sub.add_argument("--steps", type=int, default=32)
    sub.add_argument(
        "--reference",
        choices=("original", "bare"),
        default="original",
        help="machine instructions for the external client only",
    )
    return root


def model_arg(sub):
    sub.add_argument(
        "--model",
        type=argument,
        default="qwen3:8b",
        help="qwen3:8b, qwen3:4b or local name:tag@sha256:<digest>",
    )


def verify(path, inspect=False):
    arms = {}
    pairs = {}
    details = []

    def observe(row):
        if "answer" not in row:
            if inspect:
                details.append(
                    dict(generation=row["generation"], parents=row["parents"])
                )
            return
        arm = row["arm"]
        a = row["answer"]
        agg = arms.setdefault(
            arm,
            dict(
                passed=0,
                tasks=0,
                attempts=0,
                tokens=0,
                seconds=0.0,
                model_seconds=0.0,
                fuel=0,
                reuse=0,
            ),
        )
        agg["passed"] += int(row["ok"])
        agg["tasks"] += int(row["final"])
        agg["attempts"] += 1
        agg["tokens"] += a["input"] + a["output"]
        agg["seconds"] += a["elapsed"]
        agg["model_seconds"] += a["seconds"]
        agg["fuel"] += row["fuel"]
        agg["reuse"] += bool(row["used"])
        if row["final"] and arm != "train":
            pairs.setdefault((row["world"], row["generation"]), {})[arm] = row["ok"]
        if inspect:
            details.append(
                dict(
                    world=row["world"],
                    generation=row["generation"],
                    arm=arm,
                    task=row["task"],
                    used=row["used"],
                    raw=a["raw"][:500],
                    error=row["error"],
                )
            )

    meta, digest = benchmark.verify(path, observe)
    comparisons = {}
    for other in ("empty", "equipped"):
        diff = [p["inherit"] - p[other] for p in pairs.values()]
        comparisons[other] = dict(
            wins=diff.count(1), ties=diff.count(0), losses=diff.count(-1)
        )
    return dict(
        ok=True,
        status="Verified",
        model_digest=meta["digest"],
        driver=meta["driver"],
        client_digest=evidence.digest(transport.encode(meta["identity"])),
        client=meta["identity"]["profile"]["name"],
        image=meta["identity"]["image"],
        model=meta["model"],
        weight_policy=policy(meta["model"]),
        digest=digest,
        config=meta["config"],
        arms=arms,
        paired=comparisons,
        details=details,
        total_inheritance_tokens=arms["train"]["tokens"] + arms["inherit"]["tokens"],
    )


def live(d, identity, model):
    answer = Broker(d, identity, model, budget=1).ask(LIVE_TASK, 7)
    try:
        program = parse_program(answer["raw"])
    except Refused:
        program = ""
    passed = all(execute(program, [i])["output"] == [i] for i in (0, 17, -31))
    return dict(
        weight_policy=policy(model),
        task=LIVE_TASK,
        answer=answer,
        objective_passed=passed,
    )


def dispatch(a):
    if a.command == "prompt":
        return request_audit.dispatch(a)
    if a.command == "challenge":
        return challenge_cli.dispatch(a)
    if a.command == "score-stream":
        return stream_score.dispatch(a)
    if a.command == "stream":
        return stream_cli.dispatch(a, Docker)
    if a.command == "pack":
        return pack.dispatch(a, Docker)
    if a.command in ("rubric", "assess"):
        return assessment_cli.dispatch(a)
    if a.command in ("series", "verify-series"):
        return series_cli.dispatch(a, Docker)
    if a.command in operator.COMMANDS or a.command == "catalog":
        return operator.dispatch(a, Docker)
    if a.command in ("inspect", "compare", "export", "call", "report", "opportunities"):
        return offline.dispatch(a)
    if a.command == "verify":
        wanted = pinned.expectations(a)
        if experiments.journal_type(a.log) == "genesis-benchmark-v2":
            require(a.parent is None, "benchmark has no parent")
            result = verify(a.log, a.inspect)
        elif a.inspect:
            result = offline.inspect(a.log, parent=a.parent)
        else:
            result = reports.summarize(a.log, a.parent)
        return pinned.checked(result, wanted)
    if a.command in ("setup", "register"):
        if os.path.lexists(a.lock):
            raise FileExistsError("choose a fresh lock path")
        with Docker(a.socket) as d:
            if a.command == "setup":
                image = setup(d, a.client, cache=a.cache)
                if a.client == "pi":
                    identity = validate_lock(
                        dict(
                            format="genesis-client-v1",
                            profile=read_object(PI_FILES / "profile.json"),
                            image=image,
                        )
                    )
                else:
                    identity = lock(a.client, image)
            else:
                identity = validate_lock(
                    dict(
                        format="genesis-client-v1",
                        profile=read_object(a.profile),
                        image=a.image,
                    )
                )
            proof = probe(d, identity["image"])
            fixture = qualify(d, identity)
            write_object(a.lock, identity)
            return dict(
                ok=True,
                status="Registered",
                client=identity["profile"]["name"],
                image=identity["image"],
                proof=proof,
                fixture=fixture,
            )
    identity = validate_lock(read_object(a.lock))
    if a.command == "qualify" and a.tools:
        interactive.require_tools(identity)
    name = identity["profile"]["name"]
    with Docker(a.socket) as d:
        if a.command == "cleanup":
            cid = recover(d, identity["image"], a.owner)
            return dict(
                ok=True,
                status="Removed",
                client=name,
                image=identity["image"],
                container=cid,
            )
        if a.command == "doctor":
            proof = probe(d, identity["image"])
            return dict(
                ok=True,
                status="Controls verified",
                client=name,
                image=identity["image"],
                engine=d.preflight(),
                proof=proof,
            )
        if a.command == "qualify":
            result = dict(
                ok=True,
                status="Transport verified",
                client=name,
                image=identity["image"],
                fixture=qualify(d, identity),
            )
            if a.tools:
                result["tools"] = qualification.tools(d, identity)
            if a.live:
                result["live"] = live(d, identity, a.model)
                if a.tools:
                    result["live_tools"] = qualification.live(d, identity, a.model)
            return result
        require(a.command == "benchmark", "unknown operation")
        config = {key: getattr(a, key) for key in [*engine.LIMITS, "select"]}
        limit = engine.validate(config)
        if not a.json:
            print(f"{name} • {a.model} • up to {limit} calls", flush=True)

        def progress(row):
            if not a.json and "answer" in row:
                status = "pass" if row["ok"] else ascii(row["error"])
                print(
                    f"g{row['generation'] + 1} w{row['world'] + 1} {row['arm']:8} {row['task']} {status}",
                    flush=True,
                )

        fp = benchmark.run(a.log, d, identity, a.model, config, progress)
        result = verify(a.log)
        require(result["digest"] == fp, "journal changed after run")
        return result


def display(data):
    if data["status"] == "Reconstructed":
        return request_audit.display(data)
    if data["status"] == "Verified" and data.get("matched"):
        print("Matched", ", ".join(data["matched"]))
    if data["status"] == "Challenged":
        return challenge_cli.display(data)
    if data["status"] == "Stream scored":
        return stream_score.display(data)
    if data.get("format") == stream_cli.stream.FORMAT and data["status"] == "Planned":
        return stream_cli.display(data)
    if data["status"] == "Package plan":
        return pack.display(data)
    if data["status"] == "Packaged":
        print("Package pin", data["pin"])
    if data["status"] in ("Created", "Assessed"):
        return assessment_cli.display(data)
    if data.get("format") == series_cli.series.FORMAT:
        return series_cli.display(data)
    if data["status"] == "Removed":
        print("Removed stopped container", data["container"])
        return
    if data["status"] in ("Planned", "Available"):
        return operator.display(data)
    if (
        "runs" in data
        or "mission" in data
        or data["status"] in ("Exported", "Called", "Reported", "Hypothetical")
    ):
        return offline.display(data)
    print(data["status"], "·", data["client"], "·", data["image"])
    if "arms" in data:
        print(data["weight_policy"], "weights ·", data["model"])
        print("Arm        Pass   Attempts     Tokens   Wall (s)      Fuel  Reuse")
        for arm, s in data["arms"].items():
            score = f"{s['passed']}/{s['tasks']}"
            print(
                f"{arm:9} {score:>5} {s['attempts']:10} {s['tokens']:10} {s['seconds']:10.2f} {s['fuel']:9} {s['reuse']:6}"
            )
        print("Training + inheritance tokens", data["total_inheritance_tokens"])
        print("Paired results", json.dumps(data["paired"]))
        for detail in data["details"]:
            print(json.dumps(detail))
    else:
        print("Guest root read-only · loopback only · removed")
        if "fixture" in data:
            print("Synthetic round trip verified")
        if "tools" in data:
            for item in data["tools"]["sessions"]:
                print(
                    f"Synthetic {item['mode']} · {item['actions']}/{item['limit']} actions · {item['commits']} committed · {item['reused']} used prior code"
                )
        if "live" in data:
            result = data["live"]
            print(result["weight_policy"], "weights ·", result["answer"]["model"])
            print(
                "Live transport verified · identity program",
                "passed" if result["objective_passed"] else "failed",
            )
            print(ascii(result["answer"]["raw"][:500]))
        if "live_tools" in data:
            info = data["live_tools"]
            print(
                f"Live tool dispatch verified · {sum(info['matches'])}/2 outputs correct · {info['input_tokens']} input and {info['output_tokens']} output tokens"
            )


def main(argv=None):
    try:
        a = parser().parse_args(argv)
    except Refused:
        command = _prefix(sys.argv[1:] if argv is None else argv)[1]
        if command == "prompt":
            raise Refused(
                "invalid prompt arguments. See genesis2 prompt --help"
            ) from None
        if command == "verify":
            raise Refused(
                "invalid verification arguments. See genesis2 verify --help"
            ) from None
        raise
    if a.command == "mcp":
        from .endpoint import run

        if a.json or a.socket:
            raise ValueError("mcp uses plain stdio only")
        run(json.loads(a.input), a.steps, bare=a.reference == "bare")
        return
    try:
        result = dispatch(a)
    except OSError:
        if a.command in ("verify", "prompt"):
            raise Refused(
                "unable to read verification inputs. Check the journal and parent paths"
            ) from None
        raise
    if a.json:
        print(json.dumps(result, allow_nan=False))
    else:
        display(result)


def entry():
    try:
        with managed_stops():
            main()
    except (
        OSError,
        Refused,
        ValueError,
        KeyError,
        TypeError,
        RecursionError,
        OverflowError,
        KeyboardInterrupt,
    ) as exc:
        message = str(exc) or type(exc).__name__
        if json_errors(sys.argv[1:]):
            print(json.dumps(dict(ok=False, error=message[:500])))
        else:
            print("Stopped ·", ascii(message[:500]), file=sys.stderr)
        sys.exit(2)
