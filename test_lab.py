import json
import tempfile
import unittest
from pathlib import Path

from genesis2 import lab
from genesis2.isolation import Refused


class TestLab(unittest.TestCase):
    def test_sandbox(self):
        with lab.Workspace("A") as w:
            for bad in (
                "@run ../a",
                "@run .git",
                "@restore -1",
                "@commit xx",
                "@save ../x\nout(3)",
            ):
                self.assertFalse(w.apply(bad, [])["ok"])
            self.assertEqual(
                w.apply("@save counter\nout(inp[0]+1)", [1])["output"], [2]
            )
            self.assertTrue(w.apply("@commit", [])["ok"])
            w.apply("@save counter\nout(7)", [1])
            self.assertTrue(w.apply("@restore 1", [])["ok"])
            self.assertEqual(w.apply("@run counter", [8])["output"], [9])
            self.assertFalse(w.apply("@save counter\nout(1//0)", [])["ok"])
            self.assertEqual(w.apply("@run counter", [8])["output"], [9])

    def test_reset(self):
        with lab.Workspace("C") as w:
            self.assertTrue(w.apply("put(1,9)", [])["ok"])
            self.assertEqual(w.apply("out(get(1))", [])["output"], [9])
            w.begin()
            self.assertEqual(w.apply("out(get(1))", [])["output"], [0])

    def test_dispatch(self):
        self.assertEqual(lab.payload("out(1)\nout(2)"), '"out(1)\\nout(2)"')
        for bad in ["", "x" * 4097, "\x1b"]:
            with self.assertRaises(Refused):
                lab.payload(bad)

    def test_end(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "new"
            events = lab.run(lab.config("fixture", jobs=12), p)
            self.assertTrue(events[-1]["complete"])
            self.assertEqual(events, lab.verify(p))
            self.assertEqual(sum(x.get("passed", False) for x in events), 36)
            with self.assertRaises(FileExistsError):
                lab.run(lab.config("fixture"), p)
            p.write_bytes(p.read_bytes()[:-16])
            with self.assertRaises(Refused):
                lab.verify(p)

    def test_subscription(self):
        for val in [False, 0, 1e30, float("nan")]:
            with self.assertRaises(Refused):
                lab.Subscription(val, 2)


class WatchTest(unittest.TestCase):
    def test_feed(self):
        import urllib.request as web

        from genesis2.watch import Watch

        with Watch() as w:
            w.emit(dict(kind="start"))
            self.assertIn(b"Content-Security-Policy", web.urlopen(w.url).read())
            self.assertEqual(
                json.load(web.urlopen(w.url + "events")), [dict(kind="start")]
            )
            for req in [
                web.Request(w.url + "events", headers={"Host": "localhost"}),
                web.Request(
                    w.url + "events", headers={"Origin": "https://example.org"}
                ),
                web.Request(w.url + "events", data=b"bad"),
                web.Request(w.url + "events?extra"),
            ]:
                with self.assertRaises(web.HTTPError) as error:
                    web.urlopen(req)
                error.exception.close()


class Response(unittest.TestCase):
    def test_response(self):
        from genesis2.labclient import cli_program

        self.assertEqual(
            cli_program('  ```json\n{"program":"out(2)"}\n```  '), "out(2)"
        )
        for value in [
            '{"program":"out(2)","program":"out(3)"}',
            "oops",
            "[]",
            "",
            "out(5)",
            '{"program":""}',
        ]:
            self.assertEqual(cli_program(value), "!invalid-response")


class Limits(unittest.TestCase):
    def test_costs(self):
        for mode, i, n, cost, budget in [
            ("subscription", 4, 100, 0, 1),
            ("opus", 0, 0, 0, 0.2),
            ("opus", 41985, 1, 0.16796, 0.3),
            ("opus", 2, 4097, 0.081948, 0.2),
            ("opus", 2, 3, 0.000068, 0.02),
            ("local", 300, 8193, 0, 0),
        ]:
            with self.subTest(mode=mode, i=i, n=n), self.assertRaises(Refused):
                lab.usage(
                    dict(program="out(3)", input=i, output=n, usd=cost), mode, budget
                )

    def test_flags(self):
        from unittest.mock import patch

        for pair in [
            ["--mode", "fixture"],
            ["--budget", "1", "--budget", "5"],
            ["--jo", "3"],
        ]:
            with (
                patch(
                    "sys.argv",
                    ["lab", "run", "example", "--mode", "fixture", "--dry-run", *pair],
                ),
                self.assertRaises(Refused),
            ):
                lab.main()

    def test_delayed(self):
        from contextlib import nullcontext
        from unittest.mock import Mock, patch

        from genesis2.broker import lock

        provider = Mock()
        now = [0.0]

        def slow(d, lock, task, decide, apply):
            now[0] += 4
            return decide()

        meta = lab.config(
            "subscription",
            lock=lock("claude", "sha256:" + "c" * 64),
            arms="B",
            hours=0.001,
            budget=0.1,
        )
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(lab, "policy", return_value=provider),
            patch.object(lab, "exchange", side_effect=slow),
            patch.object(lab, "Docker", return_value=nullcontext()),
            patch.object(lab, "monotonic", side_effect=lambda: now[0]),
        ):
            with self.assertRaises(Refused):
                lab.run(meta, Path(tmp) / "late")
            provider.complete.assert_not_called()


class History(unittest.TestCase):
    def test_ledger(self):
        from genesis2 import labjobs

        for seed in (1, 55, 1703):
            jobs = labjobs.history(seed)
            self.assertEqual(len(jobs), 9)
            original = jobs[0][0][1][0]
            self.assertEqual(jobs[3][0][1], [original])
            self.assertEqual(
                jobs[5][0][1], [jobs[1][0][1][0] + jobs[2][0][1][0] - original]
            )
            self.assertEqual(jobs[-1][0][1], [original, jobs[5][0][1][0]])
            with lab.Workspace("B") as w:
                for suite in jobs:
                    row = lab.evaluate(w, labjobs.LEDGER, suite)
                    self.assertTrue(row["passed"], row["error"])

    def test_cost(self):
        with self.assertRaises(Refused):
            lab.usage(
                dict(program="out(2)", input=4000, output=1, usd=0.01602), "opus", 0.087
            )

    def test_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "history"
            events = lab.run(lab.config("fixture", history=True, arms="B", jobs=9), p)
            self.assertEqual(lab.verify(p), events)
            self.assertEqual(sum(x.get("passed", False) for x in events), 9)
            self.assertFalse(events[-2]["blank_public"])
