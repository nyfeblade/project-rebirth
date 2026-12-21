"""Package a local wrapper without ever invoking it on the operator computer."""

from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from genesis2 import cli, broker, supervisor, qualification
from genesis2.evidence import digest
from genesis2.isolation import Refused
from genesis2.provision import BASE
from genesis2.transport import encode
from test_broker import IMAGE

PROFILE = dict(
    version=2,
    name="demo",
    protocol="stdio",
    output="json",
    tool_loop="step",
    argv=["/opt/client"],
)


class Packaging(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.profile = self.root / "settings"
        self.profile.write_text(json.dumps(PROFILE))
        self.wrapper = self.root / "$(no shell) client.py"
        self.wrapper.write_text("#!/usr/local/bin/python3 -I\nraise SystemExit(8)\n")
        self.binary = self.root / "secondary: harness"
        self.binary.write_bytes(b"opaque data\0\xff")
        self.lock = self.root / "client.lock"
        self.docker = self.enterContext(patch.object(cli, "Docker"))
        self.d = self.docker.return_value.__enter__.return_value
        self.info = dict(
            Architecture="arm64",
            Os="linux",
            Id=IMAGE,
            Config=dict(Env=[]),
            RepoDigests=[BASE],
        )
        self.d.inspect.return_value = self.info
        self.d.run.return_value = IMAGE.encode()
        self.probe = self.enterContext(
            patch.object(supervisor, "probe", return_value={"removed": True})
        )
        self.text = self.enterContext(
            patch.object(
                broker,
                "qualify",
                return_value={"kind": "fixture", "proof": dict(removed=True)},
            )
        )
        self.tools = self.enterContext(
            patch.object(
                qualification, "tools", return_value={"kind": "fixture", "sessions": []}
            )
        )

    def invoke(self, *args):
        out = io.StringIO()
        with redirect_stdout(out):
            cli.main(
                [
                    "--json",
                    "pack",
                    str(self.profile),
                    str(self.wrapper),
                    str(self.lock),
                    *map(str, args),
                ]
            )
        return json.loads(out.getvalue())

    def test_pin_cannot_be_overridden(self):
        original = self.invoke("--dry-run")["pin"]
        self.wrapper.write_text("different bytes")
        changed = self.invoke("--dry-run")["pin"]
        self.assertNotEqual(original, changed)
        with self.assertRaisesRegex(Refused, "duplicate"):
            self.invoke("--pin", original, "--pin=" + changed)
        self.assertFalse(self.lock.exists())
        self.docker.assert_not_called()

    def test_plan_captures_all_bytes_without_docker(self):
        plan = self.invoke("--dry-run", "--binary", self.binary)
        self.assertTrue(plan["ok"])
        self.assertEqual(plan["pin"], digest(encode(plan["plan"])))
        self.assertNotIn(str(self.root), json.dumps(plan))
        self.assertNotIn("SystemExit", json.dumps(plan))
        self.assertEqual(plan["plan"]["profile"], PROFILE)
        self.assertEqual(plan["plan"]["base"], BASE)
        self.assertEqual(
            [m["sha256"] for m in plan["plan"]["members"]],
            [digest(p.read_bytes()) for p in (self.wrapper, self.binary)],
        )
        self.profile.write_bytes(encode(PROFILE))
        self.assertEqual(plan, self.invoke("--binary", self.binary, "--dry-run"))
        self.assertNotEqual(plan["pin"], self.invoke("--dry-run")["pin"])
        self.docker.assert_not_called()
        self.assertFalse(self.lock.exists())

    def test_only_pinned_copies_and_fixed_dockerfile(self):
        pin = self.invoke("--dry-run", "--binary", self.binary)["pin"]
        wrapper = self.wrapper.read_bytes()
        binary = self.binary.read_bytes()

        def build(*args, **kwargs):
            self.assertEqual(
                args[:-1], ("build", "--network=none", "--pull=false", "--quiet")
            )
            self.wrapper.write_bytes(b"file changed")
            self.binary.unlink()
            ctx = Path(args[-1])
            self.assertEqual(
                sorted(f.name for f in ctx.iterdir()),
                ["Dockerfile", "client", "harness"],
            )
            self.assertEqual(
                (ctx / "Dockerfile").read_text(),
                f"FROM {BASE}\nCOPY client /opt/client\nCOPY harness /opt/harness\n",
            )
            for name, data in zip(("client", "harness"), (wrapper, binary)):
                f = ctx / name
                self.assertEqual(f.read_bytes(), data)
                self.assertEqual(f.stat().st_mode & 0o777, 0o755)
                self.assertEqual(f.stat().st_mtime, 0)
            return IMAGE.encode()

        self.d.run.side_effect = build
        status = self.invoke("--pin", pin, "--binary", self.binary)
        self.assertTrue(status["ok"])
        self.assertEqual(status["pin"], pin)
        self.d.preflight.assert_called_once()
        self.assertEqual(self.d.run.call_count, 1)
        lock = json.loads(self.lock.read_text())
        self.assertEqual(
            lock, dict(format="genesis-client-v1", image=IMAGE, profile=PROFILE)
        )
        self.assertEqual(self.lock.stat().st_mode & 0o777, 0o600)
        self.probe.assert_called_once_with(self.d, IMAGE)
        self.text.assert_called_once_with(self.d, lock)
        self.tools.assert_called_once_with(self.d, lock)
        self.assertFalse(Path(self.d.run.call_args.args[-1]).exists())

    def test_no_implicit_build(self):
        for opts in [
            (),
            ("--pin", "any"),
            ("--dry-run", "--pin", "a" * 64),
            ("--pin", "a" * 64),
        ]:
            with self.subTest(opts=opts), self.assertRaises(Refused):
                self.invoke(*opts)
        pin = self.invoke("--dry-run", "--binary", self.binary)["pin"]
        for f in (self.wrapper, self.binary, self.profile):
            data = f.read_bytes()
            f.write_bytes(
                data + b" "
                if f != self.profile
                else encode(PROFILE | dict(name="renamed"))
            )
            with self.assertRaisesRegex(Refused, "pin"):
                self.invoke("--pin", pin, "--binary", self.binary)
            f.write_bytes(data)
        self.docker.assert_not_called()

    def test_invalid_profiles_and_sources(self):
        for bad in [
            PROFILE | dict(argv=["/opt/change"]),
            PROFILE | dict(env={"TOKEN": "secret"}),
            broker.builtin("claude"),
            PROFILE | dict(argv=["/opt/client", "-c", "bad"]),
        ]:
            self.profile.write_bytes(encode(bad))
            with self.assertRaises(Refused):
                self.invoke("--dry-run")
        self.profile.write_bytes(encode(PROFILE))
        alias = self.root / "link"
        alias.symlink_to(self.binary)
        pipe = self.root / "pipe"
        os.mkfifo(pipe)
        empty = self.root / "empty"
        empty.touch()
        for obj in [alias, pipe, empty, self.root]:
            with self.assertRaises((Refused, OSError)):
                self.invoke("--dry-run", "--binary", obj)
        with self.wrapper.open("wb") as f:
            f.truncate((2 << 20) + 1)
        with self.assertRaises(Refused):
            self.invoke("--dry-run")
        self.docker.assert_not_called()

    def test_never_replace(self):
        pin = self.invoke("--dry-run")["pin"]
        self.lock.symlink_to(self.root / "absent")
        with self.assertRaises(FileExistsError):
            self.invoke("--pin", pin)
        self.docker.assert_not_called()
        self.lock.unlink()

        def race(*args):
            self.lock.write_bytes(b"outside")

        self.tools.side_effect = race
        with self.assertRaises(FileExistsError):
            self.invoke("--pin", pin)
        self.assertEqual(self.lock.read_bytes(), b"outside")

    def test_refuse_failed_acceptance(self):
        pin = self.invoke("--dry-run")["pin"]
        for gate in (self.d.preflight, self.d.run, self.probe, self.text, self.tools):
            gate.side_effect = Refused("denied")
            with self.assertRaisesRegex(Refused, "denied"):
                self.invoke("--pin", pin)
            self.assertFalse(self.lock.exists())
            gate.side_effect = None

    def test_denied_base_and_malformed_image(self):
        pin = self.invoke("--dry-run")["pin"]
        for bad in [
            dict(RepoDigests=[]),
            dict(Architecture="amd64"),
            dict(Config={"OnBuild": ["RUN other"]}),
        ]:
            self.d.inspect.return_value = self.info | bad
            with self.assertRaises(Refused):
                self.invoke("--pin", pin)
        self.d.run.assert_not_called()
        self.d.inspect.return_value = self.info
        self.d.run.return_value = b"tag"
        with self.assertRaises(Refused):
            self.invoke("--pin", pin)
        self.probe.assert_not_called()
        self.assertFalse(self.lock.exists())

    def test_text_only_pack(self):
        profile = PROFILE | dict(version=1)
        profile.pop("tool_loop")
        self.profile.write_bytes(encode(profile))
        pin = self.invoke("--dry-run")["pin"]
        result = self.invoke("--pin", pin)
        self.assertNotIn("tools", result)
        self.text.assert_called_once()
        self.tools.assert_not_called()

    def test_copy_change_and_sync_failure(self):
        pin = self.invoke("--dry-run")["pin"]
        with patch(
            "genesis2.pack._stat",
            side_effect=[
                (self.wrapper.stat().st_size, 0, 0),
                (self.wrapper.stat().st_size, 1, 0),
            ],
        ):
            with self.assertRaisesRegex(Refused, "changed"):
                self.invoke("--pin", pin)
        self.docker.assert_not_called()
        before = set(self.root.iterdir())
        with patch("genesis2.evidence.os.fsync", side_effect=OSError("sync failed")):
            with self.assertRaisesRegex(OSError, "sync failed"):
                self.invoke("--pin", pin)
        self.assertEqual(set(self.root.iterdir()), before)

    def test_documented_reference(self):
        root = Path(__file__).resolve().parent / "examples" / "adapters" / "stdio"
        self.profile = root / "profile.json"
        self.wrapper = root / "client.py"
        self.assertEqual(
            self.invoke("--dry-run")["pin"],
            "82424f7ba9e513039345dcd66ba4eac4d9936361e6f02268533438ec6256087e",
        )

    def test_missing_destination_parent(self):
        self.lock = self.root / "absent" / "lock"
        with self.assertRaisesRegex(Refused, "directory"):
            self.invoke("--dry-run")
        self.docker.assert_not_called()

    def test_all_files_have_stable_metadata(self):
        def build(*args, **kwargs):
            dockerfile = Path(args[-1]) / "Dockerfile"
            self.assertEqual(dockerfile.stat().st_mode & 0o777, 0o644)
            self.assertEqual(dockerfile.stat().st_mtime, 0)
            return IMAGE.encode()

        self.d.run.side_effect = build
        pin = self.invoke("--dry-run")["pin"]
        self.invoke("--pin", pin)

    def test_profile_change_mid_read(self):
        from genesis2 import pack

        original = pack.opened

        def changed(path):
            stream = original(path)
            if path == self.profile:
                read = stream.read

                def rewrite(*args):
                    value = read(*args)
                    path.write_bytes(encode(PROFILE | dict(name="changed")))
                    return value

                stream.read = rewrite
            return stream

        pin = self.invoke("--dry-run")["pin"]
        with patch.object(pack, "opened", side_effect=changed):
            with self.assertRaisesRegex(Refused, "changed"):
                self.invoke("--pin", pin)
        self.assertFalse(self.lock.exists())
        self.docker.assert_not_called()

    def test_fixture_fields(self):
        self.text.return_value = {
            "kind": "fixture",
            "proof": {"removed": True},
            "raw": "synthetic-canary",
            "extra": "synthetic-canary",
        }
        result = self.invoke("--pin", self.invoke("--dry-run")["pin"])
        self.assertNotIn("synthetic-canary", json.dumps(result))
        self.assertEqual(
            result["fixture"], dict(kind="fixture", proof=dict(removed=True))
        )
