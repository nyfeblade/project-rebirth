"""The QA controller must refuse inconclusive runs, including negative controls."""

from unittest import TestCase
from unittest.mock import MagicMock
from qa import boundary
from genesis2.isolation import Refused


class Boundary(TestCase):
    def test_observer(self):
        d = MagicMock()
        d.run.return_value = b""
        owned = ("a" * 32, "b" * 64)
        check = boundary.Cleanup(d)
        with self.assertRaises(Refused):
            check.confirm()
        d.run.side_effect = [
            (owned[1] + "\n").encode(),
            (owned[1] + "\n").encode(),
            b"",
            b"",
        ]
        d.inspect.return_value = dict(
            Id=owned[1],
            Name="/genesis-" + owned[0],
            Config=dict(Labels={"io.genesis.owner": owned[0]}),
        )
        check(d, *owned)
        check.confirm()
        self.assertEqual(d.run.call_count, 4)
        with self.assertRaises(Refused):
            check.confirm()

    def test_missing_cid(self):
        d = MagicMock()
        d.run.return_value = b""
        check = boundary.Cleanup(d)
        check(d, "a" * 32, None)
        with self.assertRaises(Refused):
            check.confirm()

    def test_bad_observation(self):
        for phase in ["clean", "dirty", "task", "reply", "exit"]:
            denied = phase != "clean"
            calls = int(phase not in ("dirty", "task"))
            with self.subTest(phase=phase):
                boundary.verdict(phase, denied, calls)
                with self.assertRaises(Refused):
                    boundary.verdict(phase, not denied, calls)
                with self.assertRaises(Refused):
                    boundary.verdict(phase, denied, calls + 1)
        with self.assertRaises(Refused):
            boundary.verdict("other", False, 1)

    def test_cancel_scope(self):
        from unittest.mock import patch
        from genesis2.cancellation import _active

        before = _active.get()
        observed = []

        def interrupted():
            observed.append(_active.get())
            raise KeyboardInterrupt()

        with (
            patch.object(boundary, "exercise_all", interrupted, create=True),
            patch.object(
                boundary, "Docker", side_effect=AssertionError("hit real runner")
            ),
            self.assertRaises(KeyboardInterrupt),
        ):
            boundary.main()
        self.assertEqual(len(observed), 1)
        self.assertIsNotNone(observed[0])
        self.assertIsNot(observed[0], before)
        self.assertIs(_active.get(), before)
