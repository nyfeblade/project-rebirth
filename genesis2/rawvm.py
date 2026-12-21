"""Bounded serial protocol to a disposable Apple Virtualization guest."""

import os
import select
import struct
import subprocess
import time

from .isolation import require

RAM = 65536
SRC = 16384
STRIDE = 2 * RAM + SRC


class Guest:
    def __init__(self, root):
        self.p = subprocess.Popen(
            ["./guest", "Image", "root.cpio"],
            cwd=root,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            env={"PATH": "/usr/bin:/bin"},
            bufsize=0,
        )
        os.set_blocking(self.p.stdin.fileno(), False)
        try:
            require(self.read(8) == b"RAWGEN01", "VM readiness failure")
        except BaseException:
            self.close()
            raise

    def close(self):
        self.p.kill()
        self.p.wait(timeout=5)
        self.p.stdin.close()
        self.p.stdout.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def read(self, n):
        end = time.monotonic() + 15
        buf = bytearray()
        while len(buf) < n:
            if not select.select(
                [self.p.stdout], [], [], max(0, end - time.monotonic())
            )[0]:
                raise TimeoutError("serial read timeout at " + str(len(buf)))
            part = os.read(self.p.stdout.fileno(), n - len(buf))
            if not part:
                raise EOFError
            buf.extend(part)
        return bytes(buf)

    def request(self, kind, n, data):
        buf = memoryview((struct.pack("<ii", kind, n) + data).hex().encode())
        end = time.monotonic() + 10
        while buf:
            if not select.select(
                [], [self.p.stdin], [], max(0, end - time.monotonic())
            )[1]:
                raise TimeoutError("serial write timeout")
            buf = buf[os.write(self.p.stdin.fileno(), buf[:1024]) :]
            # A writable host pipe does not imply space in the guest tty.
            if buf:
                time.sleep(0.0006)
        status, size = struct.unpack("<ii", self.read(8))
        require(
            status in (0, 1, 2) and 0 <= size <= RAM,
            f"Guest framing error {status} {size}",
        )
        b = self.read(size)
        if status:
            return b[:2048].decode("ascii", "replace"), b""
        return "", b

    def compile(self, src):
        b = src.encode("ascii")
        require(0 < len(b) <= SRC, "Source too long")
        return self.request(1, len(b), b)

    def run(self, inp):
        require(len(inp) <= 256, "Input too long")
        err, data = self.request(2, len(inp), struct.pack(f"<{len(inp)}i", *inp))
        require(len(data) <= 16384 and len(data) % 4 == 0, "Invalid guest output")
        return (
            err,
            list(struct.unpack(f"<{len(data) // 4}i", data)),
            self.read(RAM) if not inp and not err else None,
        )

    def append(self, memory, src, binary):
        data = memory + src.encode("ascii").ljust(SRC, b"\0") + binary.ljust(RAM, b"\0")
        require(
            len(data) == STRIDE and self.request(3, STRIDE, data) == ("", b""),
            "Archive synchronization failed",
        )
