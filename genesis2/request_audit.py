"""Reconstruct a single public inference request from a complete v2 replay."""

import json
from pathlib import Path

from provider import completion_payload

from . import benchmark, experiments, pinned
from .broker import text_id
from .evidence import digest
from .isolation import require
from .models import resolve
from .transport import encode


def commands(subs):
    parser = subs.add_parser(
        "prompt", help="reconstruct one model request offline after full replay"
    )
    parser.add_argument(
        "log", type=Path, help="supervised journal or one series member"
    )
    parser.add_argument(
        "--decision",
        type=int,
        default=1,
        help="inference number starting at 1, including planning and retries",
    )
    parser.add_argument(
        "--parent", type=Path, help="verify an embedded checkpoint against its parent"
    )
    pinned.options(parser)


def reconstruct(path, decision=1, *, parent=None):
    """Keep only one task. Do not return provisional data from the replay hooks."""
    require(
        type(decision) is int and 1 <= decision <= 14000, "use decision 1 through 14000"
    )
    count = 0
    selected = None

    def capture(task, seed, *, mode, choices=None):
        nonlocal count, selected
        count += 1
        if count == decision:
            selected = task, seed, mode, choices

    if experiments.journal_type(path) == "genesis-benchmark-v2":
        require(parent is None, "benchmark has no parent")
        meta, signature = benchmark.verify(path, lambda _: None, on_request=capture)
        ancestry = "root"
    else:
        result = experiments.replay_world(path, parent_path=parent, on_request=capture)
        meta, signature = result.header, result.digest
        ancestry = (
            "verified"
            if result.parent_verified
            else "unconfirmed"
            if meta.get("parent")
            else "root"
        )
    require(selected is not None, f"journal contains {count} model decisions")
    assert selected is not None
    task, seed, mode, choices = selected
    identity = meta["identity"]
    model = resolve(meta["model"])
    return dict(
        ok=True,
        status="Reconstructed",
        reconstructed=True,
        format=meta["format"],
        client=identity["profile"]["name"],
        client_digest=digest(encode(identity)),
        driver=meta["driver"],
        model=meta["model"],
        model_digest=model.digest,
        ancestry=ancestry,
        digest=signature,
        task_sha256=text_id(task),
        decision=decision,
        decisions=count,
        mode=mode,
        request=completion_payload(model.name, task, seed, mode=mode, choices=choices),
    )


def dispatch(args):
    pins = pinned.expectations(args)
    return pinned.checked(
        reconstruct(args.log, args.decision, parent=args.parent), pins
    )


def display(result):
    request = result["request"]
    print(
        f"Reconstructed decision {result['decision']} of {result['decisions']} · {result['client']} · {result['model']}"
    )
    print("Journal", result["digest"], "· parent", result["ancestry"])
    print("Task", result["task_sha256"])
    print("Driver", result["driver"])
    if result.get("matched"):
        print("Matched", ", ".join(result["matched"]))
    print(result["mode"], "· seed", request["options"]["seed"])
    print("User message · quoted lines")
    for line in request["messages"][0]["content"].split("\n"):
        print("│", ascii(line))
    print("Response schema", json.dumps(request["format"], sort_keys=True))
    print("Current broker reconstruction · unsigned journal · no inference")
