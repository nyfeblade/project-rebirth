"""C runs use an AArch64 guest in a networkless, unprivileged QEMU container."""

import os
import re
import secrets
import shutil
import subprocess
import tempfile
from pathlib import Path

from genesis2.isolation import require
from genesis2.tide import World

BASE = Path(__file__).resolve().parents[1]


def docker_binary(path):
    exe = shutil.which(path)
    require(exe, "Docker executable unavailable")
    return str(Path(exe).absolute())


def build(docker, mode):
    require(mode in ("c", "tideglass"), "Unexpected machine type")
    docker = docker_binary(docker)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
        # Send just the machine definition to the builder, never the project or experiment.
        shutil.copyfile(BASE / "vm/Dockerfile", path / "Dockerfile")
        subprocess.run(
            [
                docker,
                "build",
                "--platform",
                "linux/arm64",
                "-t",
                "genesis-c-base:local",
                tmp,
            ],
            check=True,
        )
        tag = "rebirth-" + mode + ":local"
        subprocess.run(
            ["bash", "vm/build.sh", tmp, docker, "--" + mode],
            check=True,
            cwd=BASE,
            env={
                **os.environ,
                "REBIRTH_BACKEND": "qemu",
                "DOCKER_DEFAULT_PLATFORM": "linux/arm64",
            },
        )
        shutil.copyfile(BASE / "vm/Qemu.Dockerfile", path / "Dockerfile")
        subprocess.run([docker, "build", "-t", tag, tmp], check=True)
        return identify(docker, mode)


def identify(docker, mode):
    value = subprocess.check_output(
        [
            docker_binary(docker),
            "image",
            "inspect",
            "--format",
            "{{.Id}}",
            "rebirth-" + mode + ":local",
        ],
        text=True,
    ).strip()
    require(re.fullmatch("sha256:[a-f0-9]{64}", value), "No matching guest image")
    return value


class LinuxGuest(World):
    def __init__(self, docker, image):
        self.docker = docker_binary(docker)
        require(re.fullmatch("sha256:[a-f0-9]{64}", image), "Expected local image ID")
        self.name = "rebirth-" + secrets.token_hex(10)
        self.p = subprocess.Popen(
            [
                self.docker,
                "run",
                "--rm",
                "-i",
                "--name",
                self.name,
                "--pull",
                "never",
                "--network",
                "none",
                "--read-only",
                "--cap-drop",
                "ALL",
                "--security-opt",
                "no-new-privileges",
                "--pids-limit",
                "32",
                "--cpus",
                "1",
                "--memory",
                "1600m",
                "--tmpfs",
                "/tmp:rw,noexec,nosuid,nodev,size=16m",
                image,
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            bufsize=0,
        )
        try:
            os.set_blocking(self.p.stdin.fileno(), False)
            require(
                self.read(8) == b"RAWGEN01", "QEMU did not return the machine signature"
            )
        except BaseException:
            self.close()
            raise

    def close(self):
        try:
            subprocess.run(
                [self.docker, "rm", "-f", self.name],
                check=False,
                timeout=15,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        finally:
            super().close()


def smoke(docker, image, mode):
    with LinuxGuest(docker, image) as vm:
        pre = "int run(const int *a,int n,int *o,unsigned char *m,const unsigned char *p,int c)"
        if mode == "tideglass":
            err, _ = vm.build(pre + "{o[0]=++m[0];return 4000;}")
            require(not err, err)
            require(
                [vm.frame(i, 1)[0] for i in range(2)] == [1, 2],
                "Frame persistence failed",
            )
            vm.reset()
            require(vm.frame(0, 1)[0] == 1, "Frame reset failed")
        else:
            src = pre + "{o[0]=++m[0]+c;return 1;}"
            err, binary = vm.compile(src)
            require(not err, err)
            fault, out, memory = vm.run([])
            require(not fault and out == [1], "C startup failed")
            vm.append(memory, src, binary)
            require(vm.run([1])[:2] == ("", [3]), "C archive failed")
