import copy
import unittest
from unittest.mock import MagicMock, patch

from genesis2 import supervisor as s
from test_isolation import SAMPLE, ID, IMAGE, LABEL


def report():
    return dict(
        kind="ready",
        kernel=dict(
            capabilities=0,
            uid=65532,
            gid=65532,
            groups=[65532],
            no_new_privs=1,
            seccomp=2,
            interfaces=["lo"],
            root="ro",
            tmp=64 << 20,
            home=16 << 20,
            memory=768 << 20,
            swap=0,
            cpu=[100000, 100000],
            pids=80,
            nofile=[512, 512],
            core=[0, 0],
            env=["HOME", "HOSTNAME", "LANG", "PATH"],
        ),
    )


class Lifecycle(unittest.TestCase):
    def setUp(self):
        self.enterContext(
            patch("genesis2.supervisor.secrets.token_hex", return_value=LABEL)
        )
        self.d = MagicMock()
        self.c = self.d.open.return_value.__enter__.return_value
        self.c.read.return_value = report()
        self.guest = copy.deepcopy(SAMPLE)
        self.guest["Name"] = "/genesis-" + LABEL
        self.guest["Args"][-1] = self.guest["Config"]["Cmd"][-1] = s.driver_source()
        self.state = "absent"
        self.bad_exit = False
        self.create_lost = False
        self.stuck = False

        def inspect(kind, name):
            if kind == "image":
                return dict(Id=IMAGE, Architecture="arm64", Os="linux", Config={})
            self.assertEqual(name, ID)
            self.assertNotEqual(self.state, "absent")
            result = copy.deepcopy(self.guest)
            if self.state == "done":
                result["State"].update(Status="exited", ExitCode=int(self.bad_exit))
            return result

        def run(*args, **kw):
            if args[0] == "create":
                self.assertEqual(self.state, "absent")
                self.state = "created"
                if self.create_lost:
                    raise s.Refused("lost ack")
                return (ID + "\n").encode()
            if args[0] == "ps":
                self.assertTrue(any(LABEL in arg for arg in args))
                return b"" if self.state == "absent" else (ID + "\n").encode()
            if args[0] == "rm":
                self.assertEqual(args[-1], ID)
                if not self.stuck:
                    self.state = "absent"
                return (ID + "\n").encode()
            self.fail(str(args))

        self.d.inspect.side_effect = inspect
        self.d.run.side_effect = run

        def end():
            self.state = "done"

        self.c.finish.side_effect = end

    def launch(self):
        return s.session(self.d, IMAGE, timeout=30)

    def test_round_trip(self):
        with self.launch() as client:
            self.assertEqual(client.ready, report())
            self.assertIs(client.wire, self.c)
            self.assertEqual(self.state, "created")
        self.assertTrue(client.removed)
        self.assertEqual(self.state, "absent")
        self.c.finish.assert_called_once()

    def test_prestart_gate(self):
        self.guest["HostConfig"]["NetworkMode"] = "host"
        with self.assertRaises(s.Refused), self.launch():
            self.fail("started")
        self.d.open.assert_not_called()
        self.assertEqual(self.state, "absent")

    def test_missing_ack(self):
        self.create_lost = True
        with self.assertRaises(s.Refused), self.launch():
            self.fail("unverified container")
        self.assertEqual(self.state, "absent")

    def test_bad_exit(self):
        self.bad_exit = True
        with self.assertRaises(s.Refused), self.launch():
            pass
        self.assertEqual(self.state, "absent")

    def test_cancel(self):
        with self.assertRaises(KeyboardInterrupt), self.launch():
            raise KeyboardInterrupt()
        self.assertEqual(self.state, "absent")
        self.c.finish.assert_not_called()

    def test_teardown(self):
        self.stuck = True
        with self.assertRaises(s.Refused), self.launch():
            pass
        self.assertEqual(self.state, "done")

    def test_unowned(self):
        self.guest["Config"]["Labels"] = {}
        with self.assertRaises(s.Refused), self.launch():
            self.fail("started")
        self.assertNotEqual(self.state, "absent")

    def test_runtime_validation(self):
        for key in report()["kernel"]:
            with self.subTest(key=key):
                bad = report()
                bad["kernel"][key] = None
                self.c.read.return_value = bad
                with self.assertRaises(s.Refused), self.launch():
                    self.fail("invalid runtime")
                self.assertEqual(self.state, "absent")

    def test_invalid_daemon_prevents_create(self):
        self.d.preflight.side_effect = s.Refused("unsupported daemon")
        with self.assertRaises(s.Refused), self.launch():
            self.fail("started on unsupported daemon")
        self.d.inspect.assert_not_called()
        self.d.run.assert_not_called()

    def test_proof_requires_clean_termination(self):
        self.bad_exit = True
        with self.assertRaises(s.Refused), self.launch() as failed:
            pass
        with self.assertRaises(s.Refused):
            failed.proof()
        self.bad_exit = False
        with self.assertRaises(KeyboardInterrupt), self.launch() as interrupted:
            raise KeyboardInterrupt
        with self.assertRaises(s.Refused):
            interrupted.proof()
        with self.launch() as ok:
            with self.assertRaises(s.Refused):
                ok.proof()
        self.assertTrue(ok.proof()["removed"])
