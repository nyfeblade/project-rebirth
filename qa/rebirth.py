"""Produce a local research exhibit from two checked, completed experiment logs."""

import hashlib
import json
import shutil
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

from genesis2 import continuum, portfolio, rawc
from genesis2.isolation import require
from genesis2.state_replay import stress, summarize


def build(root):
    target = root / "Research"
    exhibit = target / "Rebirth"
    exhibit.mkdir(exist_ok=True)
    data = {"runs": {}}
    for kind, folder in (("loom", "Continuum"), ("c", "RawC")):
        report = json.loads((target / (kind + ".json")).read_bytes())
        require(
            report["summary"]
            == summarize(report["rows"])
            | ({"actions_with_archive_access": 0} if kind == "loom" else {}),
            "Summary differs",
        )
        # This exhibit describes one specific completed pair of runs. Never
        # apply its narrative automatically to a different research result.
        summary = report["summary"]
        require(
            summary["actions"] == (201 if kind == "loom" else 200)
            and summary["changed_memory"] == (201 if kind == "loom" else 0)
            and summary["accepted"]
            == summary["accepted_on_blank"]
            == summary["jobs"]
            == 200
            and summary["stress_cases"] == 3232
            and summary["stress_failures"] == 0
            and not summary["different_stress_results"]
            and not summary["rescued_on_blank"],
            "This report template describes the original Astra pair only",
        )
        with closing(
            sqlite3.connect(
                (root / folder / "world.sqlite").as_uri() + "?mode=ro", uri=True
            )
        ) as db:
            seed = db.execute("SELECT seed FROM settings").fetchone()[0]
            if kind == "c":
                data["vm"] = json.loads(
                    db.execute("SELECT build FROM settings").fetchone()[0]
                )
            prior = []
            memory = bytes(65536)
            for r in report["rows"]:
                job = r["job"]
                saved, event = db.execute(
                    "SELECT image,event FROM history WHERE id=?", (r["action"],)
                ).fetchone()
                e = json.loads(event)
                prompt = (
                    rawc.prompt(prior, job, e["attempt"] - 1, memory)
                    if kind == "c"
                    else continuum.prompt(job, e["attempt"] - 1, memory, prior)
                )
                r["previous_source_in_prompt"] = (
                    prior[-1]["program"] in prompt if prior else None
                )
                if kind == "loom" and r["action"] == 226:
                    require(
                        r["previous_source_in_prompt"]
                        and prior[-1]["failure"] in prompt
                        and prior[-1]["job"] == 120,
                        "Ferry example differs",
                    )
                memory = saved
                prior.append(e)
                require(
                    e["job"] == job
                    and e["passed"] == r["passed"]
                    and hashlib.sha256(e["program"].encode()).hexdigest()
                    == r["source_sha256"],
                    "Different record",
                )
                r["source"] = e["program"]
                r["failure"] = e["failure"]
                r["original"] = [
                    v
                    for i in range(3)
                    for v, _ in portfolio.cases(job, seed + str(job) + "/" + str(i))
                ]
                r["extra"] = [v for v, _ in stress(job)]
                r["brief"] = portfolio.contract(job)[1]
        require(
            sum(r["previous_source_in_prompt"] is True for r in report["rows"])
            == (179 if kind == "loom" else 199),
            "Prompt exposure differs",
        )
        data["runs"][kind] = report
    payload = json.dumps(data, ensure_ascii=True, separators=(",", ":"))
    (exhibit / "records.json").write_text(payload)
    template = Path(__file__).with_name("rebirth.html").read_text()
    (exhibit / "index.html").write_text(
        template.replace("/*DATA*/null", payload.replace("<", r"\u003c"))
    )
    lib = exhibit / "genesis2"
    lib.mkdir(exist_ok=True)
    (lib / "__init__.py").write_text("")
    base = Path(__file__).resolve().parents[1]
    for part in ("loom", "portfolio", "rawvm", "isolation", "rebirth_evidence"):
        shutil.copyfile(base / "genesis2" / (part + ".py"), lib / (part + ".py"))
    for name, dest in (
        ("rebirth-study.md", "README.md"),
        ("successor-study.md", "protocol.md"),
    ):
        shutil.copyfile(base / "docs" / name, exhibit / dest)
    shutil.make_archive(str(target / "Rebirth"), "zip", target, "Rebirth")


if __name__ == "__main__":
    build(Path(sys.argv[1]).resolve())
