"""Trusted bootstrap sent as fixed argv to the isolated Python interpreter.

This file executes in the Linux container only. No client or task content is
interpolated into the source. The driver is never a host command dispatcher.
"""

import json
import os
from pathlib import Path
import resource
import signal
import socket
import sys

if __package__:
    from .bridge import invoke


def enforce(ok):
    if not ok:
        raise SystemExit(71)


def kernel():
    proc = Path("/proc/self")
    status = dict(
        line.split(":", 1) for line in (proc / "status").read_text().splitlines()
    )
    mount = {}
    for line in (proc / "mountinfo").read_text().splitlines():
        fields = line.split()
        mount[fields[4]] = set(fields[5].split(","))
    for path in (
        "/",
        "/sys",
        "/sys/fs/cgroup",
        "/etc/hostname",
        "/etc/resolv.conf",
        "/etc/hosts",
    ):
        enforce("ro" in mount[path])
    home = "/home/genesis"
    for path in ("/tmp", home):
        enforce(
            {"noexec", "nodev", "nosuid", "rw"} <= mount[path] and not os.listdir(path)
        )
    enforce(os.getcwd() == home and os.environ.get("HOME") == home)
    enforce(os.getpid() == 1 and not Path("/var/run/docker.sock").exists())
    for key in ("CapInh", "CapPrm", "CapEff", "CapBnd", "CapAmb"):
        enforce(int(status[key], 16) == 0)

    def size(name):
        st = os.statvfs(name)
        return st.f_blocks * st.f_frsize

    def cg(name):
        return (Path("/sys/fs/cgroup") / name).read_text().strip()

    return dict(
        capabilities=int(status["CapEff"], 16),
        uid=os.getuid(),
        gid=os.getgid(),
        groups=os.getgroups(),
        no_new_privs=int(status["NoNewPrivs"]),
        seccomp=int(status["Seccomp"]),
        interfaces=sorted(name for _, name in socket.if_nameindex()),
        root="ro",
        tmp=size("/tmp"),
        home=size(home),
        memory=int(cg("memory.max")),
        swap=int(cg("memory.swap.max")),
        cpu=list(map(int, cg("cpu.max").split())),
        pids=int(cg("pids.max")),
        nofile=list(resource.getrlimit(resource.RLIMIT_NOFILE)),
        core=list(resource.getrlimit(resource.RLIMIT_CORE)),
        env=sorted(os.environ),
    )


def send_frame(message):
    data = json.dumps(
        message, ensure_ascii=True, allow_nan=False, separators=(",", ":")
    )
    enforce(len(data) <= 1048576)
    sys.stdout.write(data + "\n")
    sys.stdout.flush()


def get_frame():
    raw = sys.stdin.buffer.readline(1048578)
    enforce(len(raw) <= 1048577 and raw.endswith(b"\n"))
    obj = json.loads(raw)
    enforce(type(obj) is dict)
    return obj


def client_main(request):
    if request == {"op": "probe"}:
        send_frame({"kind": "probed"})
    else:
        invoke(request, send_frame, get_frame)


if __name__ == "__main__":
    signal.signal(signal.SIGALRM, lambda *_: os._exit(72))
    signal.alarm(30)
    send_frame(dict(kind="ready", kernel=kernel()))
    opening = get_frame()
    enforce(
        opening.get("op") == "authorize"
        and type(opening.get("ttl")) is int
        and 1 <= opening["ttl"] <= 900
    )
    signal.alarm(opening["ttl"])
    client_main(get_frame())
