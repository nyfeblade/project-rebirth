"""Run Project Rebirth from a clean checkout with your own agents."""

import argparse
import fcntl
import hashlib
import json
import os
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path

from genesis2 import team, tide
from genesis2.isolation import Refused, require
from genesis2.quarry_run import atomic

from . import audit, guest, solo, viewer, wire, workspace

MODES = ("loom", "quarry", "raw-c", "team", "tideglass")


def save(path, obj):
    atomic(path, json.dumps(obj, indent=2).encode())


def image_kind(kind):
    return (
        "tideglass"
        if kind == "tideglass"
        else "c"
        if kind in ("team", "raw-c")
        else None
    )


def launch(opts):
    root = opts.directory.resolve()
    kind = opts.experiment
    agents = opts.agents.resolve()
    clients = wire.load(agents, kind)
    mode = image_kind(kind)
    image = guest.identify(opts.docker, mode) if mode else None
    require(
        0
        < opts.steps
        <= ({"team": team.LIMIT, "tideglass": tide.MAX_ROUNDS}.get(kind, 4096)),
        "Step ceiling outside this experiment's range",
    )
    require(
        not opts.from_pilot or kind == "tideglass",
        "Only Tideglass can inherit a team pilot",
    )
    if opts.resume:
        require((root / "manifest.json").is_file(), "No existing run to resume")
    else:
        root.mkdir(parents=True, exist_ok=False, mode=0o700)
    identity = {
        "protocol": wire.VERSION,
        "experiment": kind,
        "participants": list(clients),
        "configuration_sha256": hashlib.sha256(agents.read_bytes()).hexdigest(),
        "image": image,
    }
    with (root / "run.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if opts.resume:
            cfg = viewer.read(root, "manifest.json")
            require(
                all(cfg[k] == v for k, v in identity.items()),
                "Experiment, agents or VM changed. Start a separate run.",
            )
            require(opts.steps >= cfg["steps"], "Steps are a cumulative ceiling")
            require(
                not opts.from_pilot and opts.seed is None and opts.channel is None,
                "Resume uses the saved starting state, seed and channel",
            )
            (root / "STOP").unlink(missing_ok=True)
        else:
            cfg = {
                **identity,
                "start": time.time(),
                "seed": opts.seed or secrets.token_hex(16),
            }
            if kind == "tideglass":
                pilot = (
                    viewer.read(opts.from_pilot, "session.json")
                    if opts.from_pilot
                    else None
                )
                if pilot:
                    require(
                        pilot.get("phase") == "All services passed"
                        and pilot.get("participants") == list(clients),
                        "Need a completed pilot by this pair",
                    )
                initial = pilot["files"] if pilot else {}
                state = {
                    "round": 1,
                    "first": 1,
                    "stage": 0,
                    "release": 0,
                    "rows": [],
                    "initial": initial,
                    "files": initial,
                    "pilot": bool(pilot),
                    "portable": True,
                    "participants": list(clients),
                    "start": cfg["start"],
                    "channel": opts.channel or "direct",
                    "inherited": [
                        {"who": r["who"], "message": r["message"]}
                        for r in pilot["rows"]
                    ]
                    if pilot
                    else [],
                }
                save(root / "session.json", state)
            elif kind == "team":
                save(
                    root / "session.json",
                    {
                        "round": 1,
                        "n": 2,
                        "rows": [],
                        "files": {},
                        "seed": cfg["seed"],
                        "start": cfg["start"],
                    },
                )
        cfg["steps"] = opts.steps
        save(root / "manifest.json", cfg)

        def world(_):
            return guest.LinuxGuest(opts.docker, image)

        try:
            if kind == "tideglass":
                state = viewer.read(root, "session.json")
                state["limit"] = opts.steps
                save(root / "session.json", state)
                tide.run(root, clients=clients, world=world)
            elif kind == "team":
                team.run(root, clients=clients, guest=world, limit=opts.steps)
            else:
                solo.run(root, cfg, next(iter(clients.values())), opts.steps, world)
        finally:
            if (root / "status.json").exists() or (root / "session.json").exists():
                viewer.export(root, cfg)
        print("Replay", root / "Replay.html")


def init(root):
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    shutil.copyfile(Path(__file__).with_name("example.py"), root / "example.py")
    records = [
        {"name": n, "argv": ["python3", "-I", "-B", "./example.py"]}
        for n in ("North", "South")
    ]
    shutil.copyfile(Path(__file__).with_name("local.py"), root / "local.py")
    save(
        root / "local.json",
        {
            "protocol": wire.VERSION,
            "agents": [
                {
                    "name": "Local",
                    "argv": ["python3", "-I", "-B", "./local.py", "qwen3:8b"],
                }
            ],
        },
    )
    for k, label in ((1, "solo"), (2, "pair")):
        save(
            root / (label + ".json"), {"protocol": wire.VERSION, "agents": records[:k]}
        )
    print("Created example agents in", root)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    cmds = p.add_subparsers(dest="cmd", required=True)
    for name in (
        "init",
        "run",
        "resume",
        "watch",
        "export",
        "stop",
        "audit",
        "workspace",
    ):
        cmd = cmds.add_parser(name)
        if name in ("run", "resume"):
            cmd.add_argument("experiment", choices=MODES)
            cmd.add_argument("--agents", type=Path, required=True)
            cmd.add_argument(
                "--steps",
                type=int,
                required=True,
                help="Cumulative actions or team rounds",
            )
            cmd.add_argument("--from-pilot", type=Path)
            cmd.add_argument("--channel", choices=("next-round", "direct", "delayed"))
            cmd.add_argument("--seed")
            cmd.set_defaults(resume=name == "resume")
        if name in ("run", "resume", "watch", "audit"):
            cmd.add_argument("--docker", default="docker")
        cmd.add_argument("directory", type=Path)
    cmd = cmds.add_parser("build")
    cmd.add_argument("machine", choices=("c", "tideglass", "all"))
    cmd.add_argument("--docker", default="docker")
    cmd = cmds.add_parser("doctor")
    cmd.add_argument("--docker", default="docker")
    cmd.add_argument("--agents", type=Path)
    cmd.add_argument("--experiment", choices=MODES, default="loom")
    args = p.parse_args()
    prior = os.umask(0o077)
    try:
        dispatch(args)
    finally:
        os.umask(prior)


def dispatch(args):
    if args.cmd == "doctor":
        print("Python", sys.version.split()[0], "·", sys.platform)
        print("Docker", shutil.which(args.docker) or "not found (needed for C)")
        if args.agents:
            print("Participants", ", ".join(wire.load(args.agents, args.experiment)))
        if mode := image_kind(args.experiment):
            print("VM", guest.identify(args.docker, mode))
    elif args.cmd == "workspace":
        workspace.watch(args.directory.resolve())
    elif args.cmd == "init":
        init(args.directory)
    elif args.cmd == "build":
        for kind in ("c", "tideglass") if args.machine == "all" else (args.machine,):
            image = guest.build(args.docker, kind)
            guest.smoke(args.docker, image, kind)
            print("Verified", kind, image)
    elif args.cmd in ("run", "resume"):
        require(
            not args.channel or args.experiment == "tideglass",
            "Channel selection requires Tideglass",
        )
        launch(args)
    else:
        root = args.directory.resolve()
        cfg = viewer.read(root, "manifest.json")
        require(
            cfg["protocol"] == wire.VERSION and cfg["experiment"] in MODES,
            "Unknown run",
        )
        if args.cmd == "audit":
            audit.audit(root, cfg, args.docker)
        elif args.cmd == "stop":
            (root / "STOP").touch()
        elif args.cmd == "watch":
            if cfg["experiment"] == "tideglass":
                require(
                    guest.identify(args.docker, "tideglass") == cfg["image"],
                    "Mismatched play VM",
                )
            viewer.watch(
                root, cfg, lambda _: guest.LinuxGuest(args.docker, cfg["image"])
            )
        else:
            viewer.export(root, cfg)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        raise SystemExit(130) from None
    except EOFError:
        sys.exit("Rebirth stopped · VM connection closed unexpectedly")
    except (Refused, ValueError, OSError, KeyError, subprocess.SubprocessError) as exc:
        sys.exit("Rebirth stopped · " + str(exc))
