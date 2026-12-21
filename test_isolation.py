"""Compile Docker policy from constants and refuse weakened effective controls."""

import copy
import json
import unittest
from pathlib import Path

from genesis2 import isolation as iso

SAMPLE = json.loads((Path(__file__).parent / "tests/fixtures/created.json").read_text())
LABEL = SAMPLE["Config"]["Labels"]["io.genesis.owner"]
IMAGE = SAMPLE["Image"]
ID = SAMPLE["Id"]
SCRIPT = SAMPLE["Args"][-1]


def check(obj):
    iso.check_created(obj, ID, IMAGE, LABEL, SCRIPT)


class PolicyTests(unittest.TestCase):
    def test_genuine_inspect_and_static_launch(self):
        check(SAMPLE)
        cmd = iso.create_args(IMAGE, LABEL, SCRIPT)
        self.assertEqual(cmd[0], "create")
        self.assertIn("--pull=never", cmd)
        self.assertIn("--network=none", cmd)
        self.assertIn("--read-only", cmd)
        self.assertEqual(cmd[-5:], [IMAGE, "-I", "-u", "-c", SCRIPT])
        for key in ("--privileged", "--volume", "--mount", "--rm", "--device"):
            self.assertNotIn(key, cmd)

    def test_image_controls(self):
        image = dict(Id=IMAGE, Architecture="arm64", Os="linux", Config={})
        iso.check_image(image, IMAGE)
        for change in [
            dict(Architecture="amd64"),
            dict(Os="windows"),
            dict(Id="sha256:" + "c" * 64),
            dict(Config={"Volumes": {"/world": {}}}),
            dict(Config={"Env": ["DOCKER_HOST=unix:///sock"]}),
            dict(Config={"Labels": {"io.genesis.owner": "unknown"}}),
            dict(Config={"OnBuild": ["RUN something"]}),
        ]:
            with self.subTest(change=change), self.assertRaises(iso.Refused):
                iso.check_image(image | change, IMAGE)

    def test_optional_metadata(self):
        image = dict(Id=IMAGE, Architecture="arm64", Os="linux")
        for field in ("Volumes", "Labels", "ExposedPorts", "OnBuild"):
            empty = [] if field == "OnBuild" else {}
            for value in (None, empty):
                iso.check_image(image | dict(Config={field: value}), IMAGE)
            for value in (False, 0, "", {} if empty == [] else []):
                with (
                    self.subTest(field=field, value=value),
                    self.assertRaises(iso.Refused),
                ):
                    iso.check_image(image | dict(Config={field: value}), IMAGE)

    def test_argument_identity(self):
        for image, label in [
            (IMAGE, "name"),
            ("foo:latest", LABEL),
            ("--help", LABEL),
            (IMAGE + "\n", LABEL),
            (IMAGE, LABEL + "\0"),
            (IMAGE, 123),
        ]:
            with self.subTest(image=image, label=label), self.assertRaises(iso.Refused):
                iso.create_args(image, label, SCRIPT)

    def test_mutated_controls(self):
        for changes in (
            {
                "Id": "1" * 64,
                "Image": "wrong",
                "Path": "/bin/sh",
                "Args": ["-c", "bad"],
                "Platform": "windows",
                "State": {"Status": "running"},
                "Mounts": [{"Source": "/host"}],
                "NetworkSettings": {"Networks": {"bridge": {}}},
            },
            {
                "Config." + k: v
                for k, v in dict(
                    Hostname="macbook",
                    User="0:0",
                    Tty=True,
                    OpenStdin=False,
                    Env=SAMPLE["Config"]["Env"] + ["HTTPS_PROXY=value"],
                    Cmd=["/bin/sh"],
                    Entrypoint=["/bin/sh"],
                    Volumes={"/a": {}},
                    Labels={"io.genesis.owner": "other"},
                    WorkingDir="/",
                    Healthcheck={"Test": ["CMD", "shell"]},
                ).items()
            },
            {
                "HostConfig." + k: v
                for k, v in dict(
                    NetworkMode="host",
                    Privileged=True,
                    ReadonlyRootfs=False,
                    Runtime="unknown",
                    IpcMode="host",
                    CgroupnsMode="host",
                    PidMode="host",
                    UsernsMode="host",
                    UTSMode="host",
                    GroupAdd=["0"],
                    Binds=["/a:/a"],
                    VolumesFrom=["host"],
                    Devices=["a"],
                    DeviceRequests=["gpu"],
                    DeviceCgroupRules=["any"],
                    CapDrop=[],
                    CapAdd=["SYS_ADMIN"],
                    SecurityOpt=["seccomp=unconfined"],
                    ExtraHosts=["host"],
                    Dns=["1.1.1.1"],
                    Links=["another"],
                    PortBindings={"1": []},
                    PublishAllPorts=True,
                    Memory=0,
                    MemorySwap=-1,
                    PidsLimit=-1,
                    NanoCpus=0,
                    Tmpfs={},
                    Ulimits=[],
                    AutoRemove=True,
                    RestartPolicy={"Name": "always"},
                    MaskedPaths=[],
                    ReadonlyPaths=[],
                    LogConfig={"Type": "json-file"},
                ).items()
            },
        ):
            for key, bad in changes.items():
                with self.subTest(field=key):
                    obj = copy.deepcopy(SAMPLE)
                    target = obj
                    parts = key.split(".")
                    for part in parts[:-1]:
                        target = target[part]
                    target[parts[-1]] = bad
                    with self.assertRaises(iso.Refused):
                        check(obj)

    def test_malformed(self):
        for obj in [
            None,
            {},
            [],
            SAMPLE | {"Config": []},
            SAMPLE | {"HostConfig": None},
            SAMPLE | {"HostConfig": SAMPLE["HostConfig"] | {"Privileged": 0}},
        ]:
            with self.assertRaises(iso.Refused):
                check(obj)

    def test_effective_env(self):
        for env in [
            ["HOME=/home/genesis"],
            SAMPLE["Config"]["Env"] + ["LANG=C.UTF-8"],
            SAMPLE["Config"]["Env"] + ["GPG_KEY=exposed"],
        ]:
            with self.assertRaises(iso.Refused):
                check(SAMPLE | {"Config": SAMPLE["Config"] | {"Env": env}})
