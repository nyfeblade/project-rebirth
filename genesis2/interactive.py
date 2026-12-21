"""An ungraded supervised coding client session with native MCP tool dispatch."""

from copy import deepcopy
import json
import re
from time import monotonic

from .models import Provider, resolve
from . import agenda, initiative, bare_reference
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
from .initiative import queue_stages as queue_stages
from .schedule import BARE_TOOLS, open_goal, prompt, check_version, PROMPT_VERSION
from .diagnostics import feedback
from .supervisor import expected, session
from .transport import encode
from .world import submit

FORMAT = "genesis-tools-v1"


CONTINUATION = "genesis-tools-v2"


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


def validate_config(config):
    require(
        type(config) is dict
        and type(config.get("steps")) is int
        and 1 <= config["steps"] <= 10,
        "use 1 through 10 native actions",
    )
    directed = "self_direction" in config
    choice = "choose_order" in config
    if choice:
        agenda.stages(config)
    elif directed:
        initiative.stages(config)
    else:
        _stages(config)
        validate_seed(config["seed"])
        validate_seed(config["seed"] + config["steps"] - 1)


def require_tools(identity):
    profile = identity["profile"]
    require(
        profile["version"] == 2 or profile["name"] in ("claude", "codex", "opencode"),
        "native MCP loop requires a registered native tool client",
    )


def header(identity, model, config, driver, version=PROMPT_VERSION, *, parent=None):
    check_version(version, tools=True)
    validate_lock(identity)
    require_tools(identity)
    profile = identity["profile"]
    selection = resolve(model)
    require(
        type(driver) is str and re.fullmatch("[0-9a-f]{64}", driver),
        "driver identity missing",
    )
    validate_config(config)
    directed = "self_direction" in config
    choice = "choose_order" in config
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
        format=agenda.FORMAT
        if choice
        else initiative.FORMAT
        if directed
        else CONTINUATION
        if modern
        else FORMAT,
        **({"parent": parent} if modern else {}),
        **({"dispatch": dialect} if dialect else {}),
        **({"prompt_version": version} if version != 1 else {}),
        identity=identity,
        model=model,
        digest=selection.digest,
        config=config,
        driver=driver,
    )


def _prompt(world, stage, previous, index, count, version):
    if version == BARE_TOOLS:
        lines = [
            bare_reference.REFERENCE,
            "Successful actions keep cell writes. Faults undo the action. No automatic grading.",
            "Occupied cells (unlisted cells default to zero unless view truncated):",
            world.view(),
            "Objective: " + stage["objective"],
            "Input: " + json.dumps(stage["input"]),
        ]
    else:
        lines = [prompt(world, stage, "", version=version)]
    lines.append(f"Action {index} of {count}. Your program will run through step.")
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


class FixedSession:
    """Keep fixed schedules and their historical evidence format unchanged."""

    def __init__(self, config, world, version):
        self.jobs = _stages(config)
        self.world = world
        self.seed = config["seed"]
        self.version = version
        self.used = 0
        self.previous: dict | None = None

    @property
    def done(self):
        return self.used == len(self.jobs)

    def task(self):
        return _prompt(
            self.world,
            self.jobs[self.used],
            self.previous,
            self.used + 1,
            len(self.jobs),
            self.version,
        )

    def accept(self, answer):
        self.world, event, view = transaction(
            self.world,
            self.jobs[self.used],
            self.used + 1,
            self.seed + self.used,
            self.task(),
            answer,
        )
        self.used += 1
        self.previous = event
        return event, view

    def summary(self):
        return None


def _controller(meta, parent_path=None):
    if meta["format"] == agenda.FORMAT:
        kind = agenda.Session
    elif meta["format"] == initiative.FORMAT:
        kind = initiative.Session
    else:
        kind = FixedSession
    return kind(
        meta["config"],
        initial_world(meta.get("parent"), parent_path),
        meta.get("prompt_version", 1),
    )


def _finish(meta, session_state, proof, elapsed, seconds):
    record = footer(meta, session_state.world, proof, elapsed, seconds)
    summary = session_state.summary()
    if summary is not None:
        record["summary"] = summary
    return record


def _response_options(state):
    if isinstance(state, agenda.Session):
        return dict(mode="choice", choices=state.choices)
    return dict(mode="decision" if isinstance(state, initiative.Session) else "machine")


