"""Check the frozen three-seed study without an engine, client or model."""

from collections import Counter
import hashlib
import json
from pathlib import Path
import unittest

from genesis2 import objectives, reports
from genesis2.machine import execute
from genesis2.transport import encode
from test_objectives import SUBMISSIONS


ROOT = Path(__file__).parent / "examples" / "holdout"
SEEDS = (443, 907, 1559)
COMMIT = "1e6011995c1b669fa43d3f9acbd71b0898adc9e8"
ARCHIVE = "5e07cf887dc86e9853302cfad8927d72fb0f1a4c1aa2ead12620b3fb458f08a9"
PLAN = "fd5bd05c930db5fa563ffe6251bbb1a1040668100ae45eab78accbf84f0b2199"
DRIVER = "4c4fc92ad019e62859611c2aa466fcee6a7b1828c4e1b426b1ae99fc64cbe911"
WEIGHTS = "500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41"


def load(path):
    return json.loads((ROOT / path).read_bytes())


def longest(values):
    """Independent exhaustive oracle. Tie breaks on the smallest start."""
    level, *samples = values
    runs = [(0, 1)]
    for start in range(len(samples)):
        for stop in range(start + 1, len(samples) + 1):
            if min(samples[start:stop]) >= level:
                runs.append((stop - start, -start))
    length, neg_start = max(runs)
    return [length, -neg_start]


