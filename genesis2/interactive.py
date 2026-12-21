"""An ungraded supervised coding client session with native MCP tool dispatch."""

import re
from time import monotonic

from provider import DIGESTS, Provider
from .actions import parse_program
from .broker import (
    _usage,
    driver_id,
    text_id,
    validate_lock,
    validate_seed,
    validate_task,
)
from .endpoint import observation
from .evidence import Reader, Writer, opened, digest
from .experiments import Result, initial_world
from .isolation import require
from .schedule import open_goal, prompt, check_version, PROMPT_VERSION
from .diagnostics import feedback
from .supervisor import expected, session
from .transport import encode
from .world import submit

FORMAT = "genesis-tools-v1"


CONTINUATION = "genesis-tools-v2"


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


def _stages(config):
    if "queue" in config:
        require(
            set(config) == {"steps", "queue", "seed"}, "invalid queue configuration"
        )
        stages = queue_stages(config["queue"])
        require(len(stages) == config["steps"], "wrong queue length")
        return stages
    require(
        set(config) == {"steps", "goal", "inputs", "seed"}, "invalid tool configuration"
    )
    return open_goal(config["goal"], config["inputs"])["steps"] * config["steps"]


def header(identity, model, config, driver, version=PROMPT_VERSION, *, parent=None):
    check_version(version)
    validate_lock(identity)
    profile = identity["profile"]
    require(
        profile["version"] == 2 or profile["name"] in ("claude", "codex", "opencode"),
        "native MCP loop requires a registered native tool client",
    )
    require(type(model) is str and model in DIGESTS, "unsupported model")
    require(
        type(driver) is str and re.fullmatch("[0-9a-f]{64}", driver),
        "driver identity missing",
    )
    require(
        type(config) is dict
        and type(config.get("steps")) is int
        and 1 <= config["steps"] <= 10,
        "use 1 through 10 native actions",
    )
    _stages(config)
    validate_seed(config["seed"])
    validate_seed(config["seed"] + config["steps"] - 1)
    dialect = {"codex": "responses-mcp-1", "opencode": "chat-mcp-1"}.get(
        profile["name"]
    )
    if profile["version"] == 2:
        dialect = (
            "portable-stdio-step-1"
            if profile["protocol"] == "stdio"
            else f"portable-{profile['protocol']}-contract-1"
        )
    modern = parent is not None or "queue" in config
    return dict(
        format=CONTINUATION if modern else FORMAT,
        **({"parent": parent} if modern else {}),
        **({"dispatch": dialect} if dialect else {}),
        **({"prompt_version": version} if version != 1 else {}),
        identity=identity,
        model=model,
        digest=DIGESTS[model],
        config=config,
        driver=driver,
    )


def _prompt(world, stage, previous, index, count, version):
    lines = [
        prompt(world, stage, "", version=version),
        f"Action {index} of {count}. Your program will run through step.",
    ]
    if previous:
        r = previous["receipt"]
        if version == 3 and not r["locked"]:
            lines.append(feedback(previous["answer"], r))
        else:
            lines.extend(
                [
                    "Last program: " + previous["program"][:500],
                    "Committed." if r["committed"] else "Discarded. " + r["error"],
                    "Last output: " + str(r["output"])[:500],
                    "Last value: " + str(r["value"]),
                ]
            )
    task = "\n".join(lines).strip()
    validate_task(task)
    return task


def action(answer):
    _usage(answer)
    program = parse_program(answer["raw"])
    require(
        1 <= len(program) <= 4096 and program.isascii() and program.isprintable(),
        "model reply outside MCP program schema",
    )
    return program


def transaction(world, stage, index, seed, task, answer):
    program = action(answer)
    updated, receipt = submit(world, stage, answer["raw"], str(index))
    view = observation(updated, receipt)
    event = dict(
        index=index,
        seed=seed,
        task_sha256=text_id(task),
        answer=answer,
        program=program,
        receipt=receipt,
        returned=digest(encode(view)),
    )
    return updated, event, view


