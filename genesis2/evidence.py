"""Exclusive local run files with linked records. Integrity is not authentication."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import stat

from .isolation import require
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
        self.file = new_file(path)
        self.previous = ZERO
        self.index = 0
        self.done = False

    def __enter__(self):
        return self

    def __exit__(self, kind, exc, tb):
        try:
            if not self.done:
                self.put(dict(aborted=kind.__name__ if kind else "missing commit"))
        finally:
            self.file.close()

    def put(self, event: dict):
        require(not self.done and self.index < MAX_EVENTS, "journal closed or at limit")
        data = encode(dict(seq=self.index, previous=self.previous, event=event)) + b"\n"
        require(len(data) <= MAX_RECORD, "oversized journal event")
        self.file.write(data)
        self.file.flush()
        self.previous = digest(data)
        self.index += 1

    def commit(self):
        self.put(dict(complete=True))
        os.fsync(self.file.fileno())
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
