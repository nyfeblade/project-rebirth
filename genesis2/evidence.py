"""Exclusive local run files with linked records. Integrity is not authentication."""

from __future__ import annotations

from contextlib import nullcontext, suppress
import hashlib
import os
from pathlib import Path
import stat

from .isolation import Refused, require
from .transport import encode, decode

MAX_RECORD = 2 << 20
MAX_EVENTS = 65536
ZERO = "0" * 64


def digest(data: bytes):
    return hashlib.sha256(data).hexdigest()


def new_file(path: Path):
    return open(path, "xb", opener=lambda name, flags: os.open(name, flags, 0o600))


def opened(path: Path):
    """Do not read devices, FIFOs or directories as evidence."""
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    try:
        require(stat.S_ISREG(os.fstat(fd).st_mode), "expected regular evidence file")
        return os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise


def read_object(path: Path, limit: int = 65536):
    with opened(path) as f:
        data = f.read(limit + 1)
        require(len(data) <= limit, "file exceeds size limit")
        return decode(data)


def write_object(path: Path, obj: dict):
    data = encode(obj) + b"\n"
    with new_file(path) as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


class Writer:
    def __init__(self, path: Path):
        self.path = Path(path).absolute()
        self.file = new_file(self.path)
        try:
            self.stamp = self._stamp()
        except BaseException:
            self.file.close()
            raise
        self.size = 0
        self.previous = ZERO
        self.index = 0
        self.done = False

    def __enter__(self):
        return self

    def __exit__(self, kind, exc, tb):
        # Failure to write diagnostic evidence must not hide a primary
        # failure, especially an unconfirmed guest cleanup.
        with suppress(OSError, ValueError) if kind is not None else nullcontext():
            try:
                if not self.done:
                    self.put(dict(aborted=kind.__name__ if kind else "missing commit"))
            finally:
                self.file.close()

    def _stamp(self):
        info = os.fstat(self.file.fileno())
        return info.st_mtime_ns, info.st_ctime_ns

    def check_custody(self):
        try:
            current = self.path.lstat()
        except OSError:
            raise Refused("journal changed or unavailable") from None
        opened_file = os.fstat(self.file.fileno())
        require(
            stat.S_ISREG(current.st_mode)
            and os.path.samestat(current, opened_file)
            and opened_file.st_size == self.size
            and self.stamp == (opened_file.st_mtime_ns, opened_file.st_ctime_ns),
            "journal changed during run",
        )

    def put(self, event: dict):
        require(not self.done and self.index < MAX_EVENTS, "journal closed or at limit")
        self.check_custody()
        record = dict(seq=self.index, previous=self.previous, event=event)
        data = encode(record) + b"\n"
        require(len(data) <= MAX_RECORD, "oversized journal event")
        require(
            type(event) is dict and decode(data) == record,
            "journal event must round-trip exactly",
        )
        self.file.write(data)
        self.file.flush()
        self.stamp = self._stamp()
        self.size += len(data)
        self.previous = digest(data)
        self.index += 1

    def failure(self, **fields):
        """Preserve a prior error even when writing failure details fails."""
        with suppress(OSError, ValueError):
            self.put(dict(failed=True, **fields))

    def commit(self):
        self.put(dict(complete=True))
        os.fsync(self.file.fileno())
        self.check_custody()
        self.done = True
        return self.previous


class Reader:
    def __init__(self, file):
        self.file = file
        self.previous = ZERO
        self.index = 0

    def take(self):
        raw = self.file.readline(MAX_RECORD + 1)
        require(
            self.index < MAX_EVENTS and len(raw) <= MAX_RECORD and raw.endswith(b"\n"),
            "oversized or incomplete journal",
        )
        record = decode(raw)
        require(
            set(record) == {"event", "seq", "previous"}
            and type(record["event"]) is dict
            and type(record["seq"]) is int
            and record["seq"] == self.index
            and record["previous"] == self.previous
            and encode(record) + b"\n" == raw,
            "invalid journal record or broken chain",
        )
        self.index += 1
        self.previous = digest(raw)
        event = record["event"]
        require("aborted" not in event, "aborted run")
        return event

    def finish(self):
        require(
            encode(self.take()) == b'{"complete":true}' and not self.file.read(1),
            "missing commit or extra records",
        )
        return self.previous
