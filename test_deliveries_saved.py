from pathlib import Path
import unittest
from genesis2 import offline, reports
from genesis2.experiments import replay_world

BASE = Path(__file__).resolve().parent / "examples"


class SavedDeliveries(unittest.TestCase):
    def test_custom_clients(self):
        for name, client in [("stdio", "stdio_demo"), ("messages", "wrapped_cli")]:
            for goal in ["creation", "record", "first"]:
                path = BASE / "adapters" / f"{goal}-{name}.jsonl"
                with self.subTest(path=path):
                    rows = []
                    result = replay_world(path, rows.append)
                    self.assertEqual(
                        result.header["identity"]["profile"]["name"], client
                    )
                    self.assertEqual(len(rows), 3)
                    if goal == "creation":
                        self.assertEqual(rows[1]["receipt"]["output"], [210])
                        self.assertEqual(
                            rows[1]["receipt"]["reused"][0]["address"], 100
                        )
                        self.assertEqual(
                            offline.call(path, 1, 1, 100, [[7, 9]])["responses"][0][
                                "output"
                            ],
                            [63],
                        )
                    else:
                        value = [21] if goal == "first" else [12, 18, 5]
                        self.assertEqual(
                            [r["receipt"]["output"] for r in rows], [value] * 3
                        )

    def test_invoice(self):
        path = BASE / "projects" / "invoice-claude.jsonl"
        result = reports.summarize(path)
        self.assertEqual(result["calls"], 11)
        self.assertEqual(result["token_cost_with_training"], 2581)
        for arm in ("empty", "inherit", "equipped"):
            item = result["arms"][arm]
            self.assertEqual(item["passed"], 3)
            self.assertEqual(item["probes_passed"], 20)
            self.assertEqual(
                item["private_entry_calls"] + item["private_prior_calls"], 0
            )
        self.assertEqual(
            [
                r["output"]
                for r in offline.call(path, 1, 1, 0, [[3, 4], [-23, 2]])["responses"]
            ],
            [[12], [-46]],
        )

    def test_counter_failure(self):
        rows = []
        path = BASE / "projects" / "counter-opencode.jsonl"
        result = reports.summarize(path, observe=rows.append)
        self.assertEqual(result["calls"], 14)
        self.assertFalse(any(row["receipt"]["committed"] for row in rows))
        self.assertEqual(sum(r["answer"]["output"] == 512 for r in rows), 4)
        self.assertEqual(
            sum(r["receipt"]["error"] == "unknown or missing operator" for r in rows),
            10,
        )

    def test_edits(self):
        path = BASE / "projects" / "edits-codex.jsonl"
        rows = []
        r = reports.summarize(path, observe=rows.append)
        self.assertEqual(r["mission"], "edits")
        self.assertEqual(r["client"], "codex")
        self.assertEqual(r["config"]["seed"], 129)
        self.assertEqual(
            {row["arm"] for row in rows}, {"build", "empty", "inherit", "equipped"}
        )
        self.assertEqual(sum(s["tasks"] for s in r["arms"].values()), 8)
        self.assertEqual(sum(s["passed"] for s in r["arms"].values()), 0)

    def test_cross_client_native_queue(self):
        for client in ("claude", "codex", "opencode", "stdio", "messages"):
            for kind in ("mixed", "explicit"):
                with self.subTest(name=client, assignment=kind):
                    parent = BASE / "native" / "creation-claude.jsonl"
                    path = BASE / "handoff" / f"{kind}-{client}.jsonl"
                    rows = []
                    result = reports.summarize(path, parent, observe=rows.append)
                    self.assertEqual(result["ancestry"], "verified")
                    self.assertEqual(result["parent"]["at"], 1)
                    self.assertEqual(result["calls"], 3)
                    self.assertIsNone(result["arms"]["open"]["passed"])
                    self.assertEqual(
                        [row["receipt"]["output"] for row in rows],
                        [[-96], [126], [-35] if kind == "explicit" else [-35, -33]],
                    )
                    for row in rows:
                        prior = row["receipt"]["reused"]
                        if kind == "mixed":
                            self.assertEqual(prior, [])
                            self.assertEqual(row["receipt"]["calls"], [])
                        else:
                            self.assertEqual(prior[0]["address"], 100)
                            self.assertEqual(
                                prior[0]["authors"], [result["parent"]["digest"] + ":1"]
                            )
                            self.assertEqual(row["program"], "(call 100)")

    def test_delivery_development_screen(self):
        from qa.delivery import verify

        result = verify(BASE / "development" / "delivery.jsonl")
        self.assertEqual(result["client"], "claude")
        self.assertEqual(
            [
                (row["public"], row["passes"], row["tokens"])
                for row in result["variants"]
            ],
            [(2, 2, 6244), (1, 0, 5131), (1, 1, 5689)],
        )
