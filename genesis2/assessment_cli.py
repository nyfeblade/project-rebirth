"""Offline assessment commands share no inputs with the live model."""

from pathlib import Path

from . import vm_calls
from . import assessment
from .evidence import write_object, read_object, digest
from .transport import encode


def commands(subs):
    sub = subs.add_parser(
        "rubric",
        help="write a blank output rubric for a tool journal, series, queue or plan",
    )
    sub.add_argument("source", type=Path)
    sub.add_argument("destination", type=Path, help="new local JSON file")
    sub.add_argument(
        "--parent", type=Path, help="verify an individual journal's immediate parent"
    )
    kinds = sub.add_mutually_exclusive_group()
    for kind in ("plan", "queue"):
        kinds.add_argument(
            "--" + kind,
            action="store_const",
            const=kind,
            dest="kind",
            help=f"prepare from a {kind} before running",
        )
    sub.set_defaults(kind="record")
    sub = subs.add_parser(
        "assess", help="check declared outputs and run isolated offline probes"
    )
    sub.add_argument("source", type=Path, help="tool journal or series directory")
    sub.add_argument("sheet", type=Path, help="filled version 1 rubric")
    sub.add_argument(
        "--parent", type=Path, help="verify an individual journal's immediate parent"
    )


def dispatch(a):
    if a.command == "rubric":
        template = assessment.rubric(a.source, kind=a.kind, parent=a.parent)
        write_object(a.destination, template)
        return dict(
            ok=True,
            status="Created",
            assignments=sum(map(len, template["sessions"])),
            rubric_digest=digest(encode(template)),
        )
    sheet = read_object(a.sheet, assessment.MAX_SHEET)
    return assessment.assess(a.source, sheet, parent=a.parent)


def display(data):
    if data["status"] == "Created":
        print(f"Created blank rubric · {data['assignments']} assignments")
        print(
            "Set expect to an object with output and checks, or leave null to exclude a job."
        )
        return
    print(f"Assessed offline · {data['ancestry']} · journal grades unchanged")
    print(
        "Work   Exposure  Result       Attempts  Commits  Action  Blank  Extra  Output and notes"
    )
    for row in data["jobs"]:
        key = f"{row['session']}.{row['job']}"
        action = row["action"] or "–"
        blank = row["blank"]
        empty = ("match" if blank["match"] else "miss") if blank else "–"
        checks = sum(c["original"]["match"] for c in row["checks"])
        ratios = f"{checks}/{row['requested']}" if row["checks"] else "–"
        note = "earlier match" if row["earlier_match"] else ""
        if row["requested"] and not row["checks"]:
            note += " checks skipped"
        values = row["output"]
        output = "–" if values is None else str(values[:8])
        if values is not None and len(values) > 8:
            output = output[:-1] + f", …] ({len(values)} values)"
        print(
            f"{key:<6} {row['exposure']:<9} {row['status']:<11} {row['attempts']:>8}  "
            f"{row['commits']:>7}  {action:>6}  {empty:<6} {ratios:<6} {output} {note}".rstrip()
        )
    t = data["totals"]
    vm_calls.display(t["vm_calls"])
    print(
        f"{t['matched']}/{t['scored']} matched · {t['requires_memory']} lost the match on blank memory"
    )
    if t["tested"]:
        print(
            f"{t['passed']}/{t['tested']} additional checks passed · {t['checks']} requested · {t['check_requires_memory']} lost the match on blank memory"
        )
    elif t["checks"]:
        print(f"No additional checks executed · {t['checks']} requested")
    else:
        print("No additional checks requested")
    print(
        f"Recorded work · {t['calls']} decisions · {t['tokens']} tokens · {t['fuel']} fuel · {t['prior_calls']} prior calls"
    )
    print(
        f"Offline work · {t['check_fuel']} extra check fuel · {t['blank_fuel']} blank memory fuel"
    )
    print("Source", data["digest"])
    print("Rubric", data["rubric_digest"])
