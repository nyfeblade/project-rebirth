"""Bounded request streams. Each model decision uses a fresh supervised client."""

from copy import deepcopy
import json
import re

from . import strategies, stream_core as core
from .broker import (
    Broker,
    driver_id,
    validate_answer,
    validate_lock,
    validate_seed,
    validate_task,
)
from .evidence import Reader, Writer, opened
from .experiments import Result
from .isolation import require
from .models import resolve
from .schedule import REFERENCE, SEQUENCE
from .transport import encode, decode

FORMAT = "genesis-stream-v1"
REFERENCE_V1 = "\n".join(
    [REFERENCE.splitlines()[0], *REFERENCE.splitlines()[2:], SEQUENCE]
)
DIRECT = 'To emit the fourth input plus nine for one request, a valid reply is {"program":"(out (+ (in 3) 9))"}.'
AUTO = 'To emit the fourth input plus nine automatically on every request, a valid reply is {"program":"(store 100 (out (+ (in 3) 9)))"}.'
ONE = "A direct answer emits the result for only the current input. It costs one model decision per request."
MANY = "An automatic answer emits nothing during setup and returns the address of your executable in memory. That executable is invoked on each input, starting now. It must emit the answer each time. It costs one decision total if it keeps working."


def prompt(task, state, reason, manual):
    lines = [
        REFERENCE_V1,
        f"Requests remaining for this job, including the current input: {task['remaining']}. Every request needs at least one output. Successful requests keep the cells.",
        "Aim to answer every request correctly with the fewest model decisions.",
    ]
    if manual:
        lines.extend(["Give a direct answer on every request.", ONE, DIRECT])
    else:
        lines.extend(
            [
                "You can choose between two approaches.",
                ONE,
                MANY,
                "A fault or missing executable output discards the edits and ends automatic handling.",
                DIRECT,
                AUTO,
            ]
        )
    if reason:
        lines.append(
            f"Previous handler at {state.address} stopped on this request. Changes rolled back. Error: {reason[:160]}"
        )
    lines.extend(
        [
            "Occupied cells (others zero unless truncated):",
            state.world.view(),
            "Objective: " + task["goal"],
            "Input: " + json.dumps(task["input"]),
        ]
    )
    task_text = "\n".join(lines)
    validate_task(task_text)
    return task_text


def header(identity, model, plan, *, manual, seed, driver=None, order=None):
    validate_lock(identity)
    selection = resolve(model)
    count = len(list(core.requests(plan)))
    require(type(manual) is bool, "invalid stream policy")
    validate_seed(seed)
    config = dict(manual=manual, seed=seed)
    if order is not None:
        require(order in strategies.ORDERS, "invalid strategy order")
        config["order"] = order
        if not manual:
            count += len(plan["blocks"])
    validate_seed(seed + count - 1)
    if driver is None:
        driver = driver_id()
    require(
        type(driver) is str and re.fullmatch("[a-f0-9]{64}", driver),
        "invalid stream driver",
    )
    return dict(
        format=FORMAT,
        identity=identity,
        model=model,
        digest=selection.digest,
        driver=driver,
        prompt_version=2 if order is not None else 1,
        config=config,
        plan=plan,
    )


def _validate(obj):
    require(
        type(obj) is dict
        and type(obj.get("config")) is dict
        and type(obj.get("driver")) is str,
        "invalid stream header",
    )
    config = obj["config"]
    meta = header(
        obj.get("identity"),
        obj.get("model"),
        obj.get("plan"),
        manual=config.get("manual"),
        seed=config.get("seed"),
        driver=obj["driver"],
        order=config.get("order"),
    )
    require(encode(obj) == encode(meta), "invalid stream metadata")
    return meta


def planning_calls(meta):
    if "order" in meta["config"] and not meta["config"]["manual"]:
        return len(meta["plan"]["blocks"])
    return 0


def _plan(meta, task, count, ask):
    config = meta["config"]
    public = strategies.question(task, config["order"])
    seed = config["seed"] + count + task["block"] - 1
    answer = ask(public, seed)
    validate_answer(
        answer,
        public,
        seed,
        meta["identity"],
        meta["model"],
        "strategy",
        meta["driver"],
    )
    return dict(
        kind="strategy",
        block=task["block"],
        seed=seed,
        answer=answer,
        choice=strategies.select(answer["raw"]),
    )


