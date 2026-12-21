"""Offline regrade of the four frozen instruction follow-ups."""

import json
from pathlib import Path

from genesis2.broker import validate_answer, validate_lock
from genesis2.evidence import opened, Reader
from genesis2.isolation import require
from genesis2.objectives import build
from genesis2.schedule import play
from genesis2.transport import encode


def check(path, seed, variant):
    require(
        seed in (106, 209) and type(variant) is int and variant in (0, 1),
        "unknown development case",
    )
    config = dict(worlds=1, generations=1, workers=1, tries=2, budget=18, seed=seed)
    mission = build("revisions", seed)
    with opened(path) as f:
        reader = Reader(f)
        meta = reader.take()
        identity = validate_lock(meta.get("identity"))
        driver = meta.get("driver")
        canonical = dict(
            config=config,
            mission=mission,
            variant=variant,
            identity=identity,
            driver=driver,
            model="qwen3:8b",
        )
        require(
            identity["profile"]["name"] == "opencode"
            and encode(meta) == encode(canonical),
            "unexpected development manifest",
        )
        pending = []
        totals = dict(
            calls=0,
            training=0,
            evaluations=0,
            tokens=0,
            at_cap=0,
            seed=seed,
            variant=variant,
        )

        def request(task, seed):
            event = reader.take()
            a = event.get("answer")
            validate_answer(a, task, seed, identity, "qwen3:8b", "machine", driver)
            pending.append(event)
            return a

        def match(event):
            require(encode(pending.pop()) == encode(event), "decision mismatch")
            a = event["answer"]
            totals["calls"] += 1
            totals["tokens"] += a["input"] + a["output"]
            totals["at_cap"] += a["output"] == 512
            totals["training" if event["arm"] == "train" else "evaluations"] += event[
                "receipt"
            ]["passed"]

        worlds = play(config, mission, request, match, version=variant + 1)
        return dict(
            **totals,
            digest=reader.finish(),
            occupied=sum(v != 0 for v in worlds[0].cells),
            client=identity["image"],
            driver=driver,
        )


def verify(folder):
    runs = [
        check(folder / f"H1-confirm-{s}-{v}.jsonl", s, v)
        for s, v in [(106, 0), (106, 1), (209, 1), (209, 0)]
    ]
    require(
        len({(r["driver"], r["client"]) for r in runs}) == 1, "incompatible clients"
    )
    return runs


if __name__ == "__main__":
    print(
        json.dumps(
            verify(
                Path(__file__).resolve().parents[1]
                / "examples/development/confirmation"
            ),
            indent=2,
        )
    )
