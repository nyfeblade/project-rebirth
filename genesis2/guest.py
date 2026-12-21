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


def check_mounts(text):
    """Deny unexpected mount points, including mounts the daemon did not declare."""
    restricted = {"nosuid", "nodev", "noexec"}
    disk = {"btrfs", "ext4", "xfs", "tmpfs", "overlay"}
    required = {
        "/": (disk, {"ro"}),
        "/proc": ({"proc"}, restricted | {"rw"}),
        "/dev": ({"tmpfs"}, {"rw", "nosuid"}),
        "/dev/pts": ({"devpts"}, {"rw", "nosuid", "noexec"}),
        "/dev/mqueue": ({"mqueue"}, restricted | {"rw"}),
        "/sys": ({"sysfs"}, restricted | {"ro"}),
        "/sys/fs/cgroup": ({"cgroup2"}, restricted | {"ro"}),
    }
    for name in ("bus", "fs", "irq", "sys", "sysrq-trigger"):
        required["/proc/" + name] = ({"proc"}, restricted | {"ro"})
    for name in ("resolv.conf", "hostname", "hosts"):
        required["/etc/" + name] = (disk, {"ro"})
    for path in ("/tmp", "/home/genesis"):
        required[path] = ({"tmpfs"}, restricted | {"rw"})
    # Device masks are bind mounts of /dev/null. Absent kernel features
    # may have no corresponding mount. Directory masks are read only.
    optional = {
        "/proc/" + name: ({"tmpfs"}, {"rw", "nosuid"})
        for name in (
            "interrupts",
            "kcore",
            "keys",
            "latency_stats",
            "sched_debug",
            "timer_list",
            "timer_stats",
        )
    }
    for path in (
        "/proc/acpi",
        "/proc/asound",
        "/proc/scsi",
        "/sys/firmware",
        "/sys/devices/virtual/powercap",
    ):
        optional[path] = ({"tmpfs"}, {"ro"})
    allowed = required | optional
    seen = set()
    for line in text.splitlines():
        left, sep, right = line.partition(" - ")
        fields = left.split()
        tail = right.split()
        enforce(sep and len(fields) >= 6 and len(tail) >= 3)
        path = fields[4]
        enforce(path in allowed and path not in seen)
        seen.add(path)
        types, expected_flags = allowed[path]
        actual = set(fields[5].split(","))
        enforce(tail[0] in types and expected_flags <= actual)
        enforce(len(actual & {"ro", "rw"}) == 1)
        for flag in ("suid", "dev", "exec"):
            enforce(not {flag, "no" + flag} <= actual)
    enforce(set(required) <= seen)


def kernel():
    proc = Path("/proc/self")
    status = dict(
        line.split(":", 1) for line in (proc / "status").read_text().splitlines()
    )
    check_mounts((proc / "mountinfo").read_text())
    home = "/home/genesis"
    for path in ("/tmp", home, "/dev/mqueue"):
        enforce(not os.listdir(path))
    enforce(not os.access("/dev", os.W_OK))
    enforce(socket.gethostname() == "genesis")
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