class _Exchange:
    """One supervised session. Preserve accounting across a failed dispatch."""

    def __init__(self):
        self.attempts = 0
        self.seconds = 0.0
        self.last: dict | None = None

    def serve(
        self,
        docker,
        meta,
        state,
        first,
        provider,
        record,
        start,
        observe=None,
        *,
        custody=None,
    ):
        identity = meta["identity"]
        steps = meta["config"]["steps"]
        seed = meta["config"]["seed"]
        directed = isinstance(state, initiative.Session)
        with session(docker, identity["image"], timeout=900) as client:
            wire = client.wire
            wire.send(
                dict(
                    op="directed" if directed else "tools",
                    profile=identity["profile"],
                    task=first,
                    steps=steps,
                )
            )
            while not state.done:
                i = state.used + 1
                expect(wire, kind="infer", index=i, task=text_id(first))
                task = state.task()
                current = seed + i - 1
                if custody is not None:
                    custody()
                self.attempts += 1
                self.last = None
                answer = provider.ask(task, current, **_response_options(state))
                _usage(answer)
                self.last = answer
                self.seconds += answer["seconds"]
                if isinstance(state, agenda.Session):
                    program = state.select(answer["raw"])["program"]
                elif directed:
                    program = initiative.parse(answer["raw"])[0]
                else:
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
                event, value = state.accept(answer)
                frame = dict(kind="observation", value=value)
                if state.done and state.used < steps:
                    frame["end"] = True
                wire.send(frame)
                expect(wire, kind="returned", index=i, sha256=event["returned"])
                record(event)
                self.last = None
                if observe is not None:
                    observe(deepcopy(event))
            expect(wire, kind="done", steps=state.used)
        return _finish(meta, state, client.proof(), monotonic() - start, self.seconds)


def run(
    path,
    docker,
    identity,
    model,
    *,
    goal=None,
    inputs=None,
    queue=None,
    self_direction=False,
    choose_order=False,
    parent=None,
    steps,
    seed,
    observe=None,
    version=PROMPT_VERSION,
    series_custody=None,
):
    require(type(self_direction) is bool, "expected boolean self_direction")
    require(
        type(choose_order) is bool and not (choose_order and self_direction),
        "choose exactly one direction mode",
    )
    require(not choose_order or queue is not None, "order selection requires a queue")
    if self_direction and queue is None:
        queue = dict(version=1, tasks=[dict(goal=goal, input=inputs)])
        goal = inputs = None
    if queue is not None:
        require(
            goal is None and inputs is None, "queue includes its own goals and inputs"
        )
        config = dict(queue=queue, steps=steps, seed=seed)
        if self_direction:
            config["self_direction"] = True
        elif choose_order:
            config["choose_order"] = True
    else:
        config = dict(goal=goal, inputs=inputs, steps=steps, seed=seed)
    meta = header(identity, model, config, driver_id(), version, parent=parent)
    # A caller may reuse its input objects during progress reporting.
    meta = deepcopy(meta)
    state = _controller(meta)
    first = state.task()
    start = monotonic()
    with Writer(path) as out:
        out.put(meta)
        provider = Provider(model)

        def check():
            if series_custody is not None:
                series_custody()
            out.check_custody()

        exchange = _Exchange()
        try:
            end = exchange.serve(
                docker,
                meta,
                state,
                first,
                provider,
                out.put,
                start,
                observe,
                custody=check,
            )
            out.put(end)
        except BaseException:
            out.failure(attempts=exchange.attempts, unconfirmed=exchange.last)
            raise
        return out.commit()


def replay(
    path,
    observe=None,
    *,
    on_commit=None,
    parent_path=None,
    on_trace=None,
    on_request=None,
):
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
        state = _controller(meta, parent_path)
        seconds = 0.0
        while not state.done:
            row = reader.take()
            before = state.world
            if on_request is not None:
                on_request(
                    state.task(), state.seed + state.used, **_response_options(state)
                )
            event, _ = state.accept(row.get("answer"))
            require(encode(row) == encode(event), "tool action replay mismatch")
            if on_trace is not None:
                on_trace(deepcopy(event), before, state.world)
            seconds += row["answer"]["seconds"]
            if on_commit is not None and event["receipt"]["committed"]:
                on_commit(0, state.used, state.world)
            if observe is not None:
                observe(deepcopy(event))
        end = reader.take()
        wanted = _finish(meta, state, end.get("proof"), end.get("elapsed"), seconds)
        require(encode(end) == encode(wanted), "tool session end mismatch")
        return Result(
            meta,
            reader.finish(),
            (state.world,),
            parent_path is not None,
            end["elapsed"],
            state.summary(),
        )
