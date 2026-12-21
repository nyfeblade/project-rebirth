"""Foreground execution, custody and operator behavior of bounded series."""

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from genesis2 import series, interactive, cli
from genesis2.evidence import write_object
from genesis2.isolation import Refused
from test_series import PLAN, CLIENTS, MODEL, ACTIONS, header, synthetic


class Launch(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.folder = self.root / "run"
        self.plan = self.root / "goals"
        write_object(self.plan, PLAN)
        paths = []
        for n, client in enumerate(CLIENTS):
            path = self.root / f"client{n}"
            write_object(path, client)
            paths.append(path)
        self.command = [
            "series",
            str(self.plan),
            str(self.folder),
            *map(str, paths),
            "--reference",
            "diagnostic",
            "--model",
            MODEL,
        ]
        self.docker = self.enterContext(patch.object(cli, "Docker"))
        self.run_client = self.enterContext(
            patch.object(interactive, "run", side_effect=self.session)
        )
        self.meta = header()
        self.after = None

    def session(
        self,
        path,
        docker,
        identity,
        model,
        *,
        parent,
        version,
        observe,
        series_custody,
        **config,
    ):
        series_custody()
        n = self.run_client.call_count
        self.assertEqual(Path(path), self.folder / f"{n:03}.jsonl")
        self.assertEqual(model, MODEL)
        self.assertEqual(identity, CLIENTS[(n - 1) % 2])
        slot = interactive.header(
            identity, model, config, self.meta["driver"], version, parent=parent
        )
        digest, _ = synthetic(path, slot, ACTIONS[n - 1])
        if self.after is not None:
            self.after(n)
        return digest

    def command_output(self, args):
        buffer = StringIO()
        with redirect_stdout(buffer):
            cli.main(args)
        return buffer.getvalue()

    def test_dry_run(self):
        result = json.loads(self.command_output(["--json", *self.command, "--dry-run"]))
        self.assertEqual(result["status"], "Planned")
        self.assertEqual(result["max_generated_tokens"], 13 * 512)
        self.assertEqual(result["session_count"], 3)
        self.assertFalse(result["graded"])
        self.assertFalse(self.folder.exists())
        self.docker.assert_not_called()
        self.run_client.assert_not_called()
        text = self.command_output([*self.command, "--dry-run"])
        self.assertIn("13", text)
        self.assertIn("ungraded", text)

    def test_refuse_before_docker(self):
        for extra in (["--seed", str(2**31 - 8)], ["--seed", "-1"]):
            with self.assertRaises(Refused):
                self.command_output([*self.command, *extra])
        self.folder.mkdir()
        with self.assertRaises(FileExistsError):
            self.command_output(self.command)
        self.assertFalse(list(self.folder.iterdir()))
        self.docker.assert_not_called()
        self.run_client.assert_not_called()

    def test_execute_then_verify_offline(self):
        result = json.loads(self.command_output(["--json", *self.command]))
        self.assertEqual(result["status"], "Verified")
        self.assertEqual(self.folder.stat().st_mode & 0o077, 0)
        self.assertEqual(self.run_client.call_count, 3)
        self.assertEqual(result["totals"]["calls"], 5)
        self.docker.reset_mock()
        args = ["verify-series", str(self.folder)]
        self.assertEqual(json.loads(self.command_output(["--json", *args])), result)
        text = self.command_output(args)
        self.assertIn("Verified", text)
        self.assertIn("ungraded", text)
        self.assertIn("codex", text)
        self.assertNotIn("Emit your first", text)
        self.docker.assert_not_called()
        self.assertEqual(self.run_client.call_count, 3)

    def test_interrupted_handoff(self):
        def abort(n):
            if n == 2:
                raise KeyboardInterrupt()

        self.after = abort
        with self.assertRaises(KeyboardInterrupt):
            self.command_output(self.command)
        self.assertEqual(self.run_client.call_count, 2)
        self.assertEqual(
            interactive.replay(self.folder / "001.jsonl").header["identity"], CLIENTS[0]
        )
        with self.assertRaises(Refused):
            series.replay(self.folder)
        self.assertFalse((self.folder / "003.jsonl").exists())

    def test_changed_earlier_member(self):
        def rewrite(n):
            if n == 2:
                path = self.folder / "001.jsonl"
                path.write_bytes(path.read_bytes() + b"\n")

        self.after = rewrite
        with self.assertRaises(Refused):
            self.command_output(self.command)
        self.assertEqual(self.run_client.call_count, 2)
        self.assertFalse((self.folder / "003.jsonl").exists())

    def test_changed_directory(self):
        def swap(n):
            if n == 1:
                moved = self.folder.rename(self.root / "moved")
                self.folder.symlink_to(moved)

        self.after = swap
        with self.assertRaises(Refused):
            self.command_output(self.command)
        self.assertEqual(self.run_client.call_count, 1)
        self.assertFalse((self.folder / "002.jsonl").exists())

    def test_mismatched_digest(self):
        self.run_client.side_effect = lambda *a, **kw: self.session(*a, **kw)[::-1]
        with self.assertRaises(Refused):
            self.command_output(self.command)
        self.assertEqual(self.run_client.call_count, 1)
        with self.assertRaises(Refused):
            series.replay(self.folder)

    def test_index_damage_before_next_worker(self):
        def announce(n, name):
            if n == 2:
                with (self.folder / "series.jsonl").open("ab") as index:
                    index.write(b"\n")

        with self.assertRaises(Refused):
            series.run(self.folder, None, self.meta, announce=announce)
        self.assertEqual(self.run_client.call_count, 1)

    def test_plan_snapshot(self):
        from copy import deepcopy

        supplied: dict = deepcopy(self.meta)

        def change(n, client):
            if n == 2:
                supplied["clients"].reverse()
                supplied["seed"] = 45
                supplied["plan"]["sessions"].append(PLAN["sessions"][2])
                supplied["plan"]["sessions"][2]["mode"] = "choice"
                supplied["plan"]["sessions"][2]["tasks"] = [
                    dict(goal="other", input=[])
                ]

        result = series.run(self.folder, None, supplied, announce=change)
        self.assertEqual(result["status"], "Verified")
        self.assertEqual(self.run_client.call_count, 3)
        self.assertEqual(result["sessions"][-1]["seed"], 19)
        self.assertEqual(
            self.run_client.call_args.kwargs["queue"]["tasks"],
            PLAN["sessions"][2]["tasks"],
        )
