"""Use redacted mountinfo fields from a fresh, credentialless guest."""

import unittest
from genesis2 import guest

CORE = [
    ("/", "overlay", "ro"),
    ("/dev", "tmpfs", "rw,nosuid"),
    ("/dev/pts", "devpts", "rw,nosuid,noexec"),
    ("/dev/mqueue", "mqueue", "rw,nosuid,nodev,noexec"),
    ("/sys", "sysfs", "ro,nosuid,nodev,noexec"),
    ("/sys/fs/cgroup", "cgroup2", "ro,nosuid,nodev,noexec"),
    ("/proc", "proc", "rw,nosuid,nodev,noexec"),
    ("/tmp", "tmpfs", "rw,nosuid,nodev,noexec"),
    ("/home/genesis", "tmpfs", "rw,nosuid,nodev,noexec"),
    *[
        (f"/proc/{name}", "proc", "ro,nosuid,nodev,noexec")
        for name in ["bus", "fs", "irq", "sys", "sysrq-trigger"]
    ],
    *[(f"/etc/{name}", "btrfs", "ro") for name in ["hostname", "hosts", "resolv.conf"]],
]
MASKS = [("/sys/firmware", "tmpfs", "ro"), ("/proc/keys", "tmpfs", "rw,nosuid")]


def record(parts):
    return "\n".join(
        f"{i + 1} 1 0:1 / {path} {flags},relatime - {fs} device rw"
        for i, (path, fs, flags) in enumerate(parts)
    )


class Mounts(unittest.TestCase):
    def test_missing(self):
        for valid in [CORE, CORE + MASKS]:
            guest.check_mounts(record(valid))
        for i in range(len(CORE)):
            with self.subTest(missing=CORE[i][0]), self.assertRaises(SystemExit):
                guest.check_mounts(record(CORE[:i] + CORE[i + 1 :]))

    def test_malformed(self):
        for line in ("", "/dev /tmp", "1 2 1 / / ro -", "1 2 1 / / rw"):
            with self.assertRaises(SystemExit):
                guest.check_mounts(line)
        for extra in [
            CORE[0],
            ("/unknown", "tmpfs", "ro"),
            ("/dev/shm", "tmpfs", "ro"),
            ("/sys/firmware", "tmpfs", "rw"),
            ("/proc/keys", "overlay", "rw,nosuid"),
            ("/tmp/sub", "tmpfs", "rw,nosuid,nodev,noexec"),
        ]:
            with self.subTest(extra=extra), self.assertRaises(SystemExit):
                guest.check_mounts(record(CORE + [extra]))

    def test_bad_effective_fields(self):
        for i, (path, fs, options) in enumerate(CORE):
            flags = options.split(",")
            for flag in flags:
                bad = ",".join(v if v != flag else "unsafe" for v in flags)
                with self.subTest(path=path, flag=flag), self.assertRaises(SystemExit):
                    guest.check_mounts(
                        record(CORE[:i] + [(path, fs, bad)] + CORE[i + 1 :])
                    )
            for wrong in ((path, fs, options + ",rw,ro"), (path, "other", options)):
                with (
                    self.subTest(path=path, wrong=wrong),
                    self.assertRaises(SystemExit),
                ):
                    guest.check_mounts(record(CORE[:i] + [wrong] + CORE[i + 1 :]))
