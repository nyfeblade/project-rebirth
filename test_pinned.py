"""Trust values obtained independently of the journal being checked."""

from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from contextlib import redirect_stdout
from io import StringIO
from tempfile import TemporaryDirectory
import json
from genesis2 import cli, evidence, benchmark, broker
from genesis2.isolation import Refused
from genesis2.transport import encode
from test_evidence import FakeClient, LOCK, MODEL, CONFIG

BASE = Path(__file__).parent / "examples"
STDIO = BASE / "streams/journals/stdio-choice.jsonl"
CLAUDE = BASE / "native/creation-claude.jsonl"
HANDOFF = BASE / "handoff/explicit-codex.jsonl"
INVOICE = BASE / "projects/invoice-claude.jsonl"


class Pinned(TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory()))
        self.lock = self.path / "private-client"
        self.enterContext(
            patch.object(cli, "Docker", side_effect=AssertionError("offline"))
        )

    def values(self, path):
        lines = path.read_bytes().splitlines(keepends=True)
        header = json.loads(lines[0])["event"]
        self.lock.write_text(json.dumps(header["identity"], indent=4))
        return {
            "client": str(self.lock),
            "model": header["digest"],
            "driver": header["driver"],
            "journal": evidence.digest(lines[-1]),
        }

    def run_check(self, path, *flags, human=False):
        self.out = StringIO()
        with redirect_stdout(self.out):
            cli.main(([] if human else ["--json"]) + ["verify", str(path), *flags])
        self.assertNotIn(str(self.path), self.out.getvalue())
        return self.out.getvalue() if human else json.loads(self.out.getvalue())

    def check_log(self, path, *flags):
        values = self.values(path)
        pins = [v for k, arg in values.items() for v in ["--expect-" + k, arg]]
        data = self.run_check(path, *pins, *flags)
        self.assertEqual(data["matched"], ["client", "driver", "model", "journal"])
        self.assertEqual(
            data["client_digest"],
            evidence.digest(encode(json.loads(self.lock.read_text()))),
        )
        text = self.run_check(path, *pins, *flags, human=True)
        self.assertIn("Matched client, driver, model, journal", text)

    def test_types(self):
        for path in [STDIO, CLAUDE, INVOICE]:
            with self.subTest(path=path):
                self.check_log(path)
        self.check_log(HANDOFF, "--parent", str(CLAUDE), "--inspect")
        with self.assertRaises(Refused):
            self.run_check(
                HANDOFF, "--parent", str(INVOICE), "--expect-client", str(self.lock)
            )

    def test_benchmark(self):
        dst = self.path / "benchmark"
        with patch.object(benchmark, "Broker", FakeClient):
            benchmark.run(dst, None, LOCK, MODEL, CONFIG, lambda r: None)
        self.check_log(dst, "--inspect")
        self.assertEqual(
            self.run_check(dst, "--expect-driver", "current")["matched"], ["driver"]
        )

    def test_current_distinct_from_recorded(self):
        old = self.values(STDIO)["driver"]
        with patch.object(broker, "driver_id", return_value="0" * 64):
            with self.assertRaisesRegex(Refused, "driver"):
                self.run_check(STDIO, "--expect-driver", "current")
            self.assertEqual(
                self.run_check(STDIO, "--expect-driver", old)["matched"], ["driver"]
            )

    def test_client_identity(self):
        self.values(STDIO)
        ident = json.loads(self.lock.read_text())
        for changed in [
            ident | dict(image="sha256:" + "a" * 64),
            ident | dict(profile=ident["profile"] | dict(argv=["/opt/other"])),
        ]:
            self.lock.write_text(json.dumps(broker.validate_lock(changed)))
            with self.assertRaisesRegex(Refused, "client"):
                self.run_check(STDIO, "--expect-client", str(self.lock), "--inspect")
            self.assertEqual(self.out.getvalue(), "")

    def test_duplicates_and_bad_values(self):
        pins = self.values(STDIO)
        for name, value in pins.items():
            flag = "--expect-" + name
            with self.assertRaises(Refused):
                self.run_check(STDIO, flag, value, flag, value)
            if name == "client":
                continue
            for other in [
                "0" * 64,
                "F" * 64,
                "",
                "a" * 63,
                "b" * 64 + "\n",
                value.upper(),
            ]:
                with self.subTest(name=name, other=other), self.assertRaises(Refused):
                    self.run_check(
                        STDIO,
                        "--expect-client",
                        str(self.lock),
                        flag,
                        other,
                        "--inspect",
                    )
                self.assertEqual(self.out.getvalue(), "")
        with self.assertRaises(Refused):
            self.run_check(STDIO, "--expect-d", pins["driver"])

    def test_replay_not_skipped(self):
        pins = self.values(STDIO)
        broken = self.path / "broken"
        lines = STDIO.read_bytes().splitlines(keepends=True)
        broken.write_bytes(b"".join(lines[:1] + lines[2:]))
        self.assertEqual(self.values(broken)["journal"], pins["journal"])
        with self.assertRaises(Refused):
            self.run_check(broken, "--expect-journal", pins["journal"])
        self.assertNotIn("matched", self.run_check(STDIO))

    def test_lock_read_errors_do_not_disclose_path(self):
        bad = self.path / "other"
        bad.write_text("secret unparseable document")
        self.lock.symlink_to(bad)
        for path in [self.lock, bad, self.path, self.path / "absent"]:
            with self.subTest(path=path), self.assertRaises(Refused) as raised:
                self.run_check(STDIO, "--expect-client", str(path))
            self.assertEqual(str(raised.exception), "cannot load expected client lock")

    def test_bad_flags_and_missing_paths(self):
        sensitive = "private-journal"
        missing = str(self.path / sensitive)
        for args in [
            ["verify", missing, "--expect-model", "0" * 64],
            ["verify", str(HANDOFF), "--parent", missing],
            ["verify", str(STDIO), "--expect-cli", missing],
            ["--socket", "ignored", "verify", str(STDIO), "--bad=" + missing],
            ["--socket=ignored", "verify", missing, "--expect-model"],
        ]:
            with self.subTest(args=args):
                with self.assertRaises(Refused) as failure:
                    cli.main(["--json", *args])
                self.assertNotIn(sensitive, str(failure.exception))

    def test_entry_paths(self):
        from contextlib import redirect_stderr

        marker = "PRIVATE_LOCK"
        for flags in ([], ["--json"]):
            for rest in [
                [str(STDIO), "--expect-cli", marker],
                [marker],
                [str(HANDOFF), "--parent", marker],
            ]:
                with self.subTest(flags=flags, rest=rest):
                    out, err = StringIO(), StringIO()
                    with (
                        patch.object(
                            cli.sys, "argv", ["genesis2", *flags, "verify", *rest]
                        ),
                        redirect_stdout(out),
                        redirect_stderr(err),
                        self.assertRaises(SystemExit) as end,
                    ):
                        cli.entry()
                    self.assertEqual(end.exception.code, 2)
                    self.assertNotIn(marker, err.getvalue() + out.getvalue())
                    if flags:
                        self.assertFalse(json.loads(out.getvalue())["ok"])
                        self.assertFalse(err.getvalue())
                    else:
                        self.assertIn("Stopped", err.getvalue())
                        self.assertFalse(out.getvalue())
