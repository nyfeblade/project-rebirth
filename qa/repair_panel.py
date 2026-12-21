"""Regrade the two shipped development panels locally without Docker or inference."""

from itertools import product
from pathlib import Path
import json

from genesis2 import evidence, machine, stream, stream_core, stream_score
from genesis2.isolation import require
from genesis2.transport import encode

ROOT = Path(__file__).resolve().parents[1] / "examples" / "repairs"
JOBS = ("product", "reverse", "sum", "divide", "balance", "versions")


def oracle(name, inputs):
    """An independent implementation of the customer-facing jobs in this study."""
    require(name in JOBS, "unknown job")
    values = []
    total = 0
    archive = {}
    for vector in inputs:
        if name == "reverse":
            values.append(vector[::-1])
            continue
        if name == "product":
            value = vector[0] * (vector[1] if len(vector) == 2 else 1)
        elif name == "sum":
            value = sum(vector)
        elif name == "balance":
            total += vector[0]
            value = total
        elif name == "divide":
            a, b = vector
            value = 0 if b == 0 else int(a / b)
        else:
            key = vector[0]
            if len(vector) == 2:
                archive[key] = vector[1]
            value = archive[key]
        values.append([value])
    return values


def blank(row, task, target, manual):
    """Single disposable execution of the final action, with no prior data or code."""
    if row["answer"] is None:
        result = machine.execute(f"(call {row['prior']})", task["input"])
        return result["ok"] and result["output"] == target
    _, event = stream_core.step(
        stream_core.State(), task, lambda _: row["answer"], manual=manual
    )
    receipt = event["receipt"]
    return receipt["committed"] and receipt["output"] == target


def _first(row):
    drafts = row.get("drafts", [])
    return drafts[0]["answer"] if drafts else row["answer"]


def verify(path, sheet, order, manual, repairs):
    events = []
    checkpoints = {}

    def capture(world, serial, state):
        checkpoints[serial] = state

    result = stream.replay(path, events.append, on_commit=capture)
    header = result.header
    config = header["config"]
    require(
        header["model"] == "qwen3:8b"
        and header["digest"]
        == "500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41"
        and header["driver"]
        == "d585c588e4f89b036b5a98fe45ff86e094afa503b7a9f8cad93c2946543c5e5b"
        and header["identity"]["profile"]["name"] == "claude"
        and header["identity"]["image"]
        == "sha256:7f1974e86fd9635b0ebd8a5083afb9b5037a89826cfb58aa34047426c9d852a0"
        and header["prompt_version"] == 2 + repairs
        and config["manual"] == manual
        and config["order"] == order
        and config["seed"] == 303
        and config.get("repairs", 0) == repairs,
        "wrong study condition",
    )
    run = stream_score.score(path, sheet)["runs"][0]
    require(run["digest"] == result.digest, "changed study fixture")
    t = run["totals"]
    tasks = list(stream_core.requests(sheet["plan"]))
    lost = []
    for row, task, request in zip(events, tasks, run["requests"], strict=True):
        if request["correct"] and not blank(row, task, request["expected"], manual):
            lost.append(row["serial"])
    artifacts = []
    for event in events:
        if event["route"] != "install":
            continue
        serial = event["serial"]
        entry = event["handler"]
        cells = checkpoints[serial].cells
        # Each probe starts immediately after installation. These familiar
        # inputs measure replacement behavior, not unseen generalization.
        matches = []
        identities = set()
        for task, request in zip(tasks, run["requests"], strict=True):
            receipt = machine.execute(f"(call {entry})", task["input"], cells)
            identities.add(receipt["calls"][0]["sha256"])
            if receipt["ok"] and receipt["output"] == request["expected"]:
                matches.append(task["serial"])
        require(len(identities) == 1, "inconsistent retained entry")
        artifacts.append(
            dict(serial=serial, entry=entry, sha256=identities.pop(), correct=matches)
        )
    summaries = t | dict(
        artifact_checks=artifacts,
        digest=result.digest,
        strategy=events[0]["strategy"],
        blank_losses=lost,
        installs=[r["serial"] for r in events if r["route"] == "install"],
    )
    design = {k: v for k, v in header.items() if k not in ("config", "prompt_version")}
    # Only prompt version and the repair limit may differ between treatments.
    design["config"] = {k: v for k, v in config.items() if k != "repairs"}
    return encode(design), events, run["requests"], summaries


def compare(plain, retry):
    require(plain[0] == retry[0], "unmatched study fixtures")
    groups = {"both": [], "neither": [], "gain": [], "loss": []}
    comparable = identical = 0
    for left, right, a, b in zip(plain[1], retry[1], plain[2], retry[2], strict=True):
        x, y = _first(left), _first(right)
        if x and y and (x["task_sha256"], x["seed"]) == (y["task_sha256"], y["seed"]):
            comparable += 1
            identical += x["raw"] == y["raw"]
        key = (
            ("both" if a["correct"] else "neither")
            if a["correct"] == b["correct"]
            else ("gain" if b["correct"] else "loss")
        )
        groups[key].append(a["serial"])
    return dict(
        plain=plain[3],
        retry=retry[3],
        same_first_prompt=comparable,
        identical_response=identical,
        paired=groups,
    )


def audit():
    rows = []
    for job in JOBS:
        sheet = evidence.read_object(ROOT / (job + "-answers.json"))
        plan = evidence.read_object(ROOT / (job + ".json"))
        (block,) = plan["blocks"]
        require(
            plan["name"] == job
            and encode(sheet["plan"]) == encode(plan)
            and len(block["inputs"]) == 8
            and encode(dict(outputs=oracle(job, block["inputs"])))
            == encode(dict(outputs=sheet["outputs"])),
            "incorrect study targets",
        )
        for order, manual in product(("once-first", "batch-first"), (False, True)):
            filename = job + "-" + order + ("-manual" if manual else "") + ".jsonl"
            plain = verify(ROOT / "plain" / filename, sheet, order, manual, 0)
            retry = verify(ROOT / "retry" / filename, sheet, order, manual, 1)
            rows.append(
                dict(job=job, order=order, manual=manual, **compare(plain, retry))
            )
    return rows


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2))