class FrozenStudy(unittest.TestCase):
    def test_design(self):
        launch = load("launch.json")
        self.assertEqual(
            hashlib.sha256((ROOT / "launch.json").read_bytes()).hexdigest(), PLAN
        )
        self.assertEqual(load("started.json")["plan"], PLAN)
        design = launch["identity"]
        self.assertEqual(design["commit"], COMMIT)
        self.assertEqual(design["sha256"], ARCHIVE)
        self.assertEqual(design["driver"], DRIVER)
        self.assertEqual(design["seeds"], list(SEEDS))
        self.assertEqual(
            {p.stem for p in ROOT.glob("*.jsonl")}, {str(n) for n in SEEDS}
        )
        for seed, args in zip(SEEDS, launch["commands"], strict=True):
            self.assertEqual(args[0], "run")
            self.assertEqual(Path(args[2]).name, f"{seed}.jsonl")
            self.assertEqual(
                args[3:],
                (
                    f"--mission holdout --seed {seed} --worlds 1 --workers 1 "
                    "--generations 1 --tries 2 --reference diagnostic "
                    "--model qwen3:8b --budget 10"
                ).split(),
            )
            dry = load(f"{seed}-dry.json")
            self.assertEqual(dry["max_calls"], 10)
            self.assertEqual(dry["max_generated_tokens"], 5120)
            self.assertFalse(dry["engine_checked"])

    def test_cases(self):
        for seed in SEEDS:
            raw = (ROOT / f"{seed}.jsonl").read_bytes()
            header = json.loads(raw.splitlines()[0])["event"]
            self.assertEqual(header["mission"], objectives.build("holdout", seed))
            client = encode(header["identity"]) + b"\n"
            self.assertEqual(
                hashlib.sha256(client).hexdigest(),
                load("launch.json")["identity"]["client"],
            )
            count, trailing, transfer = header["mission"]["steps"]
            level, *xs = count["input"]
            self.assertEqual(count["expected"], [sum(x >= level for x in xs)])
            level, *xs = trailing["input"]
            length = next((i for i, x in enumerate(reversed(xs)) if x < level), len(xs))
            self.assertEqual(trailing["expected"], [length])
            self.assertEqual(len(transfer["checks"]), 8)
            for case in [transfer, *transfer["checks"]]:
                self.assertEqual(longest(case["input"]), case["expected"])

    def test_read_only_positive_control(self):
        # Operator fixtures predate this study. Never dispatch these to the model.
        for seed in SEEDS:
            steps = objectives.build("holdout", seed)["steps"]
            for program, step in zip(SUBMISSIONS["holdout"], steps, strict=True):
                for case in [step, *step.get("checks", [])]:
                    receipt = execute(program, case["input"])
                    self.assertTrue(receipt["ok"])
                    self.assertEqual(receipt["output"], case["expected"])
                    self.assertFalse(receipt["touched"])

    def test_results(self):
        totals = Counter()
        errors = Counter()
        repeated = 0
        for seed in SEEDS:
            path = ROOT / f"{seed}.jsonl"
            status = load(f"{seed}-status.json")
            self.assertEqual((status["code"], status["verify"]), (0, 0))
            self.assertEqual(
                hashlib.sha256(path.read_bytes()).hexdigest(), status["sha256"]
            )
            rows = []
            r = reports.summarize(path, observe=rows.append)
            self.assertEqual(r["client"], "claude")
            self.assertEqual(r["prompt_version"], 3)
            self.assertEqual(r["driver"], DRIVER)
            self.assertEqual(r["model_digest"], WEIGHTS)
            self.assertEqual(r["mission"], "holdout")
            self.assertEqual(r["image"], load(f"{seed}-dry.json")["image"])
            self.assertEqual(
                r["config"],
                dict(seed=seed, worlds=1, workers=1, generations=1, tries=2, budget=10),
            )
            self.assertEqual(r["ancestry"], "root")
            self.assertEqual(r["calls"], len(rows))
            self.assertEqual(set(r["arms"]), {"train", "empty", "inherit", "equipped"})
            self.assertEqual(
                r["token_cost_with_training"],
                r["arms"]["train"]["tokens"] + r["arms"]["inherit"]["tokens"],
            )
            matched = {}
            first = {}
            self.assertEqual(r["worlds"][0]["occupied"], 0)
            for e in rows:
                a = e["answer"]
                errors[e["receipt"]["error"], a["output"] == 512] += 1
                if e["arm"] in ("empty", "inherit"):
                    matched[e["arm"], e["turn"]] = (
                        a["task_sha256"],
                        a["raw"],
                        a["seed"],
                    )
                key = (e["arm"], e["step"])
                if e["turn"] == 1:
                    first[key] = a["raw"]
                else:
                    repeated += int(first[key] == a["raw"])
            for turn in (1, 2):
                self.assertEqual(matched["inherit", turn], matched["empty", turn])
            for arm, stats in r["arms"].items():
                batch = [e for e in rows if e["arm"] == arm]
                self.assertEqual(stats["tasks"], 2 if arm == "train" else 1)
                self.assertEqual(stats["attempts"], len(batch))
                self.assertEqual(
                    stats["tokens"],
                    sum(e["answer"]["input"] + e["answer"]["output"] for e in batch),
                )
                checks = [c for e in batch for c in e["receipt"]["checks"]]
                self.assertEqual(stats["probes"], len(checks))
                self.assertEqual(
                    stats["probes_passed"], sum(c["passed"] for c in checks)
                )
                for e in batch:
                    self.assertTrue(e["answer"]["proof"]["removed"])
                    self.assertLessEqual(e["answer"]["output"], 512)
                for field in (
                    "attempts",
                    "passed",
                    "input_tokens",
                    "output_tokens",
                    "fuel",
                    "tokens",
                    "probes",
                    "prior_calls",
                    "private_prior_calls",
                    "commits",
                ):
                    totals[arm, field] += stats[field]
        self.assertEqual(
            errors,
            {
                ("unknown or missing operator", False): 17,
                ("invalid wire JSON", True): 13,
            },
        )
        self.assertEqual(repeated, 12)
        expected = {
            "train": (12, 6289, 840),
            "inherit": (6, 4181, 3072),
            "empty": (6, 4181, 3072),
            "equipped": (6, 4000, 1130),
        }
        for arm, (calls, inputs, outputs) in expected.items():
            self.assertEqual(totals[arm, "attempts"], calls)
            self.assertEqual(totals[arm, "input_tokens"], inputs)
            self.assertEqual(totals[arm, "output_tokens"], outputs)
            self.assertEqual(totals[arm, "tokens"], inputs + outputs)
            for field in (
                "passed",
                "fuel",
                "probes",
                "prior_calls",
                "private_prior_calls",
                "commits",
            ):
                self.assertEqual(totals[arm, field], 0)
