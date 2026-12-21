"""A repair sees one failed public submission for this request only."""

from .actions import parse_program
from .diagnostics import NOTES
from .isolation import Refused
from .machine import SOURCE, syntax_detail


def note(event):
    """No grading details, raw malformed envelopes or new customer input."""
    error = event["receipt"]["error"]
    stage = event["parts"][-1]["kind"]
    lines = [
        "The previous attempt on this same input failed. All edits were rolled back. Repair the program.",
        f"Failure during {stage}: {error[:160]}",
    ]
    try:
        program = parse_program(event["answer"]["raw"])
    except Refused:
        lines.append("Send just one complete JSON object with a program string.")
        if event["answer"]["output"] == 512:
            lines.append("The response used all 512 tokens. Try a shorter expression.")
    else:
        if 0 < len(program) <= SOURCE and program.isascii() and program.isprintable():
            detail = syntax_detail(program)
            if detail:
                lines.append(detail)
            if error in NOTES:
                lines.append(NOTES[error])
            lines.append("Failed submission (up to 500 characters): " + program[:500])
    return "\n".join(lines)[:1000].rstrip()


def seed(meta, task, count, attempt):
    first = meta["config"]["seed"]
    index = task["serial"] - 1
    if attempt == 1:
        return first + index
    config = meta["config"]
    # Keep the repair seed schedule paired even when --manual skips planning.
    reserved = len(meta["plan"]["blocks"]) if "order" in config else 0
    return first + count + reserved + index * config["repairs"] + attempt - 2


def joined(events):
    """Collapse verified attempts for observation. The journal retains each one."""
    final = events[-1]
    discarded = events[:-1]
    drafts = []
    parts = []
    for event in discarded:
        drafts.append(
            dict(
                seed=event["seed"],
                answer=event["answer"],
                error=event["receipt"]["error"],
                start=len(parts),
                length=len(event["parts"]),
            )
        )
        parts.extend(event["parts"])
    parts.extend(final["parts"])
    fuel = sum(p["fuel"] for p in parts)
    receipt = final["receipt"] | dict(
        fuel=fuel, public_fuel=fuel, calls=[c for p in parts for c in p["calls"]]
    )
    return final | dict(
        prior=events[0]["prior"], parts=parts, drafts=drafts, receipt=receipt
    )


def costs(row):
    """Repair costs cover actions after the first, including the last action."""
    drafts = row.get("drafts", [])
    if not drafts:
        return dict(repair_calls=0, repair_tokens=0)
    retries = [d["answer"] for d in drafts[1:]] + [row["answer"]]
    return dict(
        repair_calls=len(retries),
        repair_tokens=sum(r["input"] + r["output"] for r in retries),
    )


def describe(row, *, explain):
    """Discarded actions. Exclude raw envelopes and truncate even valid code."""
    from .actions import preview

    result = []
    for entry in row.get("drafts", []):
        reply = entry["answer"]
        first = entry["start"]
        length = entry["length"]
        action = dict(
            seed=entry["seed"],
            error=entry["error"],
            start=first,
            length=length,
            input=reply["input"],
            output=reply["output"],
            tokens=reply["input"] + reply["output"],
            seconds=reply["seconds"],
            elapsed=reply["elapsed"],
        )
        if explain:
            program = preview(reply["raw"])
            action.update(program=program[:700], size=len(program))
        result.append(action)
    return result
