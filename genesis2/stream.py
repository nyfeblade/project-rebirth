"""Bounded request streams. Each model decision uses a fresh supervised client."""

from copy import deepcopy
import json
import re

from . import strategies, stream_core as core, stream_repairs, stream_bare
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


def header(
    identity,
    model,
    plan,
    *,
    manual,
    seed,
    driver=None,
    order=None,
    repairs=0,
    bare=False,
):
    validate_lock(identity)
    selection = resolve(model)
    count = len(list(core.requests(plan)))
    require(type(manual) is bool, "invalid stream policy")
    validate_seed(seed)
    config = dict(manual=manual, seed=seed)
    require(type(repairs) is int and 0 <= repairs <= 2, "repairs must be 0, 1 or 2")
    require(type(bare) is bool, "invalid bare flag")
    if bare:
        require(order is None, "bare streams cannot use a planning menu")
        config["bare"] = True
    if repairs:
        config["repairs"] = repairs
        count *= 1 + repairs
    if order is not None:
        require(order in strategies.ORDERS, "invalid strategy order")
        config["order"] = order
        if not manual or repairs:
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
        prompt_version=4 if bare else 3 if repairs else 2 if order is not None else 1,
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
        repairs=config.get("repairs", 0),
        bare=config.get("bare", False),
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
    # The verified planning frame is written just once, before the job.
    # Attach it to this request only for the observer and offline accounting.
    if "order" in meta["config"]:
        return event | dict(strategy=strategy or "manual", planning=planning)
    return event


def _request(
    meta,
    state,
    task,
    strategy,
    count,
    *,
    reader=None,
    ask=None,
    save=None,
    on_request=None,
):
    """Validate or record each attempt before another client can start."""
    config = meta["config"]
    limit = config.get("repairs", 0)
    events = []
    public_prompt = stream_bare.prompt if config.get("bare") else prompt
    diagnostic = stream_bare.note if config.get("bare") else stream_repairs.note
    original = state
    reason = ""
    public_task = strategies.advise(task, strategy) if strategy else task
    for attempt in range(1, limit + 2):
        seed = stream_repairs.seed(meta, task, count, attempt)
        row = reader.take() if reader is not None else None

        def decide(fault):
            nonlocal reason
            if fault:
                reason = fault
            public = public_prompt(public_task, original, reason, config["manual"])
            if events:
                public += "\n" + diagnostic(events[-1])
                validate_task(public)
            if row is None:
                assert ask is not None
                answer = ask(public, seed)
            else:
                answer = row.get("answer")
                if on_request is not None:
                    on_request(public, seed, mode="machine")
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

        state, event = core.step(state, task, decide, manual=config["manual"])
        event["seed"] = seed
        retry = attempt <= limit and not event["receipt"]["committed"]
        if limit:
            event.update(attempt=attempt, retry=retry)
        if row is not None:
            require(encode(row) == encode(event), "stream request replay mismatch")
        else:
            assert save is not None
            save(event)
        events.append(event)
        if not retry:
            break
    return state, stream_repairs.joined(events) if limit else events[0]


def _end(state, calls):
    return dict(kind="end", world=state.world.identity(), calls=calls)


def run(path, docker, meta, *, observe=None):
    meta = _validate(decode(encode(_validate(meta))))
    require(meta["driver"] == driver_id(), "wrong driver for stream launch")
    tasks = list(core.requests(meta["plan"]))
    state = core.State()
    with Writer(path) as out:
        out.put(meta)
        client = Broker(
            docker,
            meta["identity"],
            meta["model"],
            custody=out.check_custody,
            budget=len(tasks) * (1 + meta["config"].get("repairs", 0)),
        )
        overhead = planning_calls(meta)
        planner = (
            Broker(
                docker,
                meta["identity"],
                meta["model"],
                custody=out.check_custody,
                budget=overhead,
                mode="strategy",
            )
            if overhead
            else None
        )
        confirmed = 0
        strategy = None
        current = client

        def decide(public, seed):
            out.check_custody()
            return client.ask(public, seed)

        def save(event):
            nonlocal confirmed
            out.put(event)
            confirmed += int(event["answer"] is not None)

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
                state, event = _request(
                    meta, state, task, strategy, len(tasks), ask=decide, save=save
                )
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


def replay(
    path,
    observe=None,
    *,
    on_commit=None,
    parent_path=None,
    on_trace=None,
    on_request=None,
):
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

                def strategy_answer(public, seed):
                    if on_request is not None:
                        on_request(public, seed, mode="strategy")
                    return record.get("answer")

                planning = _plan(meta, task, len(tasks), strategy_answer)
                require(encode(record) == encode(planning), "strategy replay mismatch")
                strategy = planning["choice"]
                calls += 1
            before = state.world
            state, event = _request(
                meta,
                state,
                task,
                strategy,
                len(tasks),
                reader=reader,
                on_request=on_request,
            )
            calls += int(event["answer"] is not None) + len(event.get("drafts", []))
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
