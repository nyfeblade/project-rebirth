"""Offline check of a released collection of fixed actions from blank state."""

import argparse
import hashlib
import json
from pathlib import Path

from . import loom, portfolio
from .isolation import require
from .rawvm import RAM, Guest


def verify_cases(record, run):
    job = record["job"]
    require(0 <= job < 200, "Unexpected contract")
    require(len(record["original"]) == 24, "Missing original inputs")
    for key in ("original", "extra"):
        for inp in record[key]:
            triples = list(zip(inp[::3], inp[1::3], inp[2::3], strict=True))
            expected = portfolio.answer(job, triples)
            if run(inp) != expected:
                require(
                    key == "original" and not record["passed"], "Replay discrepancy"
                )
                return False
        require(record["passed"], "Earlier rejection unexpectedly passed")
    return True


def verify(data, kind, vm=None):
    accepted = set()
    for record in data["runs"][kind]["rows"]:
        source = record["source"]
        require(
            hashlib.sha256(source.encode()).hexdigest() == record["source_sha256"],
            "Source differs",
        )
        if kind == "loom":
            start = loom.execute(source, [], bytes(loom.SIZE))
            require(start["ok"], "Loom setup failed")

            def trial(inp, image=start["memory"]):
                response = loom.execute("call(0)", inp, image)
                return response["output"] if response["ok"] else None
        else:
            err, _ = vm.compile(source)
            require(not err, "C compilation failed")
            fault, _, image = vm.run([])
            require(
                not fault and image == bytes(RAM),
                "Experiment requires blank startup state",
            )

            def trial(inp):
                fault, out, _ = vm.run(inp)
                return None if fault else out

        if verify_cases(record, trial):
            require(record["job"] not in accepted, "Duplicate success")
            accepted.add(record["job"])
    require(accepted == set(range(200)), "Incomplete job coverage")
    return len(accepted)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("records", type=Path)
    cli.add_argument(
        "--c-vm", type=Path, help="Path to your trusted, matching original RawC VM"
    )
    args = cli.parse_args()
    data = json.loads(args.records.read_bytes())
    print("Blank Loom replay", verify(data, "loom"), "of 200")
    if args.c_vm:
        for name in ("guest", "Image", "root.cpio"):
            require(
                hashlib.sha256((args.c_vm / name).read_bytes()).hexdigest()
                == data["vm"][name],
                "VM differs",
            )
        with Guest(args.c_vm) as vm:
            print("Blank C replay", verify(data, "c", vm), "of 200")
