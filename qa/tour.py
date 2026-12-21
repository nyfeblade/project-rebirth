"""Create the offline Genesis tour using the supplied public studies."""

import argparse
import base64
import hashlib
import os
from pathlib import Path
from string import Template

from genesis2 import challenge, evidence, report, stream_page, stream_score
from genesis2.isolation import require
from genesis2.timeline import MAX_BYTES

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "examples"
STREAMS = DATA / "streams"
REPAIRS = DATA / "repairs"
BARE = DATA / "bare"
RUNS = (
    (
        "Bare",
        BARE / "service-choice",
        STREAMS / "service-answers.json",
        "service-manual",
    ),
    (
        "Approvals",
        BARE / "approvals-choice",
        BARE / "approvals-answers.json",
        "approvals-manual",
    ),
    (
        "Planning",
        STREAMS / "planning/once-first",
        STREAMS / "service-answers.json",
        "once-first-manual",
    ),
    (
        "Service",
        STREAMS / "journals/claude-choice",
        STREAMS / "service-answers.json",
        "claude-manual",
    ),
    (
        "Automation",
        STREAMS / "journals/claude-guided",
        STREAMS / "guided-answers.json",
        "claude-guided_manual",
    ),
    (
        "Repair",
        REPAIRS / "retry/product-once-first",
        REPAIRS / "product-answers.json",
        "product-once-first-manual",
    ),
)


def _write(path, text):
    data = text.encode("utf-8")
    require(len(data) <= MAX_BYTES, "report exceeds size limit")
    with evidence.new_file(path) as dst:
        dst.write(data)
        dst.flush()
        os.fsync(dst.fileno())


def _index(metrics):
    style = (HERE / "tour.css").read_text(encoding="utf-8")
    fingerprint = base64.b64encode(hashlib.sha256(style.encode()).digest()).decode(
        "ascii"
    )
    page = Template((HERE / "tour.html").read_text(encoding="utf-8"))
    return page.substitute(style=style, hash=fingerprint, **metrics)


def create(folder):
    folder.mkdir(mode=0o700)
    values = {}
    for name, base, sheet_path, control in RUNS:
        path = base.with_suffix(".jsonl")
        other = base.with_name(control)
        sheet = evidence.read_object(sheet_path)
        scores = stream_score.score(
            path, sheet, other.with_suffix(".jsonl"), explain=True
        )
        stream_page.write(folder / (name + ".html"), sheet["plan"], scores)
        choice, manual = scores["runs"]
        for key, run in ((name, choice), (name + "Manual", manual)):
            totals = run["totals"]
            values[key] = f"{int(totals['correct'])}/{int(totals['requests'])}"
            values[key + "Calls"] = int(totals["calls"])
            values[key + "Auto"] = int(totals["automatic_correct"])
    trials = challenge.assess(
        STREAMS / "planning/once-first.jsonl",
        evidence.read_object(DATA / "challenge/services.json"),
        [(1, 100), (7, 100)],
    )
    _write(folder / "ToolTrials.html", report.render(trials, challenge=True))
    for key, tool in zip(("first", "second"), trials["tools"], strict=True):
        values[key] = f"{int(tool['chained']['correct'])}/{int(trials['steps'])}"
    for name, source, parent in (
        ("Invoice", "projects/invoice-claude", None),
        ("Handoff", "handoff/explicit-codex", "native/creation-claude"),
        ("Decisions", "decisions/installation-codex", None),
        ("Choices", "agenda/reverse-claude", None),
    ):
        result = report.write(
            DATA / (source + ".jsonl"),
            folder / (name + ".html"),
            parent=DATA / (parent + ".jsonl") if parent else None,
        )
        require(result["next_start"] is None, "incomplete tour report")
    _write(folder / "StartHere.html", _index(values))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("folder", type=Path, help="new directory for the tour")
    try:
        create(parser.parse_args().folder)
    except (ValueError, OSError, KeyError, TypeError):
        parser.exit(
            2,
            "Tour creation failed. Check bundled examples and choose a new directory.\n",
        )
    print("Open StartHere.html in your new directory.")
