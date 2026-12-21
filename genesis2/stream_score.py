"""Offline scoring. No expectations are supplied to a running stream."""

from pathlib import Path

from . import stream_repairs
from . import strategies
from . import vm_calls
from . import stream, stream_core
from .evidence import digest, read_object
from .isolation import require
from .transport import encode


def parser(subs):
    sub = subs.add_parser(
        "score-stream", help="judge a verified request stream offline"
    )
    sub.add_argument("log", type=Path)
    sub.add_argument(
        "--html",
        type=Path,
        help="write a private interactive copy including expected outputs and source excerpts",
    )
    sub.add_argument("answers", type=Path)
    sub.add_argument(
        "--against",
        type=Path,
        help="compare against the same experiment under the other policy",
    )


def _request(row, explain):
    receipt = row["receipt"]
    planning = strategies.facts(row)
    answer = row["answer"]
    interrupted = row["prior"] is not None and answer is not None
    return dict(
        serial=row["serial"],
        block=row["block"],
        position=row["position"],
        route=row["route"],
        prior=row["prior"],
        handler=row["handler"],
        actual=receipt["output"],
        delivered=receipt["committed"],
        interrupted=interrupted,
        recovered=interrupted and receipt["committed"],
        inference=answer is not None,
        strategy=row.get("strategy"),
        planning=planning,
        seed=row["seed"],
        drafts=stream_repairs.describe(row, explain=explain),
        **stream_repairs.costs(row),
        calls=int(answer is not None)
        + int(planning is not None)
        + len(row.get("drafts", [])),
        tokens=strategies.usage(row, "input") + strategies.usage(row, "output"),
        elapsed=strategies.usage(row, "elapsed"),
        transactions=len(row["parts"]),
        fuel=receipt["fuel"],
        **vm_calls.observe(receipt["calls"]),
        prior_calls=sum(r["count"] for r in receipt["reused"]),
    )


def _count(rows):
    return dict(
        **vm_calls.combine(rows),
        requests=len(rows),
        correct=sum(r["correct"] for r in rows),
        failed=sum(not r["delivered"] for r in rows),
        wrong=sum(r["delivered"] and not r["correct"] for r in rows),
        automatic=sum(not r["inference"] for r in rows),
        automatic_correct=sum(not r["inference"] and r["correct"] for r in rows),
        calls=sum(r["calls"] for r in rows),
        planning_calls=sum(r["planning"] is not None for r in rows),
        planning_tokens=sum(
            r["planning"]["tokens"] for r in rows if r["planning"] is not None
        ),
        code_calls=sum(r["inference"] + r["repair_calls"] for r in rows),
        repair_calls=sum(r["repair_calls"] for r in rows),
        repair_tokens=sum(r["repair_tokens"] for r in rows),
        retried=sum(bool(r["drafts"]) for r in rows),
        repaired=sum(bool(r["drafts"]) and r["delivered"] for r in rows),
        repaired_correct=sum(bool(r["drafts"]) and r["correct"] for r in rows),
        interruptions=sum(r["interrupted"] for r in rows),
        recoveries=sum(r["recovered"] for r in rows),
        **{
            field: sum(r[field] for r in rows)
            for field in ("transactions", "fuel", "prior_calls", "tokens", "elapsed")
        },
    )


def _score(path, sheet, explain):
    rows = []

    def collect(row, before, after):
        request = _request(row, explain)
        if explain:
            from .stream_page import trace

            request["trace"] = trace(row, before)
        rows.append(request)

    verified = stream.replay(path, on_trace=collect)
    header = verified.header
    expected = stream_core.targets(header["plan"], sheet)
    for request, target in zip(rows, expected, strict=True):
        request["expected"] = target
        request["correct"] = request["delivered"] and request["actual"] == target
    blocks = []
    for n in range(1, len(header["plan"]["blocks"]) + 1):
        blocks.append(dict(block=n, **_count([r for r in rows if r["block"] == n])))
    mode = "manual" if header["config"]["manual"] else "choice"
    design = header | dict(
        config={k: v for k, v in header["config"].items() if k != "manual"}
    )
    return encode(design), dict(
        mode=mode,
        bare=header["config"].get("bare", False),
        order=header["config"].get("order"),
        repairs=header["config"].get("repairs", 0),
        model=header["model"],
        model_digest=header["digest"],
        seed=header["config"]["seed"],
        identity=header["identity"],
        driver=header["driver"],
        prompt_version=header["prompt_version"],
        digest=verified.digest,
        requests=rows,
        blocks=blocks,
        totals=_count(rows),
    )


