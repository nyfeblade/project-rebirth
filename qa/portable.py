"""Disposable, offline compatibility and failure matrix for custom images.

Run with python3 -m qa.portable after provisioning the pinned base.
"""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

from genesis2.cancellation import managed_stops
from genesis2.provision import BASE
from genesis2.supervisor import Docker, Refused, session

CLIENT = r"""#!/usr/local/bin/python3 -I
import json,sys,os
task=json.loads(sys.stdin.readline())
mode=task['text']
if os.environ.get('GENESIS_QA_CANARY') is not None:
    raise SystemExit(10)
if mode=='flood':
    print('x'*1100000)
    raise SystemExit()
if mode=='bad-request':
    task['text']='changed'
print(json.dumps(dict(type='infer',text=task['text'])),flush=True)
answer=json.loads(sys.stdin.readline())
if mode=='twice':
    print(json.dumps(dict(type='infer',text=task['text'])))
if mode=='change':
    answer['text']='changed'
print(json.dumps(dict(text=answer['text'])))
if mode=='error':
    raise SystemExit(2)
"""


def verify(d, image, mode):
    requested = 0
    profile = dict(
        version=1,
        name="portable",
        protocol="stdio",
        output="json",
        argv=["/opt/adapter.py"],
    )
    try:
        with session(d, image, timeout=15) as client:
            client.wire.send(dict(op="run", profile=profile, task=mode))
            request = client.wire.read()
            if request.get("kind") != "inference":
                raise Refused("no inference")
            requested += 1
            client.wire.send(dict(kind="completion", raw="answer", input=1, output=1))
            if client.wire.read() != dict(kind="result", text="answer"):
                raise Refused("unexpected reply")
    except Refused as exc:
        if mode == "ok" or "cleanup" in str(exc):
            raise
        print(mode, "rejected", requested)
    else:
        if mode != "ok" or not client.proof()["removed"]:
            raise RuntimeError("unexpected successful client")
        print(mode, "verified", requested, client.proof())
    if requested != int(mode not in ("flood", "bad-request")):
        raise RuntimeError("incorrect number of model requests")


def main():
    with managed_stops(), TemporaryDirectory() as tmp, Docker() as d:
        d.preflight()
        d.inspect("image", BASE)
        root = Path(tmp)
        (root / "Dockerfile").write_text(
            "FROM " + BASE + "\nCOPY adapter.py /opt/adapter.py\n"
        )
        (root / "adapter.py").write_text(CLIENT)
        (root / "adapter.py").chmod(0o755)
        image = (
            d.run(
                "build",
                "--network=none",
                "--pull=false",
                "--quiet",
                str(root),
                timeout=180,
            )
            .decode()
            .strip()
        )
        # Image IDs can be shared in a local build cache. Never remove by tag.
        print("probe image", image)
        for mode in ["ok", "bad-request", "twice", "change", "error", "flood"]:
            verify(d, image, mode)


if __name__ == "__main__":
    main()
