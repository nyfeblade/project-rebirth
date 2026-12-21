"""Private journal custody and result binding during supervised runs."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from genesis2 import cli, evidence as e
from genesis2.isolation import Refused
from test_broker import LOCK


class Custody(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.root / "run"

    def test_replaced_destination(self):
        for kind in ("removed", "replaced", "link", "truncated", "extended"):
            path = self.root / kind
            other = self.root / (kind + ".other")
            with self.subTest(kind=kind):
                with (
                    self.assertRaisesRegex(Refused, "journal changed"),
                    e.Writer(path) as writer,
                ):
                    writer.put(dict(a=1))
                    if kind == "removed":
                        path.unlink()
                    elif kind in ("replaced", "link"):
                        path.rename(other)
                        if kind == "link":
                            path.symlink_to(other)
                        else:
                            path.write_text("unrelated")
                    elif kind == "extended":
                        with path.open("ab") as file:
                            file.write(b"extra")
                    else:
                        path.write_bytes(b"")
                    writer.put(dict(b=2))
                    self.fail("continued writing to missing or changed path")
                if kind == "replaced":
                    self.assertEqual(path.read_text(), "unrelated")
                if other.exists():
                    self.assertEqual(len(other.read_bytes().splitlines()), 1)
                if kind == "truncated":
                    self.assertEqual(path.stat().st_size, 0)

    def test_change_while_syncing(self):
        with (
            self.assertRaisesRegex(Refused, "journal changed"),
            e.Writer(self.path) as writer,
        ):
            writer.put(dict(a=1))
            with patch(
                "genesis2.evidence.os.fsync", side_effect=lambda fd: self.path.unlink()
            ):
                writer.commit()

    def test_preserve_original_error(self):
        with (
            self.assertRaisesRegex(RuntimeError, "original"),
            e.Writer(self.path) as writer,
        ):
            writer.put(dict(a=1))
            writer.file.close()
            raise RuntimeError("original")

    def test_round_trip_event(self):
        for i, item in enumerate(({3: 1}, {"text": "\ud808"}, {"a": (2, 3)})):
            with (
                self.subTest(i=i),
                self.assertRaises(Refused),
                e.Writer(self.root / str(i)) as writer,
            ):
                writer.put(item)
                writer.commit()

    def test_same_benchmark_as_run(self):
        lock = self.root / "lock"
        e.write_object(lock, LOCK)
        args = cli.parser().parse_args(
            ["--json", "benchmark", str(lock), str(self.path)]
        )
        with (
            patch.object(cli, "Docker"),
            patch.object(cli.benchmark, "run", return_value="a" * 64),
            patch.object(cli, "verify", return_value=dict(digest="b" * 64)),
        ):
            with self.assertRaisesRegex(Refused, "journal changed"):
                cli.dispatch(args)

    def test_logging_error_does_not_hide_supervisor_error(self):
        from genesis2 import experiments
        from genesis2.schedule import open_goal
        from test_broker import MODEL
        from test_experiments import Policy
        from test_schedule import CONFIG

        def fail(*args):
            self.path.unlink()
            raise Refused("cleanup unconfirmed for session X")

        with (
            patch.object(experiments, "Broker", Policy),
            patch.object(Policy, "ask", fail),
        ):
            with self.assertRaisesRegex(Refused, "cleanup unconfirmed for session X"):
                experiments.run(
                    self.path, None, LOCK, MODEL, CONFIG, open_goal("Keep count.", [])
                )

    def test_in_place_change_stops_further_writes(self):
        import os

        with (
            self.assertRaisesRegex(Refused, "journal changed"),
            e.Writer(self.path) as writer,
        ):
            writer.put(dict(a=1))
            original = self.path.read_bytes()
            before = self.path.stat()
            with self.path.open("r+b") as f:
                f.write(original.replace(b'"a":1', b'"a":2'))
            os.utime(
                self.path, ns=(before.st_atime_ns, before.st_mtime_ns - 2_000_000_000)
            )
            writer.put(dict(b=2))
        self.assertEqual(len(self.path.read_bytes()), len(original))

    def test_read_during_run(self):
        with e.Writer(self.path) as writer:
            writer.put(dict(a=1))
            self.path.read_bytes()
            writer.put(dict(b=2))
            writer.commit()
        self.assertEqual(len(self.path.read_bytes().splitlines()), 3)

    def test_open_error_releases_file(self):
        f = e.new_file(self.path)
        self.addCleanup(f.close)
        with (
            patch.object(e, "new_file", return_value=f),
            patch.object(e.os, "fstat", side_effect=OSError("initial stat")),
        ):
            with self.assertRaisesRegex(OSError, "initial stat"):
                e.Writer(self.path)
        self.assertTrue(f.closed)
