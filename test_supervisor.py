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
        self.guest["RestartCount"] = 0
        self.guest["NetworkSettings"]["Ports"] = {}
        self.state = "absent"
        self.overrides = {}

        def boot():
            self.state = "running"
            return self.c.read.return_value

        self.c.read.side_effect = boot
        self.bad_exit = False
        self.create_lost = False
        self.stuck = False

        def inspect(kind, name):
            if kind == "image":
                return dict(Id=IMAGE, Architecture="arm64", Os="linux", Config={})
            self.assertEqual(name, ID)
            self.assertNotEqual(self.state, "absent")
            result = copy.deepcopy(self.guest)
            if self.state == "running":
                result["State"].update(Status="running", Running=True, Pid=1234)
                result["HostConfig"]["OomKillDisable"] = None
            if self.state == "done":
                result["State"].update(Status="exited", ExitCode=int(self.bad_exit))
            if self.state in self.overrides:
                keys, value = self.overrides[self.state]
                sub = result
                *parents, field = keys.split(".")
                for key in parents:
                    sub = sub[key]
                sub[field] = value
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
            self.assertEqual(self.state, "running")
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

    def test_realized_policy_before_authorization(self):
        for field, value in [
            ("State.Pid", 0),
            ("State.Pid", True),
            ("State.Paused", True),
            ("State.Running", False),
            ("State.Restarting", True),
            ("State.OOMKilled", True),
            ("State.ExitCode", False),
            ("State.Dead", True),
            ("State.Error", "no enforcement"),
            ("RestartCount", 1),
            ("Name", "/other"),
            ("Config.Cmd", ["unknown"]),
            ("Config.User", "0"),
            ("NetworkSettings.Ports", {"22/tcp": []}),
            ("NetworkSettings.Networks.none.IPv6Gateway", "::1"),
            ("HostConfig.Binds", ["/invalid"]),
            ("HostConfig.Privileged", True),
            ("HostConfig.OomKillDisable", True),
            ("HostConfig.Memory", 1024),
            ("HostConfig.CapAdd", ["SYS_ADMIN"]),
            ("HostConfig.RestartPolicy.MaximumRetryCount", False),
            ("NetworkSettings.Networks.none.Links", ["extra"]),
            ("Mounts", [{}]),
        ]:
            with self.subTest(field=field):
                self.c.send.reset_mock()
                self.overrides = {"running": (field, value)}
                with self.assertRaises(s.Refused), self.launch():
                    self.fail("policy mismatch after start")
                self.c.send.assert_not_called()
                if field != "Name":
                    self.assertEqual(self.state, "absent")
                else:
                    self.state = "absent"

    def test_confirm_effective_exit(self):
        for field, value in [
            ("State.ExitCode", False),
            ("State.ExitCode", 0.0),
            ("State.Pid", 4321),
            ("State.Dead", True),
            ("State.Paused", True),
            ("RestartCount", 1),
            ("HostConfig.LogConfig.Type", "json-file"),
            ("HostConfig.NetworkMode", "host"),
            ("Mounts", [{}]),
        ]:
            with self.subTest(field=field):
                self.overrides = {"done": (field, value)}
                with self.assertRaises(s.Refused), self.launch() as c:
                    pass
                self.assertEqual(self.state, "absent")
                with self.assertRaises(s.Refused):
                    c.proof()

    def test_optional_policy_shapes(self):
        for phase in ("created", "running", "done"):
            for field, empty in (("Mounts", []), ("StorageOpt", {}), ("Sysctls", {})):
                for value in (False, 0, "", {} if empty == [] else []):
                    with self.subTest(phase=phase, field=field, value=value):
                        self.overrides = {phase: ("HostConfig." + field, value)}
                        with self.assertRaises(s.Refused), self.launch():
                            pass
                        self.assertEqual(self.state, "absent")

    def test_start_failure_hint(self):
        self.c.read.side_effect = s.Refused("guest text")
        with (
            self.assertRaisesRegex(s.Refused, "mount.*operations.md") as failure,
            self.launch(),
        ):
            self.fail("authorized")
        self.assertNotIn("guest text", str(failure.exception))
        self.c.send.assert_not_called()
        self.assertEqual(self.state, "absent")