def _compare(first, second):
    require(
        first["mode"] != second["mode"], "choose one manual and one agent-choice stream"
    )
    manual, choice = (first, second) if first["mode"] == "manual" else (second, first)
    paired = dict(both=0, neither=0, choice_only=0, manual_only=0)
    for left, right in zip(manual["requests"], choice["requests"], strict=True):
        if left["correct"] == right["correct"]:
            paired["both" if left["correct"] else "neither"] += 1
        else:
            paired["manual_only" if left["correct"] else "choice_only"] += 1
    difference = {
        k: manual["totals"][k] - choice["totals"][k]
        for k in ("calls", "tokens", "transactions", "fuel", "correct", "elapsed")
    }
    return dict(paired=paired, manual_minus_choice=difference)


def score(log, sheet, against=None, *, explain=False):
    design, run = _score(log, sheet, explain)
    runs = [run]
    comparison = None
    if against is not None:
        alternate, other = _score(against, sheet, explain)
        require(
            design == alternate,
            "different plan, client, seed, model, driver, order, repairs or prompt version",
        )
        comparison = _compare(run, other)
        runs.append(other)
    return dict(
        ok=True,
        status="Stream scored",
        sheet_digest=digest(encode(sheet)),
        plan_digest=digest(encode(sheet["plan"])),
        runs=runs,
        comparison=comparison,
    )


def dispatch(a):
    sheet = read_object(a.answers, stream_core.MAX_SHEET)
    result = score(a.log, sheet, a.against, explain=a.html is not None)
    if a.html is not None:
        from .stream_page import write

        write(a.html, sheet["plan"], result)
        for run in result["runs"]:
            for request in run["requests"]:
                del request["trace"]
                for draft in request["drafts"]:
                    del draft["program"], draft["size"]
        result["html_created"] = True
    return result


def _vector(values):
    return str(values) if len(values) <= 8 else str(values[:8]) + " …"


def display(data):
    print("Offline stream assessment · journal unchanged")
    if data["runs"][0].get("bare"):
        print("Bare reference · no worked examples or planning menu")
    for run in data["runs"]:
        print(
            run["mode"],
            "·",
            run["identity"]["profile"]["name"],
            "·",
            run["model"],
            "·",
            run["digest"],
        )
        print("Request  Route       Result     Actual / expected")
        for row in run["requests"]:
            job = f"{row['block']}.{row['position']}"
            result = (
                "correct"
                if row["correct"]
                else "wrong"
                if row["delivered"]
                else "failed"
            )
            print(
                f"{job:<9}{row['route']:<12}{result:<11}{_vector(row['actual'])} / {_vector(row['expected'])}"
            )
        totals = run["totals"]
        vm_calls.display(totals)
        if run["repairs"]:
            print(
                f"{totals['repair_calls']} repair decisions · {totals['repair_tokens']} repair tokens · {totals['repaired']}/{totals['retried']} retried requests delivered · {totals['repaired_correct']} correct"
            )
        if run["order"]:
            print(
                f"Strategy order {run['order']} · {totals['planning_calls']} planning decisions · {totals['planning_tokens']} planning tokens · {totals['code_calls']} code decisions"
            )
        print(
            f"{totals['correct']}/{totals['requests']} correct · {totals['automatic_correct']} correct without inference · {totals['automatic']} unattended"
        )
        print(
            f"{totals['calls']} decisions · {totals['tokens']} tokens · {totals['transactions']} VM transactions · {totals['fuel']} fuel"
        )
    if data["comparison"]:
        p = data["comparison"]["paired"]
        print(
            f"Both correct {p['both']} · neither {p['neither']} · choice only {p['choice_only']} · manual only {p['manual_only']}"
        )
        diff = data["comparison"]["manual_minus_choice"]
        print(
            f"Manual minus choice · {diff['calls']} decisions · {diff['tokens']} tokens · {diff['transactions']} VM transactions · {diff['fuel']} fuel"
        )
    print("Answer sheet", data["sheet_digest"])
    if data.get("html_created"):
        print(
            "Saved private HTML including objectives, inputs, expected answers and program excerpts."
        )
