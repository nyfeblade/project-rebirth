"""Container ownership, lifecycle and policy verification."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
from pathlib import Path
import secrets

from .cancellation import ownership_transition
from .isolation import (
    OWNER,
    Refused,
    check_created,
    check_session,
    check_image,
    container_id,
    create_args,
    image_id,
    require,
    token,
)
from .transport import Channel, Docker, encode


def driver_source():
    from .mcp import tool

    relay = "\n".join(
        Path(__file__).with_name(name).read_text(encoding="utf-8")
        for name in ("mcp.py", "relay.py")
    )
    prefix = f"MCP_SOURCE={relay!r}\nTOOL_SCHEMA={tool()['inputSchema']!r}\n"
    return prefix + "\n".join(
        Path(__file__).with_name(name).read_text(encoding="utf-8")
        for name in (
            "profiles.py",
            "toolwire.py",
            "codexwire.py",
            "openwire.py",
            "portable.py",
            "bridge.py",
            "guest.py",
        )
    )


def expected():
    return dict(
        kind="ready",
        kernel=dict(
            capabilities=0,
            uid=65532,
            gid=65532,
            groups=[65532],
            no_new_privs=1,
            seccomp=2,
            interfaces=["lo"],
            root="ro",
            tmp=64 << 20,
            home=16 << 20,
            memory=768 << 20,
            swap=0,
            cpu=[100000, 100000],
            pids=80,
            nofile=[512, 512],
            core=[0, 0],
            env=["HOME", "HOSTNAME", "LANG", "PATH"],
        ),
    )


@dataclass
class Client:
    wire: Channel
    ready: dict
    image: str
    driver_sha256: str
    removed: bool = False
    exited_cleanly: bool = False

    def proof(self):
        require(
            self.removed and self.exited_cleanly,
            "successful session and cleanup required",
        )
        return dict(
            policy="local-container-1",
            image=self.image,
            driver_sha256=self.driver_sha256,
            runtime=self.ready["kernel"],
            removed=True,
        )


def owned(d: Docker, owner: str):
    data = d.run("ps", "-aq", "--no-trunc", "--filter", f"label={OWNER}={token(owner)}")
    ids = [container_id(line) for line in data.decode("ascii").splitlines()]
    require(len(ids) <= 1, "ambiguous container ownership")
    return ids


def cleanup(d: Docker, owner: str, cid=None):
    ids = owned(d, owner)
    if not ids:
        if cid is not None:
            raise Refused("lost ownership of created container")
        return
    current = ids[0]
    require(cid is None or cid == current, "unexpected container ID")
    info = d.inspect("container", current)
    require(
        info.get("Id") == current
        and info.get("Name") == "/genesis-" + owner
        and info.get("Config", {}).get("Labels") == {OWNER: owner},
        "refusing to remove unowned container",
    )
    require(
        d.run("rm", "-f", current).decode("ascii").strip() == current,
        "unexpected container removal response",
    )
    require(not owned(d, owner), "container still present")


@contextmanager
def session(d: Docker, image: str, *, timeout: int = 120):
    """Authorize the client only after pre-start and runtime policy checks."""
    image_id(image)
    require(type(timeout) is int and 1 <= timeout <= 900, "invalid session lifetime")
    d.preflight()
    check_image(d.inspect("image", image), image)
    owner = secrets.token_hex(16)
    script = driver_source()
    cid = None
    client = None
    try:
        with ownership_transition():
            cid = container_id(
                d.run(*create_args(image, owner, script)).decode("ascii").strip()
            )
        obj = d.inspect("container", cid)
        check_created(obj, cid, image, owner, script)
        require(obj.get("Name") == "/genesis-" + owner, "container name mismatch")
        with d.open("start", "-ia", cid, timeout=timeout) as wire:
            try:
                ready = wire.read()
            except Refused:
                raise Refused(
                    "guest bootstrap failed before authorization. Check startup deadlines, mount layout and kernel policy in docs/v2/operations.md"
                ) from None
            require(
                encode(ready) == encode(expected()), "guest runtime verification failed"
            )
            check_session(
                d.inspect("container", cid), cid, image, owner, script, running=True
            )
            wire.send(dict(op="authorize", ttl=timeout))
            client = Client(
                wire, ready, image, hashlib.sha256(script.encode()).hexdigest()
            )
            yield client
            wire.finish()
        check_session(
            d.inspect("container", cid), cid, image, owner, script, running=False
        )
        client.exited_cleanly = True
    finally:
        try:
            with ownership_transition():
                cleanup(d, owner, cid)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise Refused(f"cleanup unconfirmed for session {owner}") from exc
        if client is not None:
            client.removed = True


def probe(d: Docker, image: str):
    with session(d, image, timeout=20) as client:
        client.wire.send(dict(op="probe"))
        require(client.wire.read() == {"kind": "probed"}, "client probe failed")
    return client.proof()


def recover(docker, image, owner):
    """Explicit operator recovery. Never force removal or clean by prefix."""
    token(owner)
    image_id(image)
    docker.preflight()
    ids = owned(docker, owner)
    require(len(ids) == 1, "expected exactly one guest with this session marker")
    cid = ids[0]
    info = docker.inspect("container", cid)
    require(info.get("Name") == "/genesis-" + owner, "wrong guest name")
    state = info.get("State")
    require(
        type(state) is dict and state.get("Status") in ("created", "exited"),
        "cleanup requires a stopped guest",
    )
    check_created(
        info, cid, image, owner, driver_source(), stopped_status=state["Status"]
    )
    with ownership_transition():
        require(
            docker.run("rm", cid).decode("ascii").strip() == cid,
            "removal not confirmed",
        )
        require(not owned(docker, owner), "guest still present")
    return cid
