"""Genesis • local CLI for paired experiments."""

import argparse
import json
import sys
from pathlib import Path

import engine
from provider import DIGESTS, Provider
from vm import require, unique


def encode(row):
    return json.dumps(row, sort_keys=True, allow_nan=False, separators=(",", ":"))


def header(config, model):
    return dict(version=1, config=config, model=model, digest=DIGESTS.get(model))


def run(path, config, model):
    limit = engine.validate(config)
    print(model, "· at most", limit, "calls", flush=True)
    with path.open("x", encoding="ascii") as file:

        def emit(row):
            print(encode(row), file=file, flush=True)
            if "turn" in row:
                print(
                    label(row),
                    "pass" if row["ok"] else ascii(row["error"]),
                    "used",
                    ",".join(row["used"]) or "-",
                    flush=True,
                )

        emit(header(config, model))
        try:
            ask = engine.demo if model == "SCRIPTED" else Provider(model).ask
            engine.Play(config, ask, emit)
        except (OSError, ValueError, KeyboardInterrupt) as exc:
            emit(dict(aborted=type(exc).__name__))
            raise
        emit(dict(complete=True))


def label(r):
    return f"g{r['generation'] + 1} w{r['world'] + 1} {r['arm']:8} {r['task']:6} #{r['turn']}"


def replay(file, observe):
    def read():
        line = file.readline(2**21)
        require(line.endswith(b"\n"), "incomplete or oversized record")
        item = json.loads(line, object_pairs_hook=unique)
        require(type(item) is dict, "expected record")
        require("aborted" not in item, "aborted run")
        return item

    meta = read()
    c = meta["config"]
    model = meta["model"]
    require(
        type(c) is dict
        and model in [*DIGESTS, "SCRIPTED"]
        and encode(meta) == encode(header(c, model)),
        "invalid run header",
    )
    pending = []

    def ask(prompt, seed):
        row = read()
        pending.append(row)
        a = row["answer"]
        require(
            type(a) is dict
            and set(a) == {"input", "output", "seconds", "raw"}
            and type(a["raw"]) is str
            and len(a["raw"]) <= 1048576
            and type(a["input"]) is int
            and 0 <= a["input"] <= 8192
            and type(a["output"]) is int
            and 0 <= a["output"] <= 512
            and type(a["seconds"]) is float
            and 0 <= a["seconds"] < 1e6,
            "invalid usage",
        )
        return engine.demo(prompt, seed) if model == "SCRIPTED" else a

    def compare(row):
        expected = pending.pop() if pending else read()
        require(encode(row) == encode(expected), "replay mismatch")
        observe(row)

    engine.Play(c, ask, compare)
    compare(dict(complete=True))
    require(not file.read(1), "trailing data")
    return meta


class Summary:
    def __init__(self, inspect):
        self.inspect = inspect
        self.totals = {arm: [0] * 7 for arm in ["train", *engine.ARMS]}
        self.pairs = {}
        self.details = []

    def add(self, r):
        if "turn" not in r:
            if "parents" in r and self.inspect:
                self.details.append("parents (zero-based) " + str(r["parents"]))
            return
        a = r["answer"]
        totals = self.totals[r["arm"]]
        for i, value in enumerate(
            [
                r["ok"],
                r["final"],
                1,
                a["input"] + a["output"],
                a["seconds"],
                r["fuel"],
                bool(r["used"]),
            ]
        ):
            totals[i] += value
        if r["final"] and r["arm"] != "train":
            self.pairs.setdefault((r["generation"], r["world"]), {})[r["arm"]] = r["ok"]
        if self.inspect:
            self.details.append(
                label(r)
                + " "
                + ascii(a["raw"][:500])
                + " "
                + ascii(r["error"])
                + " used="
                + repr(r["used"])
            )
            if r["arm"] == "train" and r["ok"]:
                self.details.extend(
                    "  " + k + "(x) = " + v for k, v in r["bank"].items()
                )

    def display(self, meta):
        print(meta["model"], encode(meta["config"]))
        print("arm          pass   calls    tokens   seconds      fuel   reuse calls")
        for arm, (wins, count, calls, tokens, secs, fuel, reuse) in self.totals.items():
            score = f"{wins}/{count}"
            print(
                f"{arm:10}{score:>8}{calls:7}{tokens:10}{secs:10.2f}{fuel:10}{reuse:9}"
            )
        for arm in ["empty", "equipped"]:
            delta = [p["inherit"] - p[arm] for p in self.pairs.values()]
            print(
                "paired wins/ties/losses vs", arm, *(delta.count(i) for i in (1, 0, -1))
            )
        print(
            "Training + inherit:",
            sum(self.totals[a][3] for a in ("train", "inherit")),
            "tokens. Reuse counts attempts invoking unchanged bindings.",
        )
        for line in self.details:
            print(line)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    for action, desc in [
        ("demo", "scripted mechanics only"),
        ("run", "local Ollama experiment"),
        ("verify", "regrade offline"),
        ("report", "verify and summarize"),
    ]:
        sub = subs.add_parser(action, help=desc)
        sub.add_argument("file", type=Path)
        if action in ("demo", "run"):
            for name, default in dict(
                seed=7, worlds=2, generations=3, workers=1, tries=2, budget=500
            ).items():
                sub.add_argument(
                    "--" + name,
                    type=int,
                    default=default,
                    help=f"default {default}, max {engine.LIMITS[name]}",
                )
            sub.add_argument(
                "--select",
                action="store_true",
                help="copy stronger training banks between paired worlds",
            )
            if action == "run":
                sub.add_argument("--model", choices=DIGESTS, default="qwen3:8b")
        if action == "report":
            sub.add_argument("--inspect", action="store_true")
    args = parser.parse_args()
    if args.action in ("run", "demo"):
        config = {k: getattr(args, k) for k in [*engine.LIMITS, "select"]}
        run(args.file, config, getattr(args, "model", "SCRIPTED"))
    summary = Summary(getattr(args, "inspect", False))
    with args.file.open("rb") as file:
        meta = replay(file, summary.add)
    if args.action == "verify":
        print("Verified", meta["model"], "· replay matched")
    else:
        summary.display(meta)


if __name__ == "__main__":
    try:
        main()
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        RecursionError,
        OverflowError,
        KeyboardInterrupt,
    ) as exc:
        print("Error", ascii(str(exc) or type(exc).__name__), file=sys.stderr)
        sys.exit(2)
