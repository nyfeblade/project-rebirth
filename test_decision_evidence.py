"""Verify entire development panels. Empty controls can beat equipped arms."""

from pathlib import Path
import unittest
import json
from genesis2 import experiments, opportunities, reports
from genesis2.machine import execute

ROOT = Path(__file__).resolve().parent / "examples"


class Decisions(unittest.TestCase):
    def test_queues(self):
        clients = dict(
            claude="claude",
            codex="codex",
            opencode="opencode",
            pi="pi",
            messages="wrapped_cli",
            stdio="stdio_demo",
        )
        for name in ["independent", "installation"]:
            expected = json.loads((ROOT / (name + ".json")).read_text())
            first = None
            for profile, identifier in clients.items():
                with self.subTest(name=name, profile=profile):
                    path = ROOT / "decisions" / f"{name}-{profile}.jsonl"
                    rows = []
                    r = reports.summarize(path, observe=rows.append)
                    self.assertEqual(r["client"], identifier)
                    self.assertEqual(r["format"], "genesis-tools-v3")
                    self.assertEqual(r["model"], "qwen3:8b")
                    self.assertEqual(r["prompt_version"], 3)
                    self.assertEqual(
                        r["config"],
                        dict(seed=781, steps=10, self_direction=True, queue=expected),
                    )
                    self.assertIsNone(r["arms"]["open"]["passed"])
                    comparable = [
                        (x["answer"]["raw"], x["receipt"], x["finish"], x["step"])
                        for x in rows
                    ]
                    if first is None:
                        first = comparable
                    self.assertEqual(first, comparable)
                    if name == "independent":
                        self.assertEqual(
                            r["session"],
                            dict(
                                goals=3,
                                declared=3,
                                actions=3,
                                unstarted=0,
                                reason="declared",
                            ),
                        )
                        self.assertEqual(r["arms"]["open"]["writes"], 0)
                        self.assertEqual(
                            [x["receipt"]["output"] for x in rows],
                            [[30], [-27], [48, 1]],
                        )
                    else:
                        self.assertEqual(
                            r["session"],
                            dict(
                                goals=3,
                                declared=2,
                                actions=10,
                                unstarted=1,
                                reason="limit",
                            ),
                        )
                        self.assertEqual(len({x["program"] for x in rows[:9]}), 1)
                        self.assertEqual(
                            sum(len(x["receipt"]["changed"]) for x in rows[1:9]), 0
                        )
                        self.assertEqual(r["arms"]["open"]["writes"], 549)
                        self.assertEqual(
                            rows[9]["receipt"]["reused"][0]["authors"], ["9"]
                        )
                        self.assertEqual(rows[9]["receipt"]["output"], [-27, 0])

    def test_goal_framing(self):
        for family in ("price", "reverse"):
            for frame in ("setup", "handoff", "prescribed"):
                for limit in (12, 4096):
                    label = f"{family}_{frame}_{limit}"
                    with self.subTest(case=label):
                        path = ROOT / "framing" / f"{label}.jsonl"
                        actual = reports.summarize(path)
                        self.assertEqual(actual["client"], "codex")
                        self.assertEqual(actual["mission"], label)
                        self.assertEqual(actual["calls"], 7)
                        self.assertEqual(
                            actual["config"],
                            dict(
                                worlds=1,
                                generations=1,
                                workers=1,
                                tries=1,
                                seed=405,
                                budget=7,
                            ),
                        )
                        rows = opportunities.assess(path)
                        expected = [2, 2, 2]
                        if frame == "prescribed":
                            expected = [0, 2, 0] if family == "price" else [2, 0, 2]
                        elif frame == "handoff" and family == "reverse":
                            expected = [0, 0, 2]
                        if limit == 12:
                            expected = [0, 0, 0]
                        for arm, score in zip(
                            ["inherit", "empty", "equipped"], expected, strict=True
                        ):
                            scores = rows["arms"][arm]
                            self.assertEqual(scores["passed"], score)
                            self.assertEqual(scores["used"], 0)
                            capable = arm == "equipped" or (
                                arm == "inherit"
                                and frame == "prescribed"
                                and family == "reverse"
                            )
                            self.assertEqual(scores["available"], 2 if capable else 0)
                        if frame == "prescribed":
                            memory = experiments.checkpoint(path, 0, 1)["snapshot"][
                                "cells"
                            ]
                            output = execute("(call 100)", [-9, 2], memory)["output"]
                            self.assertEqual(
                                output, [112] if family == "price" else [2, -9]
                            )
