"""Exercise the shipped CLI in a fresh directory. No account calls."""

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path


def check(docker, build):
    with tempfile.TemporaryDirectory(prefix="rebirth-smoke-") as temp:
        work = Path(temp)

        def call(*argv):
            subprocess.run(
                [sys.executable, "-B", "-m", "rebirth", *map(str, argv)], check=True
            )

        def expect(rule):
            if not rule:
                raise RuntimeError("Unexpected smoke result")

        agents = work / "agents"
        call("init", agents)
        solo = agents / "solo.json"
        pair = agents / "pair.json"
        if build:
            call("build", "all", "--docker", docker)
        for kind in ["loom", "quarry", "raw-c", "team", "tideglass"]:
            root = work / kind
            machine = [] if kind in ("loom", "quarry") else ["--docker", docker]
            config = pair if kind in ("team", "tideglass") else solo
            call("run", kind, root, "--steps", 1, "--agents", config, *machine)
            call("export", root)
            expect((root / "Replay.html").stat().st_size > 1000)
            if kind in ("loom", "raw-c"):
                call("audit", root, *machine)
                expect(
                    json.loads((root / "Audit.json").read_bytes())["summary"][
                        "retained"
                    ]
                    == 1
                )
            if kind == "tideglass":
                call("stop", root)
                call("resume", kind, root, "--steps", 2, "--agents", config, *machine)
                data = json.loads((root / "session.json").read_bytes())
                expect(
                    len(data["rows"]) == 4
                    and len(data["messages"]) == 8
                    and data["stage"] == 1
                )
                expect({r["who"] for r in data["rows"]} == {"North", "South"})
                expect(data["rows"][-1]["passed"] == [0])
        print(
            "Five fixture runs verified, including two reset audits and a team restart."
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--docker", default="docker")
    parser.add_argument("--build", action="store_true")
    args = parser.parse_args()
    check(args.docker, args.build)
