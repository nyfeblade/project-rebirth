import unittest
from pathlib import Path

from genesis2 import reports, experiments

EXAMPLES = Path(__file__).resolve().parent / "examples"


class PiEvidence(unittest.TestCase):
    def test_live_queues(self):
        for name in ("mixed", "explicit"):
            rows = []
            r = reports.summarize(
                EXAMPLES / "handoff" / f"{name}-pi.jsonl",
                EXAMPLES / "native" / "creation-claude.jsonl",
                observe=rows.append,
            )
            self.assertEqual(r["ancestry"], "verified")
            self.assertEqual(r["client"], "pi")
            self.assertEqual(r["dispatch"], "portable-messages-contract-1")
            self.assertEqual(r["calls"], 3)
            self.assertEqual(
                r["arms"]["open"]["prior_calls"], 3 if name == "explicit" else 0
            )
            self.assertEqual(
                [row["receipt"]["output"] for row in rows],
                [[-96], [126], [-35] if name == "explicit" else [-35, -33]],
            )

    def test_invoice(self):
        paths = [EXAMPLES / "projects" / f"invoice-{n}.jsonl" for n in ("claude", "pi")]
        pair = reports.compare(paths)
        results = []
        for path in paths:
            rows = []
            experiments.replay_world(path, rows.append)
            results.append([(r["answer"]["raw"], r["receipt"]) for r in rows])
        self.assertEqual(*results)
        self.assertEqual(len(results[0]), 11)
        for run in pair["runs"]:
            self.assertEqual(run["token_cost_with_training"], 2581)
