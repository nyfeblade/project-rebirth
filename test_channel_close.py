"""Only signal owned, unreaped transport groups. No Docker required."""

import fcntl
from pathlib import Path
import subprocess
import tempfile
import time
from unittest import TestCase
from unittest.mock import patch

from genesis2.transport import Refused
from test_transport import pipe


class Shutdown(TestCase):
    def test_parent_exits_with_open_descendant_pipe(self):
        # A private lock demonstrates survival independently of PID reuse.
        with tempfile.TemporaryDirectory() as tmp:
            lock = Path(tmp) / "child.lock"
            lock.touch()
            script = f"""
import fcntl, os, time
f = open({str(lock)!r},'rb')
fcntl.flock(f,fcntl.LOCK_EX)
if os.fork():
    os._exit(0)
print('{{"ready":true}}')
time.sleep(4)
"""
            with pipe(script, timeout=0.8) as c:
                self.assertEqual(c.read(), {"ready": True})
                with self.assertRaisesRegex(Refused, "deadline"):
                    c.read()
            self.assertEqual(c.process.returncode, 0)
            end = time.monotonic() + 0.5
            with lock.open("rb") as watch:
                while True:
                    try:
                        fcntl.flock(watch, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except BlockingIOError:
                        if time.monotonic() >= end:
                            self.fail(
                                "orphan still holds the private lock after transport timeout"
                            )
                        time.sleep(0.01)

    def test_no_signal_after_reaping(self):
        with patch("genesis2.transport.os.killpg") as kill:
            with pipe("pass", timeout=2) as c:
                c.finish()
            c.close()
            kill.assert_not_called()

    def test_selector_error_precedes_spawn(self):
        with (
            patch("genesis2.transport.subprocess.Popen") as spawn,
            patch("genesis2.transport.selectors.DefaultSelector", side_effect=OSError),
        ):
            with self.assertRaises(OSError):
                pipe("pass", timeout=1)
            spawn.assert_not_called()

    def test_close_on_wait_error(self):
        with pipe("pass", timeout=2) as c:
            c.finish()
            with patch.object(
                c.process, "wait", side_effect=subprocess.TimeoutExpired("fixture", 3)
            ):
                with self.assertRaisesRegex(Refused, "reap"):
                    c.close()
            for stream in [c.process.stdin, c.process.stdout, c.process.stderr]:
                self.assertTrue(stream.closed)

    def test_no_automatic_reaping(self):
        import signal

        with (
            patch("genesis2.transport.signal.getsignal", return_value=signal.SIG_IGN),
            patch("genesis2.transport.subprocess.Popen") as spawn,
        ):
            with self.assertRaisesRegex(Refused, "SIGCHLD"):
                pipe("pass", timeout=1)
            spawn.assert_not_called()

    def test_release_selector_on_spawn_failure(self):
        with (
            patch("genesis2.transport.subprocess.Popen", side_effect=OSError),
            patch("genesis2.transport.selectors.DefaultSelector") as selector,
        ):
            with self.assertRaises(OSError):
                pipe("pass", timeout=1)
            selector.return_value.close.assert_called_once()

    def test_empty_group_permission_error_still_reaps(self):
        # Darwin can report EPERM for a group containing only a zombie.
        with pipe("pass", timeout=2) as c:
            with self.assertRaises(Refused):
                c.read()
            with patch("genesis2.transport.os.killpg", side_effect=PermissionError):
                c.close()
            self.assertEqual(c.process.returncode, 0)

    def test_cleanup_attempts_all_steps_despite_fault(self):
        from unittest.mock import MagicMock
        from genesis2.transport import Channel

        for fault in ("poller", "stdin", "stdout", "stderr", "signal"):
            with (
                self.subTest(fault=fault),
                patch("genesis2.transport.os.killpg") as kill,
            ):
                c = Channel.__new__(Channel)
                c.poller = MagicMock()
                c.process = MagicMock(pid=4321, returncode=None)
                resources = dict(
                    poller=c.poller,
                    stdin=c.process.stdin,
                    stdout=c.process.stdout,
                    stderr=c.process.stderr,
                )
                target = kill if fault == "signal" else resources[fault].close
                target.side_effect = OSError("controlled fault")
                with self.assertRaisesRegex(OSError, "controlled"):
                    c.close()
                kill.assert_called_once()
                c.process.wait.assert_called_once_with(timeout=3)
                for resource in resources.values():
                    resource.close.assert_called_once()
