from unittest import TestCase
from unittest.mock import MagicMock, patch
import signal
from genesis2.cancellation import _active
from qa import stops


class Recovery(TestCase):
    def test_manual_stop(self):
        before = _active.get()
        d = MagicMock()
        d.cid = "e" * 64
        owner = "b" * 32
        completed = []

        def create(*args):
            stop = _active.get()
            assert stop is not None
            stop(signal.SIGTERM, None)
            completed.append(True)
            return d.cid.encode()

        d.run.side_effect = create

        def cleanup(*args):
            stop = _active.get()
            assert stop is not None
            self.assertGreater(stop.depth, 0)

        with (
            patch.object(stops.s, "owned", return_value=[d.cid]),
            patch.object(stops.s, "cleanup", side_effect=cleanup) as remove,
            patch.object(stops.secrets, "token_hex", return_value=owner),
            patch.object(stops.s, "check_image"),
            patch.object(
                stops.s, "recover", side_effect=AssertionError("stop was pending")
            ),
            self.assertRaisesRegex(KeyboardInterrupt, "SIGTERM"),
        ):
            stops.recover_created(d, "sha256:" + "a" * 64)
        self.assertEqual(completed, [True])
        remove.assert_called_once_with(d, owner, d.cid)
        self.assertIs(_active.get(), before)

    def test_refuse_ignored_stop(self):
        from genesis2.isolation import Refused

        for blocked in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            with (
                self.subTest(blocked=blocked),
                patch.object(
                    signal,
                    "getsignal",
                    side_effect=lambda sig: (
                        signal.SIG_IGN if sig == blocked else signal.SIG_DFL
                    ),
                ),
                self.assertRaisesRegex(Refused, "foreground"),
            ):
                stops.check_signals()