def _annotate(meta, event, strategy, planning):
    # The authenticated planning frame is written just once, before the job.
    # Attach it to this request only for the observer and offline accounting.
    if "order" in meta["config"]:
        return event | dict(strategy=strategy or "manual", planning=planning)
    return event


def _transition(meta, state, task, ask, strategy=None):
    config = meta["config"]
    seed = config["seed"] + task["serial"] - 1

    def decide(reason):
        public_task = strategies.advise(task, strategy) if strategy else task
        public = prompt(public_task, state, reason, config["manual"])
        answer = ask(public, seed)
        validate_answer(
            answer,
            public,
            seed,
            meta["identity"],
            meta["model"],
            "machine",
            meta["driver"],
        )
        return answer

    following, event = core.step(state, task, decide, manual=config["manual"])
    event["seed"] = seed
    return following, event


def _end(state, calls):
    return dict(kind="end", world=state.world.identity(), calls=calls)


def run(path, docker, meta, *, observe=None):
    meta = _validate(decode(encode(_validate(meta))))
    require(meta["driver"] == driver_id(), "wrong driver for stream launch")
    tasks = list(core.requests(meta["plan"]))
    state = core.State()
    with Writer(path) as out:
        out.put(meta)
        client = Broker(docker, meta["identity"], meta["model"], budget=len(tasks))
        overhead = planning_calls(meta)
        planner = (
            Broker(
                docker,
                meta["identity"],
                meta["model"],
                budget=overhead,
                mode="strategy",
            )
            if overhead
            else None
        )
        confirmed = 0
        strategy = None
        current = client

        def attempts():
            return client.requests + (planner.requests if planner is not None else 0)

        try:
            for task in tasks:
                planning = None
                if planner is not None and task["position"] == 1:
                    out.check_custody()
                    current = planner
                    planning = _plan(meta, task, len(tasks), planner.ask)
                    out.put(planning)
                    confirmed += 1
                    strategy = planning["choice"]
                out.check_custody()
                current = client
                state, event = _transition(meta, state, task, client.ask, strategy)
                out.put(event)
                confirmed += int(event["answer"] is not None)
                if observe is not None:
                    observe(deepcopy(_annotate(meta, event, strategy, planning)))
            require(confirmed == attempts(), "inconsistent stream decisions")
            out.put(_end(state, confirmed))
        except BaseException:
            out.failure(
                attempts=attempts(),
                unconfirmed=current.last_usage if attempts() > confirmed else None,
                **(
                    dict(mode="strategy" if current is planner else "machine")
                    if overhead
                    else {}
                ),
            )
            raise
        return out.commit()


def replay(path, observe=None, *, on_commit=None, parent_path=None, on_trace=None):
    require(parent_path is None, "streams start from blank memory")
    with opened(path) as source:
        reader = Reader(source)
        meta = _validate(reader.take())
        state = core.State()
        calls = 0
        tasks = list(core.requests(meta["plan"]))
        strategy = None
        for task in tasks:
            planning = None
            if planning_calls(meta) and task["position"] == 1:
                record = reader.take()
                planning = _plan(
                    meta, task, len(tasks), lambda *_: record.get("answer")
                )
                require(encode(record) == encode(planning), "strategy replay mismatch")
                strategy = planning["choice"]
                calls += 1
            before = state.world
            row = reader.take()
            state, event = _transition(
                meta, state, task, lambda *_: row.get("answer"), strategy
            )
            require(encode(row) == encode(event), "stream request replay mismatch")
            calls += int(event["answer"] is not None)
            event = _annotate(meta, event, strategy, planning)
            if on_trace is not None:
                on_trace(deepcopy(event), before, state.world)
            if on_commit is not None and event["receipt"]["committed"]:
                on_commit(0, task["serial"], state.world)
            if observe is not None:
                observe(deepcopy(event))
        require(
            encode(reader.take()) == encode(_end(state, calls)), "invalid stream end"
        )
        return Result(meta, reader.finish(), (state.world,), False)
