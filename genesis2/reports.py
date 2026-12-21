"""Compute bounded, verified summaries. Keep evaluation arms and costs separate."""

from copy import deepcopy
from dataclasses import replace

from . import stream_repairs
from . import vm_calls
from .experiments import replay_world, WORKFLOW
from .machine import execute
from .stream import FORMAT as STREAM
from .evidence import digest
from .transport import encode
from .supervisor import expected
from .models import policy
from .isolation import require


def counters(graded):
    return dict(
        tasks=0,
        passed=0 if graded else None,
        attempts=0,
        commits=0,
        tokens=0,
        input_tokens=0,
        output_tokens=0,
        model_seconds=0.0,
        elapsed=None,
        fuel=0,
        public_fuel=0,
        writes=0,
        probes=0,
        probes_passed=0,
        **vm_calls.observe(),
        prior_calls=0,
        private_prior_calls=0,
        reuse_transactions=0,
    )


def charge(stats, answer):
    stats["attempts"] += int(answer is not None)
    if answer is not None:
        for name in ("input", "output"):
            stats[name + "_tokens"] += answer[name]
            stats["tokens"] += answer[name]
        stats["model_seconds"] += answer["seconds"]
        if "elapsed" in answer:
            stats["elapsed"] = (stats["elapsed"] or 0.0) + answer["elapsed"]


def add(stats, answer, receipt, final):
    if "source_bytes" in receipt:
        for field in ("source_bytes", "wire_bytes", "over_limit", "retained"):
            stats[field] = stats.get(field, 0) + int(receipt[field] or 0)
        stats["unmeasured"] = stats.get("unmeasured", 0) + int(
            receipt["source_bytes"] is None
        )
    if "entry" in receipt:
        for key, amount in (
            ("retained", int(receipt["retained"])),
            ("private_entry_calls", sum(u["count"] for u in receipt["entry_reused"])),
            ("private_requests", sum(c["requests"] for c in receipt["checks"])),
            ("public_deliveries", int(receipt["locked"])),
        ):
            stats[key] = stats.get(key, 0) + amount
    stats["tasks"] += int(final)
    if stats["passed"] is not None:
        stats["passed"] += int(receipt["passed"])
    stats["commits"] += int(receipt["committed"])
    if receipt["committed"]:
        stats["writes"] += len(receipt["touched"])
    charge(stats, answer)
    for name in ("fuel", "public_fuel", "probes"):
        stats[name] += receipt[name]
    stats["probes_passed"] += sum(p["passed"] for p in receipt["checks"])
    for key, value in vm_calls.observe(receipt["calls"]).items():
        stats[key] += value
    stats["prior_calls"] += sum(r["count"] for r in receipt["reused"])
    stats["private_prior_calls"] += sum(r["count"] for r in receipt["private_reused"])
    stats["reuse_transactions"] += int(
        bool(receipt["reused"] or receipt["private_reused"])
    )


def design(meta):
    fields = (
        "format",
        "config",
        "mission",
        "prompt_version",
        "driver",
        "model",
        "digest",
        "parent",
    )
    if meta["format"] == STREAM:
        fields += ("plan",)
    return digest(encode({key: meta.get(key) for key in fields}))


def workflow_cost(meta, arms):
    """One setup per journal for the operator kit, per preparation for agents."""
    source = meta["mission"]["kit"]
    compiled = execute(source) if source else None
    kit = dict(
        source_bytes=len(source),
        public_fuel=compiled["fuel"] if compiled else 0,
        writes=len(compiled["touched"]) if compiled else 0,
    )
    costs = dict(kit=kit, prior_investment_unknown=meta["parent"] is not None)
    for arm, initial in (
        ("inherit", arms.get("prepare", {})),
        ("empty", {}),
        ("equipped", kit),
    ):
        costs[arm] = {
            key: arms[arm][key] + initial.get(key, 0)
            for key in (
                "source_bytes",
                "unmeasured",
                "wire_bytes",
                "writes",
                "public_fuel",
                "tokens",
                "attempts",
            )
        }
    return costs


