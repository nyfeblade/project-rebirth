"""Exercise supervised dispatch before trusting a client with a trial."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from . import broker, interactive
from .isolation import Refused, require

MIN = -(2**31)
FILL = (
    "(do (while (< x0 270) (do (put x0 -2147483648) (set x0 (+ x0 1)))) "
    "(while (< x1 256) (do (out -2147483648) (set x1 (+ x1 1)))))"
).ljust(4096)
PROGRAMS = (
    "(store 100 (out (in 0)))",
    "(do (put 100 0) (/ 1 0))",
    "(call 100)",
    "(call 100)",
)
ORDER = (2, 1, 1, 2)


def _queue():
    return dict(
        version=1,
        tasks=[
            dict(goal="Emit the first input unchanged.", input=[x]) for x in (13, -8)
        ],
    )


class _Fixture:
    """Private canned transactions. Never supply these to a journal writer."""

    def __init__(self, profile):
        self.profile = profile
        self.index = 0

    def ask(self, task, seed, *, mode, choices=()):
        i = self.index
        self.index += 1
        broker.validate_task(task)
        require(seed == i + 1, "unexpected seed")
        if self.profile == "fixed":
            require(mode == "machine" and i < 10, "unexpected fixed request")
            obj: dict = dict(program=FILL)
        else:
            require(i < 4, "extra request after completion")
            obj = {"program": PROGRAMS[i], "finish": i > 0}
            if self.profile == "choice":
                require(
                    mode == "choice" and choices == ((1, 2) if i < 3 else (2,)),
                    "unexpected open jobs",
                )
                obj = dict(**obj, task=ORDER[i])
            else:
                require(mode == "decision", "unexpected directed request")
        return dict(raw=json.dumps(obj), input=8192, output=512, seconds=0.0)


def _check(mode, state, events):
    receipts = [e["receipt"] for e in events]
    if mode == "fixed":
        require(
            len(receipts) == 10 and state.world.cells[:270] == (MIN,) * 270,
            "dense session incomplete",
        )
        for e, r in zip(events, receipts):
            require(
                e["program"] == FILL
                and r["committed"]
                and r["output"] == [MIN] * 256
                and r["occupancy"] == 270,
                "dense transaction mismatch",
            )
    else:
        order = list(ORDER) if mode == "choice" else [1, 1, 1, 2]
        require(
            [e["step"] + 1 for e in events] == order
            and [e["program"] for e in events] == list(PROGRAMS),
            "assignment order changed",
        )
        require(
            [e["advanced"] for e in events] == [False, False, True, True]
            and state.summary()["reason"] == "declared",
            "unexpected completion",
        )
        require(
            [r["committed"] for r in receipts] == [True, False, True, True]
            and receipts[1]["before"] == receipts[1]["after"] == receipts[0]["after"],
            "rollback failed",
        )
        require(
            [r["output"] for r in receipts] == [[], [], [13], [-8]],
            "stored program output mismatch",
        )
        for r in receipts[2:]:
            uses = r["reused"]
            require(
                len(uses) == 1
                and uses[0]["authors"] == ["1"]
                and uses[0]["address"] == 100
                and uses[0]["count"] == 1,
                "stored program provenance mismatch",
            )


def _session(docker, identity, driver, mode):
    config: dict = dict(steps=10, seed=1)
    if mode == "fixed":
        config.update(goal='"\\<' * 256, inputs=[MIN] * 32)
    else:
        config["queue"] = _queue()
        config["choose_order" if mode == "choice" else "self_direction"] = True
    # Only the public controller and wire are shared with a real run.
    interactive.validate_config(config)
    meta = dict(
        config=config,
        identity=identity,
        driver=driver,
        prompt_version=3,
        format={
            "fixed": interactive.FORMAT,
            "directed": interactive.initiative.FORMAT,
            "choice": interactive.agenda.FORMAT,
        }[mode],
    )
    state = interactive._controller(meta)
    events = []
    exchange = interactive._Exchange()
    end = exchange.serve(
        docker, meta, state, state.task(), _Fixture(mode), events.append, monotonic()
    )
    _check(mode, state, events)
    return dict(
        mode=mode,
        limit=config["steps"],
        actions=len(events),
        commits=sum(e["receipt"]["committed"] for e in events),
        reused=sum(bool(e["receipt"]["reused"]) for e in events),
        summary=end.get("summary"),
        proof=end["proof"],
        elapsed=end["elapsed"],
    )


def tools(docker, identity):
    identity = deepcopy(broker.validate_lock(identity))
    interactive.require_tools(identity)
    driver = broker.driver_id()
    sessions = []
    for mode in ("fixed", "directed", "choice"):
        try:
            sessions.append(_session(docker, identity, driver, mode))
        except Refused as exc:
            raise Refused(f"{mode} tool qualification failed. {exc}") from exc
    return dict(
        kind="fixture",
        identity=identity,
        driver=driver,
        model_calls=0,
        sessions=sessions,
    )


def live(docker, identity, model):
    queue = _queue()
    with TemporaryDirectory() as root:
        path = Path(root) / "live"
        signature = interactive.run(
            path, docker, identity, model, queue=queue, steps=2, seed=8, version=3
        )
        events = []
        result = interactive.replay(path, events.append)
        require(
            result.digest == signature and len(events) == 2,
            "live qualification replay mismatch",
        )
        return dict(
            model=model,
            digest=result.header["digest"],
            driver=result.header["driver"],
            model_calls=len(events),
            verified=True,
            elapsed=result.session_elapsed,
            input_tokens=sum(e["answer"]["input"] for e in events),
            output_tokens=sum(e["answer"]["output"] for e in events),
            matches=[
                e["receipt"]["committed"] and e["receipt"]["output"] == t["input"]
                for e, t in zip(events, queue["tasks"])
            ],
        )
