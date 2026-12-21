"""Local Docker client transport with finite, deadline-bound stdio."""

from __future__ import annotations

from contextlib import ExitStack
import json
import math
import os
from pathlib import Path
import selectors
import signal
import stat
import subprocess
from tempfile import TemporaryDirectory
import time

from .isolation import Refused, require

FRAME = 1 << 20
SEND_BYTES = 4 * FRAME
SAFE_PATH = "/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin"


def _unique(pairs):
    record = dict(pairs)
    require(len(record) == len(pairs), "duplicate JSON key")
    return record


def _number(s):
    value = float(s)
    require(math.isfinite(value), "nonfinite number")
    return value


def check_text(value: str):
    try:
        value.encode("utf-8")
    except UnicodeError:
        raise Refused("expected valid UTF-8 text") from None


def decode(data: bytes) -> dict:
    try:
        item = json.loads(
            data.decode("utf-8"),
            object_pairs_hook=_unique,
            parse_constant=_number,
            parse_float=_number,
        )
    except (ValueError, OverflowError, RecursionError):
        raise Refused("invalid wire JSON") from None
    require(type(item) is dict, "wire frame must be an object")

    def check_depth(obj, depth):
        require(depth <= 64, "wire frame nesting exceeds 64")
        if type(obj) is dict:
            for key, v in obj.items():
                check_text(key)
                check_depth(v, depth + 1)
        elif type(obj) is list:
            for v in obj:
                check_depth(v, depth + 1)

        elif type(obj) is str:
            check_text(obj)

    check_depth(item, 0)
    return item


def encode(item: dict) -> bytes:
    require(type(item) is dict, "wire frame must be an object")
    try:
        return json.dumps(
            item, allow_nan=False, separators=(",", ":"), sort_keys=True
        ).encode("ascii")
    except (ValueError, RecursionError, TypeError):
        raise Refused("cannot encode wire JSON") from None