def summarize(
    path, parent=None, *, observe=None, on_commit=None, on_trace=None, finish=None
):
    arms = {}
    pairs = {}
    jobs = dict(
        requests=0,
        code_calls=0,
        retried=0,
        repaired=0,
        repair_calls=0,
        repair_tokens=0,
        planning_calls=0,
        planning_tokens=0,
        plans_once=0,
        plans_batch=0,
        plans_invalid=0,
        automatic=0,
        install=0,
        direct=0,
        failed=0,
        activations=0,
        component_errors=0,
        transactions=0,
        discarded_transactions=0,
        interruptions=0,
        recoveries=0,
    )

    def count(row):
        arm = row.get("arm", "open")
        receipt = row["receipt"]
        final = row.get("final", True)
        if arm not in arms:
            arms[arm] = counters(arm not in ("open", "prepare"))
        add(arms[arm], row["answer"], receipt, final)
        if final and arm in ("inherit", "empty", "equipped"):
            key = (row["generation"], row["world"], row["step"])
            pairs.setdefault(key, {})[arm] = receipt["passed"]
        if "route" in row:
            jobs["requests"] += 1
            jobs["code_calls"] += int(row["answer"] is not None)
            if row.get("drafts"):
                jobs["retried"] += 1
                jobs["repaired"] += int(receipt["committed"])
                jobs["code_calls"] += len(row["drafts"])
                for draft in row["drafts"]:
                    charge(arms[arm], draft["answer"])
                for key, value in stream_repairs.costs(row).items():
                    jobs[key] += value
            if row.get("planning") is not None:
                plan = row["planning"]
                charge(arms[arm], plan["answer"])
                jobs["planning_calls"] += 1
                jobs["planning_tokens"] += (
                    plan["answer"]["input"] + plan["answer"]["output"]
                )
                jobs["plans_" + plan["choice"]] += 1
            jobs[row["route"]] += 1
            jobs["transactions"] += len(row["parts"])
            jobs["activations"] += sum(
                part["kind"] == "activate" for part in row["parts"]
            )
            jobs["component_errors"] += sum(
                bool(part["error"]) for part in row["parts"]
            )
            jobs["discarded_transactions"] += sum(
                not part["retained"] for part in row["parts"]
            )
            if row["prior"] is not None and row["route"] != "automatic":
                jobs["interruptions"] += 1
                jobs["recoveries"] += int(receipt["committed"])
        if observe is not None:
            observe(row)

    checked = replay_world(
        path, count, parent_path=parent, on_commit=on_commit, on_trace=on_trace
    )
    if finish is not None:
        # Worlds are immutable. Isolate the mutable metadata before notification.
        finish(
            replace(
                checked,
                header=deepcopy(checked.header),
                session_summary=deepcopy(checked.session_summary),
            )
        )
    meta = checked.header
    identity = meta["identity"]
    if meta["format"] == STREAM:
        mission = meta["plan"]["name"]
        dispatch = "text"
    elif "mission" in meta:
        mission = meta["mission"]["name"]
        dispatch = "text"
    else:
        mission = "tools"
        dispatch = meta.get("dispatch", "messages-mcp-1")
    world_stats = [
        dict(world=i, occupied=sum(v != 0 for v in w.cells), digest=w.identity())
        for i, w in enumerate(checked.worlds, 1)
    ]
    paired = {}
    training = None
    if pairs:
        for other in ("empty", "equipped"):
            diff = [int(p["inherit"]) - int(p[other]) for p in pairs.values()]
            paired[other] = dict(
                wins=diff.count(1), ties=diff.count(0), losses=diff.count(-1)
            )
        training = (
            arms["inherit"]["tokens"]
            + arms.get("train", {}).get("tokens", 0)
            + arms.get("build", {}).get("tokens", 0)
            + arms.get("prepare", {}).get("tokens", 0)
        )
    actual = checked.session_elapsed
    if actual is None:
        actual = sum(s["elapsed"] for s in arms.values())
    origin = meta.get("parent")
    ancestry = (
        "verified" if checked.parent_verified else "unconfirmed" if origin else "root"
    )
    return dict(
        ok=True,
        status="Verified",
        prompt_version=meta.get("prompt_version", 1),
        # All replay parsers compare every journal proof to this policy on replay.
        policy="local-container-1",
        runtime=expected()["kernel"],
        format=meta["format"],
        dispatch=dispatch,
        digest=checked.digest,
        driver=meta["driver"],
        client_digest=digest(encode(identity)),
        client=identity["profile"]["name"],
        image=identity["image"],
        model=meta["model"],
        weight_policy=policy(meta["model"]),
        model_digest=meta["digest"],
        config=meta["config"],
        mission=mission,
        **(dict(stream=jobs, graded=False) if meta["format"] == STREAM else {}),
        design=design(meta),
        ancestry=ancestry,
        parent=dict(digest=origin["digest"], at=origin["at"], world=origin["world"] + 1)
        if origin
        else None,
        **(
            dict(session=checked.session_summary)
            if checked.session_summary is not None
            else {}
        ),
        calls=sum(s["attempts"] for s in arms.values()),
        elapsed=actual,
        arms=arms,
        paired=paired,
        worlds=world_stats,
        token_cost_with_training=training,
        **(
            dict(workflow_cost=workflow_cost(meta, arms))
            if meta["format"] == WORKFLOW
            else {}
        ),
    )


def compare(paths):
    require(1 <= len(paths) <= 16, "compare 1 through 16 completed studies")
    runs = []
    seen = set()
    for path in paths:
        item = summarize(path)
        require(item["paired"], "comparison requires scored evaluation tasks")
        require(item["digest"] not in seen, "duplicate journal")
        require(
            not runs or runs[0]["design"] == item["design"],
            "different model, task, reference, schedule, parent or driver",
        )
        seen.add(item["digest"])
        runs.append(item)
    return dict(ok=True, status="Compared", runs=runs)