def footer(meta, world, proof, elapsed, seconds):
    wanted = dict(
        policy="local-container-1",
        image=meta["identity"]["image"],
        driver_sha256=meta["driver"],
        runtime=expected()["kernel"],
        removed=True,
    )
    require(encode(proof) == encode(wanted), "missing tool session proof")
    require(
        type(elapsed) is float and seconds <= elapsed < 1e6,
        "invalid tool session duration",
    )
    return dict(
        kind="end",
        world=world.identity(),
        proof=proof,
        elapsed=elapsed,
        acknowledgements=1,
    )


def expect(wire, **frame):
    require(
        encode(wire.read()) == encode(frame),
        "unexpected client " + frame["kind"] + " frame",
    )


def run(
    path,
    docker,
    identity,
    model,
    *,
    goal=None,
    inputs=None,
    queue=None,
    parent=None,
    steps,
    seed,
    observe=None,
    version=PROMPT_VERSION,
):
    if queue is not None:
        require(
            goal is None and inputs is None, "queue includes its own goals and inputs"
        )
        config = dict(queue=queue, steps=steps, seed=seed)
    else:
        config = dict(goal=goal, inputs=inputs, steps=steps, seed=seed)
    meta = header(identity, model, config, driver_id(), version, parent=parent)
    world = initial_world(parent)
    stages = _stages(config)
    previous = None
    first = _prompt(world, stages[0], None, 1, steps, version)
    seconds = 0.0
    start = monotonic()
    with Writer(path) as out:
        out.put(meta)
        provider = Provider(model)
        attempts = 0
        last = None
        try:
            with session(docker, identity["image"], timeout=900) as client:
                wire = client.wire
                wire.send(
                    dict(
                        op="tools", profile=identity["profile"], task=first, steps=steps
                    )
                )
                for i in range(1, steps + 1):
                    expect(wire, kind="infer", index=i, task=text_id(first))
                    stage = stages[i - 1]
                    task = _prompt(world, stage, previous, i, steps, version)
                    current = seed + i - 1
                    attempts += 1
                    last = None
                    answer = provider.ask(task, current, mode="machine")
                    _usage(answer)
                    last = answer
                    seconds += answer["seconds"]
                    program = action(answer)
                    wire.send(
                        dict(
                            kind="dispatch",
                            index=i,
                            program=program,
                            input=answer["input"],
                            output=answer["output"],
                        )
                    )
                    expect(wire, kind="call", index=i, program=program)
                    updated, event, value = transaction(
                        world, stage, i, current, task, answer
                    )
                    wire.send(dict(kind="observation", value=value))
                    expect(wire, kind="returned", index=i, sha256=event["returned"])
                    out.put(event)
                    world, previous = updated, event
                    last = None
                    if observe is not None:
                        observe(event)
                expect(wire, kind="done", steps=steps)
            out.put(footer(meta, world, client.proof(), monotonic() - start, seconds))
        except BaseException:
            out.put(dict(failed=True, attempts=attempts, unconfirmed=last))
            raise
        return out.commit()


def replay(path, observe=None, *, on_commit=None, parent_path=None, on_trace=None):
    with opened(path) as source:
        reader = Reader(source)
        meta = reader.take()
        config = meta.get("config")
        version = meta.get("prompt_version", 1)
        canonical = header(
            meta.get("identity"),
            meta.get("model"),
            config,
            meta.get("driver"),
            version,
            parent=meta.get("parent"),
        )
        require(encode(meta) == encode(canonical), "unsupported tool session")
        stages = _stages(config)
        world = initial_world(meta.get("parent"), parent_path)
        previous = None
        seconds = 0.0
        for i in range(1, config["steps"] + 1):
            stage = stages[i - 1]
            task = _prompt(world, stage, previous, i, config["steps"], version)
            row = reader.take()
            before = world
            world, event, _ = transaction(
                world, stage, i, config["seed"] + i - 1, task, row.get("answer")
            )
            require(encode(row) == encode(event), "tool action replay mismatch")
            if on_trace is not None:
                on_trace(event, before, world)
            previous = event
            seconds += row["answer"]["seconds"]
            if on_commit is not None and event["receipt"]["committed"]:
                on_commit(0, i, world)
            if observe is not None:
                observe(event)
        end = reader.take()
        wanted = footer(meta, world, end.get("proof"), end.get("elapsed"), seconds)
        require(encode(end) == encode(wanted), "tool session end mismatch")
        return Result(
            meta, reader.finish(), (world,), parent_path is not None, end["elapsed"]
        )
