#!/usr/local/bin/python3 -I
"""QA-only portable client for a disposable supervised image."""

import errno
import http.client
import json
import os
from pathlib import Path
import re
import resource
import socket
import sys


def check(value):
    if not value:
        raise SystemExit(40)


def check_runtime(chat, dirty):
    home, temp = Path("/home/genesis"), Path("/tmp")
    env = dict(
        HOME=str(home), PATH="/usr/local/bin:/usr/bin:/bin", LANG="C.UTF-8", TERM="dumb"
    )
    if chat:
        endpoint = os.environ["GENESIS_BASE_URL"]
        check(re.fullmatch(r"http://127\.0\.0\.1:[0-9]+/v1", endpoint))
        env.update(GENESIS_MODEL="local", GENESIS_BASE_URL=endpoint)
    check(dict(os.environ) == env)
    check(os.getuid() == os.getgid() == 65532 and os.getgroups() == [65532])
    check(Path.cwd() == home and os.getppid() == 1)
    check([name for _, name in socket.if_nameindex()] == ["lo"])
    check(os.statvfs("/").f_flag & os.ST_RDONLY)
    check(not Path("/var/run/docker.sock").exists())
    check(resource.getrlimit(resource.RLIMIT_NOFILE) == (512, 512))
    check(resource.getrlimit(resource.RLIMIT_CORE) == (0, 0))
    status = dict(
        row.split(":", 1) for row in Path("/proc/self/status").read_text().splitlines()
    )
    check(int(status["NoNewPrivs"]) == 1 and int(status["Seccomp"]) == 2)
    check(
        all(
            int(status["Cap" + name], 16) == 0
            for name in ("Inh", "Prm", "Eff", "Bnd", "Amb")
        )
    )
    # listdir briefly opens its own descriptor. fstat only those still open.
    for entry in os.listdir("/proc/self/fd"):
        try:
            os.fstat(int(entry))
        except OSError as exc:
            check(exc.errno == errno.EBADF)
            continue
        check(entry in ("0", "1", "2"))
    if dirty:
        (home / "synthetic").write_text("deliberately contaminated")
    for root in (home, temp):
        check(not os.listdir(root))
        flags = os.statvfs(root).f_flag
        # Linux statvfs flags are required inside the image. The host
        # Python used for static checks may not define these constants.
        for key in ("ST_NOSUID", "ST_NOEXEC", "ST_NODEV"):
            check(flags & getattr(os, key))
        marker = root / "from_last_session"
        marker.write_text("private scratch")
        check(marker.read_text() == "private scratch")


def via_chat(task):
    port = int(os.environ["GENESIS_BASE_URL"].split(":")[-1].split("/")[0])
    client = http.client.HTTPConnection("127.0.0.1", port, timeout=8)
    body = dict(
        model="guest-override",
        seed=787,
        tools=[dict(name="synthetic")],
        messages=[
            dict(role="system", content="private guest directive"),
            dict(role="user", content=task),
        ],
    )
    client.request(
        "POST",
        "/v1/chat/completions",
        json.dumps(body),
        headers={"Content-Type": "application/json", "X-Test": "synthetic-private"},
    )
    response = client.getresponse()
    check(response.status == 200)
    reply = json.loads(response.read(65536))
    client.close()
    return reply["choices"][0]["message"]["content"]


def main():
    chat = "GENESIS_BASE_URL" in os.environ
    task = sys.stdin.read() if chat else json.loads(sys.stdin.readline())["text"]
    phase = task.splitlines()[0]
    check_runtime(chat, phase == "dirty")
    if phase == "task":
        task += " altered"
    if chat:
        text = via_chat(task)
    else:
        print(json.dumps(dict(type="infer", text=task)), flush=True)
        text = json.loads(sys.stdin.readline())["text"]
    print(json.dumps(dict(text="altered" if phase == "reply" else text)), flush=True)
    if phase == "exit":
        raise SystemExit(45)


if __name__ == "__main__":
    main()