class Channel:
    """Read and write together. A stuck client cannot trap the parent in write()."""

    def __init__(
        self,
        argv: list[str],
        *,
        env: dict[str, str],
        timeout: float,
        limit: int = 4 * FRAME,
        frames: int = 32,
    ):
        require(
            type(timeout) in (int, float) and 0 < timeout <= 900,
            "invalid local client deadline",
        )
        require(
            type(limit) is int
            and 0 < limit <= 4 * FRAME
            and type(frames) is int
            and 0 < frames <= 32,
            "invalid local client limits",
        )
        self.send_bytes = SEND_BYTES
        self.send_frames = frames
        self.deadline = time.monotonic() + timeout
        self.limit = limit
        self.frames = frames
        self.incoming = bytearray()
        self.errors = 0
        self.unread = {"out", "err"}
        require(
            signal.getsignal(signal.SIGCHLD) == signal.SIG_DFL,
            "local transport requires default SIGCHLD handling",
        )
        self.poller = selectors.DefaultSelector()
        try:
            self.process = subprocess.Popen(
                argv,
                env=env,
                cwd="/",
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                start_new_session=True,
                bufsize=0,
                close_fds=True,
            )
        except BaseException:
            self.poller.close()
            raise
        try:
            for stream, tag in [
                (self.process.stdout, "out"),
                (self.process.stderr, "err"),
            ]:
                assert stream is not None
                os.set_blocking(stream.fileno(), False)
                self.poller.register(stream, selectors.EVENT_READ, tag)
            assert self.process.stdin is not None
            os.set_blocking(self.process.stdin.fileno(), False)
        except BaseException:
            self.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        with ExitStack() as cleanup:
            for stream in (
                self.process.stdin,
                self.process.stdout,
                self.process.stderr,
            ):
                if stream is not None:
                    cleanup.callback(stream.close)
            cleanup.callback(self._reap)
            cleanup.callback(self.poller.close)
            # This channel is the only waiter. Polling first would reap a
            # dead leader and lose the group anchor while pipes remain open.
            # A successful collect already waited and its PID may be reused.
            if self.process.returncode is None:
                try:
                    os.killpg(self.process.pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    # Darwin may report EPERM for a zombie-only group.
                    # Still require the leader to exit and be collected.
                    pass

    def _reap(self):
        try:
            self.process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            raise Refused("failed to reap local transport process") from None

    def remaining(self):
        left = self.deadline - time.monotonic()
        require(left > 0, "client deadline expired")
        return left

    def _pump(self):
        ready = self.poller.select(self.remaining())
        require(ready, "client deadline expired")
        writable = False
        for key, _ in ready:
            if key.data == "in":
                writable = True
                continue
            try:
                buf = os.read(key.fd, 65536)
            except BlockingIOError:
                continue
            if not buf:
                self.poller.unregister(key.fd)
                self.unread.remove(key.data)
                continue
            self.limit -= len(buf)
            require(self.limit >= 0, "client exceeded receive limit")
            if key.data == "out":
                self.incoming.extend(buf)
            else:
                # Never forward untrusted diagnostics, paths or secrets.
                self.errors += len(buf)
        return writable

    def _write(self, data):
        require(type(data) is bytes, "expected raw bytes")
        stream = self.process.stdin
        assert stream is not None
        self.remaining()
        if not data:
            return
        require(len(data) <= self.send_bytes, "client exceeded send limit")
        self.send_bytes -= len(data)
        self.poller.register(stream, selectors.EVENT_WRITE, "in")
        try:
            pending = memoryview(data)
            while pending:
                if not self._pump():
                    continue
                try:
                    count = os.write(stream.fileno(), pending[:65536])
                except BlockingIOError:
                    continue
                except BrokenPipeError:
                    raise Refused("client closed input") from None
                require(count > 0, "stalled write")
                pending = pending[count:]
        finally:
            self.poller.unregister(stream)

    def send(self, record: dict):
        data = encode(record)
        require(len(data) <= FRAME, "oversized outgoing frame")
        require(self.send_frames > 0, "outgoing frame budget exceeded")
        self.send_frames -= 1
        require(decode(data) == record, "outgoing frame must round-trip exactly")
        self._write(data + b"\n")

    def read(self) -> dict:
        self.remaining()
        self.frames -= 1
        require(self.frames >= 0, "wire frame budget exceeded")
        while True:
            index = self.incoming.find(b"\n")
            if index >= 0:
                require(index <= FRAME, "oversized client frame")
                data = bytes(self.incoming[:index])
                del self.incoming[: index + 1]
                return decode(data)
            require(len(self.incoming) <= FRAME, "oversized client frame")
            require("out" in self.unread, "client closed before complete frame")
            self._pump()

    def collect(self, data: bytes = b"") -> bytes:
        self._write(data)
        assert self.process.stdin is not None
        self.process.stdin.close()
        while self.unread:
            self._pump()
        try:
            code = self.process.wait(timeout=self.remaining())
        except subprocess.TimeoutExpired:
            raise Refused("client deadline expired") from None
        require(code == 0, f"local subprocess failed (exit {code})")
        return bytes(self.incoming)

    def finish(self):
        require(not self.collect() and not self.errors, "unexpected trailing output")


def local_socket(location=None):
    candidates = (
        [Path(location)]
        if location is not None
        else [
            Path.home() / ".orbstack/run/docker.sock",
            Path.home() / ".docker/run/docker.sock",
            Path("/var/run/docker.sock"),
        ]
    )
    for path in candidates:
        if not path.is_absolute():
            continue
        try:
            info = path.stat()
        except OSError:
            continue
        if stat.S_ISSOCK(info.st_mode) and info.st_uid in (0, os.getuid()):
            return str(path)
    raise Refused(
        "no local Docker socket; start OrbStack or specify a local socket path"
    )


class Docker:
    """Only explicit local Unix sockets. No inherited Docker configuration."""

    def __init__(self, location=None):
        self.socket = local_socket(location)
        self.executable = next(
            (
                str(p)
                for p in (
                    Path("/usr/local/bin/docker"),
                    Path("/opt/homebrew/bin/docker"),
                    Path("/usr/bin/docker"),
                )
                if p.is_file() and os.access(p, os.X_OK)
            ),
            None,
        )
        require(self.executable, "Docker CLI is required for supervised mode")
        self.config = TemporaryDirectory(prefix="genesis-client-")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.config.cleanup()

    def command(self, *args: str):
        assert self.executable is not None
        return (
            [
                self.executable,
                "--config",
                self.config.name,
                "--host",
                "unix://" + self.socket,
                *args,
            ],
            dict(PATH=SAFE_PATH, HOME=self.config.name, LANG="C"),
        )

    def open(self, *args: str, timeout=15, limit=4 * FRAME, frames=32):
        argv, env = self.command(*args)
        return Channel(argv, env=env, timeout=timeout, limit=limit, frames=frames)

    def run(self, *args: str, data=b"", timeout=15, limit=4 * FRAME):
        with self.open(*args, timeout=timeout, limit=limit) as c:
            return c.collect(data)

    def inspect(self, kind: str, ident: str):
        return decode(
            self.run("inspect", "--type", kind, "--format", "{{json .}}", ident)
        )

    def preflight(self):
        obj = decode(self.run("info", "--format", "{{json .}}"))
        required = dict(
            Architecture="aarch64",
            OSType="linux",
            CgroupVersion="2",
            CpuCfsQuota=True,
            CpuCfsPeriod=True,
            MemoryLimit=True,
            SwapLimit=True,
            PidsLimit=True,
            DefaultRuntime="runc",
        )
        for k, v in required.items():
            require(
                type(obj.get(k)) is type(v) and obj[k] == v,
                "unsupported Docker engine setting " + k,
            )
        opts = obj.get("SecurityOptions")
        require(
            type(opts) is list
            and "name=seccomp,profile=builtin" in opts
            and "name=cgroupns" in opts,
            "Docker engine needs built-in seccomp and cgroup namespaces",
        )
        return dict(**required, SecurityOptions=opts)
