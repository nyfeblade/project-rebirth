import copy
import unittest
from unittest.mock import MagicMock, call

from genesis2 import supervisor as s
from test_isolation import SAMPLE, ID, IMAGE, LABEL


class Removal(unittest.TestCase):
    def setUp(self):
        self.d = MagicMock()
        self.info = copy.deepcopy(SAMPLE)
        self.info["Name"] = "/genesis-" + LABEL
        self.info["Args"][-1] = self.info["Config"]["Cmd"][-1] = s.driver_source()
        self.info["State"].update(Status="exited")
        self.d.inspect.return_value = self.info
        self.d.run.side_effect = [ID.encode(), ID.encode(), b""]

    def test_only_closed_by_id(self):
        self.assertEqual(s.recover(self.d, IMAGE, LABEL), ID)
        self.assertEqual(self.d.run.call_args_list[1], call("rm", ID))

    def test_reject_active_or_mismatch(self):
        for changes in [
            dict(State=dict(Status="running", Running=True, Pid=11)),
            dict(State=dict(Status="exited", Running=True, Pid=0)),
            dict(Name="/wrong"),
            dict(Image="sha256:" + "1" * 64),
            dict(Args=["x"]),
            dict(Mounts=[{}]),
            dict(Config={}),
            dict(HostConfig=self.info["HostConfig"] | dict(Privileged=True)),
        ]:
            self.d.run.reset_mock()
            self.d.run.side_effect = [ID.encode()]
            self.d.inspect.return_value = self.info | changes
            with self.assertRaises(s.Refused):
                s.recover(self.d, IMAGE, LABEL)
            self.assertEqual(self.d.run.call_count, 1)

    def test_require_unique(self):
        for data in [b"", (ID + "\n" + ID).encode()]:
            self.d.run.side_effect = [data]
            with self.assertRaises(s.Refused):
                s.recover(self.d, IMAGE, LABEL)
        self.d.inspect.assert_not_called()

    def test_verify_removal(self):
        self.d.run.side_effect = [ID.encode(), ID.encode(), ID.encode()]
        with self.assertRaises(s.Refused):
            s.recover(self.d, IMAGE, LABEL)

    def test_docker_clears_oom_flag_only_after_exit(self):
        self.info["HostConfig"]["OomKillDisable"] = None
        self.info["State"]["Status"] = "created"
        with self.assertRaises(s.Refused):
            s.recover(self.d, IMAGE, LABEL)
        self.info["State"]["Status"] = "exited"
        self.d.run.side_effect = [ID.encode(), ID.encode(), b""]
        self.assertEqual(s.recover(self.d, IMAGE, LABEL), ID)

    def test_stop_during_manual_removal(self):
        import signal
        from genesis2.cancellation import managed_stops

        commands = []

        def command(*args):
            commands.append(args[0])
            if args[0] == "rm":
                handlers[signal.SIGTERM](signal.SIGTERM, None)
            return ID.encode() if len(commands) < 3 else b""

        self.d.run.side_effect = command
        from unittest.mock import patch

        with (
            patch(
                "genesis2.cancellation.signal.getsignal", wraps=signal.getsignal
            ) as get,
            patch("genesis2.cancellation.signal.signal") as set_handler,
        ):
            handlers = {}
            set_handler.side_effect = lambda sig, fn: handlers.update({sig: fn})
            get.side_effect = lambda sig: handlers.get(sig, signal.SIG_DFL)
            with self.assertRaisesRegex(KeyboardInterrupt, "SIGTERM"), managed_stops():
                s.recover(self.d, IMAGE, LABEL)
        self.assertEqual(commands, ["ps", "rm", "ps"])
