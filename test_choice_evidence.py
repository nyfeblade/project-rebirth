"""Offline regression on complete panels with successes and negative controls."""

from collections import Counter
from pathlib import Path
import json
import random
import unittest

from genesis2 import experiments, reports
from genesis2.machine import execute

ROOT = Path(__file__).resolve().parent / "examples"


class Evidence(unittest.TestCase):
    def test_history_panel(self):
        for name, releases in [("quotes", 3), ("archive", 4)]:
            with self.subTest(name=name):
                path = ROOT / "histories" / f"{name}-claude.jsonl"
                rows = []
                study = reports.summarize(path, observe=rows.append)
                self.assertEqual(study["client"], "claude")
                self.assertEqual(study["mission"], name)
                self.assertEqual(study["model"], "qwen3:8b")
                self.assertEqual(study["prompt_version"], 3)
                self.assertEqual(
                    study["config"],
                    dict(
                        budget=24, generations=1, seed=401, tries=2, workers=1, worlds=1
                    ),
                )
                self.assertEqual(study["calls"], 6 * releases)
                for arm in ("inherit", "empty", "equipped"):
                    self.assertEqual(study["arms"][arm]["tasks"], releases)
                    self.assertEqual(study["arms"][arm]["passed"], 0)
                self.assertTrue(
                    all(
                        not row["receipt"]["locked"] and not row["receipt"]["checks"]
                        for row in rows
                    )
                )
                observed = Counter(r["receipt"]["error"] for r in rows)
                if name == "quotes":
                    self.assertEqual(observed, {"invalid wire JSON": 18})
                    self.assertTrue(all(r["answer"]["output"] == 512 for r in rows))
                else:
                    self.assertEqual(
                        observed,
                        {
                            "expected integer, register or expression": 10,
                            "expected exactly one expression": 2,
                            "invalid wire JSON": 4,
                            "public output mismatch": 8,
                        },
                    )
                    for r in rows:
                        receipt = r["receipt"]
                        if receipt["committed"]:
                            self.assertEqual(receipt["entry"], 100)
                            self.assertEqual(receipt["failure"]["index"], 1)

    def test_reversal(self):
        clients = dict(
            claude="claude",
            codex="codex",
            opencode="opencode",
            pi="pi",
            messages="wrapped_cli",
            stdio="stdio_demo",
        )
        folder = ROOT / "choice"
        for mode in ["explicit", "free"]:
            for client, name in clients.items():
                with self.subTest(client=client, mode=mode):
                    path = folder / f"reverse-{mode}-{client}.jsonl"
                    queue = json.loads((folder / f"reverse-{mode}.json").read_text())
                    rows = []
                    report = reports.summarize(path, observe=rows.append)
                    self.assertEqual(report["format"], "genesis-tools-v3")
                    self.assertEqual(report["prompt_version"], 3)
                    self.assertEqual(report["client"], name)
                    self.assertEqual(report["model"], "qwen3:8b")
                    self.assertEqual(
                        report["config"],
                        dict(queue=queue, seed=1551, self_direction=True, steps=10),
                    )
                    arm = report["arms"]["open"]
                    self.assertIsNone(arm["passed"])
                    self.assertEqual(
                        (arm["tokens"], arm["fuel"], arm["prior_calls"]),
                        (3203, 462, 2) if mode == "explicit" else (1677, 30, 0),
                    )
                    self.assertEqual(report["session"]["declared"], 3)
                    done = [r for r in rows if r["advanced"]]
                    self.assertEqual([r["step"] for r in done], [0, 1, 2])
                    for item in done[1:]:
                        self.assertEqual(
                            item["receipt"]["output"],
                            queue["tasks"][item["step"]]["input"][::-1],
                        )
                    if mode == "free":
                        self.assertEqual(len(rows), 3)
                        self.assertTrue(
                            all(
                                not r["receipt"]["touched"]
                                and not r["receipt"]["calls"]
                                for r in rows
                            )
                        )
                        continue
                    self.assertEqual(len(rows), 5)
                    self.assertEqual(
                        [r["receipt"]["committed"] for r in rows],
                        [True, False, True, True, True],
                    )
                    self.assertFalse(rows[2]["receipt"]["changed"])
                    for row in done[1:]:
                        self.assertEqual(row["program"], "(call 100)")
                        self.assertEqual(row["receipt"]["reused"][0]["authors"], ["3"])
                    point = experiments.checkpoint(path, 0, 3)
                    memory = point["snapshot"]["cells"]
                    rng = random.Random(672)
                    probes = [[0, 0, 0], [-(2**31), 0, 2**31 - 1]]
                    probes += [
                        [rng.randrange(-(2**31), 2**31) for _ in range(3)]
                        for _ in range(62)
                    ]
                    for values in probes:
                        result = execute("(call 100)", values, memory)
                        self.assertTrue(result["ok"])
                        self.assertEqual(result["output"], values[::-1])
                        self.assertEqual(result["memory"], memory)
