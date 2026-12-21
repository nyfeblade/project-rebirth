"""Collect a finite, operator-only window onto a fully verified world journal."""

from . import strategies
from .actions import parse_program, preview
from .isolation import require, Refused
from .offline import describe
from .reports import summarize
from .transport import encode

MAX_BYTES = 8 << 20


def _task(meta, event):
    """Copy only public objective fields. Training targets and private cases stay out."""
    if "plan" in meta:
        block = meta["plan"]["blocks"][event["block"] - 1]
        return dict(
            objective=block["goal"], input=block["inputs"][event["position"] - 1]
        )
    if "mission" in meta:
        stage = meta["mission"]["steps"][event["step"] - 1]
        task = dict(objective=stage["objective"])
        if "public" in stage:
            task["public"] = stage["public"]
        else:
            task["input"] = stage["input"]
            if stage["role"] in ("test", "work"):
                task["expected"] = stage["expected"]
        return task
    config = meta["config"]
    if "queue" in config:
        position = (
            event["step"]
            if config.get("self_direction") or config.get("choose_order")
            else event["serial"]
        )
        item = config["queue"]["tasks"][position - 1]
        return dict(objective=item["goal"], input=item["input"])
    return dict(objective=config["goal"], input=config["inputs"])


def collect(path, *, parent=None, world=1, start=1, limit=64):
    require(type(world) is int and 1 <= world <= 100, "world must be 1 through 100")
    require(type(start) is int and 1 <= start <= 14000, "start must be 1 through 14000")
    require(type(limit) is int and 1 <= limit <= 256, "limit must be 1 through 256")
    events = []
    states = []
    indices = {}
    authors = {None: 0}
    next_serial = None
    remaining = MAX_BYTES

    def charge(record):
        nonlocal remaining
        remaining -= len(encode(record))
        require(remaining >= 0, "report exceeds 8 MiB, lower --limit")

    def intern(key, state):
        if key not in indices:
            info = dict(
                cells=list(state.cells),
                writers=[authors.setdefault(w, len(authors)) for w in state.writers],
                digest=key,
            )
            charge(info)
            indices[key] = len(states)
            states.append(info)
        return indices[key]

    def capture(row, before, after):
        nonlocal next_serial
        serial = row.get("serial", row.get("index"))
        if row.get("world", 0) + 1 != world or serial < start:
            return
        if len(events) == limit:
            if next_serial is None:
                next_serial = serial
            return
        event = describe(row)
        r = row["receipt"]
        if "route" in row and row["answer"] is not None:
            event["program"] = preview(event["raw"])
            event["raw"] = None
        try:
            program = (
                event["program"] if "program" in event else parse_program(event["raw"])
            )
        except Refused:
            program = None
        event.update(
            before=intern(r["before"], before),
            after=intern(r["after"], after),
            program=program,
            retained=r.get("retained", r["committed"]),
            changed=r["changed"],
            seed=row["seed"],
            input_tokens=strategies.usage(row, "input"),
            output_tokens=strategies.usage(row, "output"),
            public_fuel=r["public_fuel"],
        )
        charge(event)
        events.append(event)

    def add_tasks(result):
        require(world <= len(result.worlds), "no such world")
        require(events, "no actions at or after this serial in the selected world")
        for event in events:
            task = _task(result.header, event)
            charge(task)
            event["task"] = task

    summary = summarize(path, parent, on_trace=capture, finish=add_tasks)
    # A bounded window includes only the displayed public assignments.
    summary["config"] = {
        k: v
        for k, v in summary["config"].items()
        if k not in {"goal", "queue", "inputs"}
    }
    page = dict(
        summary=summary,
        world=world,
        start=start,
        next=next_serial,
        events=events,
        states=states,
        authors=list(authors),
    )
    require(len(encode(page)) <= MAX_BYTES, "report exceeds 8 MiB, lower --limit")
    return page
