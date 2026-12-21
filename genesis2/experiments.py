"""Live objective runs and deterministic replay without a model or Docker daemon."""

from __future__ import annotations

from dataclasses import dataclass
import re

from .models import resolve
from . import projects, workflows
from .broker import Broker, driver_id, validate_answer, validate_lock
from .evidence import Reader, Writer, opened
from .isolation import Refused, require
from .objectives import validate
from .schedule import PROMPT_VERSION, check_version, open_goal, play, reserve
from .transport import encode
from .world import World

FORMAT = "genesis-world-v1"
DELIVERY = "genesis-delivery-v1"


WORKFLOW = "genesis-workflow-v1"


def mission_format(mission):
    return {1: FORMAT, projects.VERSION: DELIVERY, workflows.VERSION: WORKFLOW}[
        mission["version"]
    ]


def validate_mission(obj):
    require(type(obj) is dict, "expected a mission object")
    if obj.get("version") == workflows.VERSION:
        return workflows.validate(obj)
    if obj.get("version") == projects.VERSION:
        return projects.validate(obj)
    steps = obj.get("steps")
    if (
        type(steps) is list
        and len(steps) == 1
        and type(steps[0]) is dict
        and steps[0].get("role") == "open"
    ):
        stage = steps[0]
        canonical = open_goal(stage.get("objective"), stage.get("input"))
        require(encode(obj) == encode(canonical), "invalid ungraded mission")
        return canonical
    return validate(obj)


def initial_world(parent, parent_path=None):
    if parent is None:
        require(parent_path is None, "world has no parent")
        return World()
    require(
        type(parent) is dict
        and set(parent) == {"digest", "world", "at", "snapshot"}
        and type(parent["world"]) is int
        and 0 <= parent["world"] < 100
        and (
            parent["at"] is None
            or type(parent["at"]) is int
            and 1 <= parent["at"] <= 14000
        )
        and type(parent["digest"]) is str
        and re.fullmatch("[0-9a-f]{64}", parent["digest"]),
        "invalid checkpoint source",
    )
    state = World.restore(parent["snapshot"]).rebase(parent["digest"])
    if parent_path is not None:
        verified = checkpoint(parent_path, parent["world"], parent["at"])
        require(encode(parent) == encode(verified), "parent checkpoint mismatch")
    return state


def header(identity, model, config, mission, parent, driver, version=PROMPT_VERSION):
    validate_lock(identity)
    validate_mission(mission)
    reserve(config, mission)
    selection = resolve(model)
    return dict(
        format=mission_format(mission),
        prompt_version=check_version(version),
        identity=identity,
        model=model,
        digest=selection.digest,
        config=config,
        mission=mission,
        parent=parent,
        driver=driver,
    )


def _footer(worlds):
    return dict(kind="end", worlds=[world.identity() for world in worlds])


def run(
    path,
    docker,
    identity,
    model,
    config,
    mission,
    observe=None,
    *,
    parent=None,
    version=PROMPT_VERSION,
):
    meta = header(identity, model, config, mission, parent, driver_id(), version)
    initial = initial_world(parent)
    with Writer(path) as out:
        out.put(meta)
        client = Broker(
            docker, identity, model, budget=config["budget"], custody=out.check_custody
        )

        def append(event):
            out.put(event)
            if observe is not None:
                observe(event)

        try:
            worlds = play(
                config, mission, client.ask, append, initial=initial, version=version
            )
        except BaseException:
            out.failure(attempts=client.requests, last_usage=client.last_usage)
            raise
        out.put(_footer(worlds))
        return out.commit()


@dataclass(frozen=True)
class Result:
    header: dict
    digest: str
    worlds: tuple[World, ...]
    parent_verified: bool
    session_elapsed: float | None = None
    session_summary: dict | None = None


def replay(
    path,
    observe=None,
    *,
    parent_path=None,
    on_commit=None,
    on_trace=None,
    on_request=None,
):
    with opened(path) as source:
        reader = Reader(source)
        meta = reader.take()
        require(
            set(meta)
            == {
                "format",
                "prompt_version",
                "identity",
                "model",
                "digest",
                "config",
                "mission",
                "parent",
                "driver",
            },
            "invalid world header",
        )
        keys = ("identity", "model", "config", "mission", "parent", "driver")
        identity, model, config, mission, parent, driver = (meta[k] for k in keys)
        canonical = header(
            identity, model, config, mission, parent, driver, meta["prompt_version"]
        )
        require(
            encode(meta) == encode(canonical), "unsupported world version or metadata"
        )
        initial = initial_world(parent, parent_path)
        pending = []

        def answer(prompt, seed):
            event = reader.take()
            pending.append(event)
            result = event.get("answer")
            validate_answer(result, prompt, seed, identity, model, "machine", driver)
            if on_request is not None:
                on_request(prompt, seed, mode="machine")
            return result

        def compare(event):
            require(encode(event) == encode(pending.pop()), "world replay mismatch")
            if observe is not None:
                observe(event)

        worlds = play(
            config,
            mission,
            answer,
            compare,
            initial=initial,
            on_commit=on_commit,
            on_trace=on_trace,
            version=meta["prompt_version"],
        )
        require(
            encode(reader.take()) == encode(_footer(worlds)), "final world mismatch"
        )
        return Result(meta, reader.finish(), tuple(worlds), parent_path is not None)


def journal_type(path):
    with opened(path) as source:
        return Reader(source).take().get("format")


def replay_world(
    path,
    observe=None,
    *,
    parent_path=None,
    on_commit=None,
    on_trace=None,
    on_request=None,
):
    """Each selected parser independently checks version and full contents."""
    from . import interactive, initiative, agenda, stream

    options = dict(
        on_commit=on_commit,
        parent_path=parent_path,
        on_trace=on_trace,
        on_request=on_request,
    )
    kind = journal_type(path)
    if kind == stream.FORMAT:
        return stream.replay(path, observe, **options)
    if kind in (
        interactive.FORMAT,
        interactive.CONTINUATION,
        initiative.FORMAT,
        agenda.FORMAT,
    ):
        return interactive.replay(path, observe, **options)
    require(
        kind in (FORMAT, DELIVERY, WORKFLOW), "expected a world or tool session journal"
    )
    return replay(path, observe, **options)


def checkpoint(path, world=0, at=None):
    """Return a copy only after complete replay, including the suffix after at."""
    selected = None

    def capture(w, serial, state):
        nonlocal selected
        if w == world and serial == at:
            selected = state

    result = replay_world(path, on_commit=capture)
    require(type(world) is int and 0 <= world < len(result.worlds), "no such world")
    if at is None:
        selected = result.worlds[world]
    if selected is None or (at is not None and type(at) is not int):
        raise Refused("select a retained world transaction for that world")
    return dict(world=world, at=at, digest=result.digest, snapshot=selected.snapshot())
