"""An operator oracle must never modify or retroactively grade an open session."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from genesis2 import assessment, interactive, series
from genesis2.evidence import write_object, digest
from genesis2.transport import encode
from genesis2.isolation import Refused
from test_series import synthetic, header, PLAN, ACTIONS
from genesis2.evidence import Writer

ROOT = Path(__file__).resolve().parent / "examples"
TICKETS = ROOT / "agenda" / "tickets-claude.jsonl"
REVERSE = ROOT / "agenda" / "reverse-claude.jsonl"
INSTALL = ROOT / "series" / "explicit"
FREE = ROOT / "series" / "free"


def expect(*values):
    return dict(output=list(values), checks=[])


def sheet(source):
    obj = assessment.rubric(source)
    for session in obj["sessions"]:
        for item in session:
            item["expect"] = expect(*item["input"][::-1])
    obj["sessions"][0][0]["expect"] = None
    return obj


class Template(unittest.TestCase):
    def test_precommit(self):
        for source, kind, record in (
            (ROOT / "tickets.json", "queue", TICKETS),
            (ROOT / "series" / "explicit.json", "plan", INSTALL),
            (ROOT / "series" / "free.json", "plan", FREE),
        ):
            self.assertEqual(
                assessment.rubric(source, kind=kind), assessment.rubric(record)
            )
        obj = assessment.rubric(ROOT / "native" / "creation-claude.jsonl")
        self.assertEqual(obj["version"], 1)
        self.assertEqual(len(obj["sessions"]), 1)
        self.assertEqual(len(obj["sessions"][0]), 3)
        self.assertEqual(obj["sessions"][0][0], obj["sessions"][0][2])
        for item in obj["sessions"][0]:
            self.assertIsNone(item["expect"])
            self.assertEqual(set(item), {"goal", "input", "expect"})
        obj["sessions"][0][0]["expect"] = expect()
        self.assertIsNone(obj["sessions"][0][2]["expect"])

    def test_template_validation(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "plan"
            for i, plan in enumerate(
                [
                    dict(PLAN, version=True),
                    dict(PLAN, sessions=[]),
                    dict(
                        PLAN,
                        sessions=[
                            PLAN["sessions"][0],
                            dict(PLAN["sessions"][1], steps=1),
                        ],
                    ),
                ]
            ):
                source = path.with_name(str(i))
                write_object(source, plan)
                with self.assertRaises(Refused):
                    assessment.rubric(source, kind="plan")
        with self.assertRaises(Refused):
            assessment.rubric(TICKETS, kind="queue")
        with self.assertRaises(Refused):
            assessment.rubric(INSTALL, parent=TICKETS)
        with self.assertRaises(Refused):
            assessment.rubric(TICKETS, kind="other")
        with self.assertRaises(Refused):
            assessment.rubric(ROOT / "histories" / "archive-claude.jsonl")

    def test_reject_unbound_or_unscored(self):
        obj = sheet(REVERSE)
        bad = [
            dict(obj, version=True),
            dict(obj, other=3),
            dict(obj, sessions=[]),
            assessment.rubric(REVERSE),
        ]
        for injected in (
            dict(input=[1]),
            dict(goal="Foreign"),
            dict(expect=False),
            dict(expect=expect(True)),
            dict(expect=expect(2**31)),
            dict(expect=expect(*([1] * 257))),
            dict(expect=dict(output=[])),
            dict(extra=1),
        ):
            candidate = deepcopy(obj)
            candidate["sessions"][0][2].update(injected)
            bad.append(candidate)
        for invalid in (
            [{}],
            [dict(input=[-5, 4, 7], output=[])],
            [dict(input=[1], output=[]), dict(input=[1], output=[9])],
            [dict(input=[True], output=[])],
            [dict(input=[1] * 33, output=[])],
            [dict(input=[n], output=[]) for n in range(17)],
        ):
            candidate = deepcopy(obj)
            candidate["sessions"][0][1]["expect"]["checks"] = invalid
            bad.append(candidate)
        for i, candidate in enumerate(bad):
            with self.subTest(i=i), self.assertRaises(Refused):
                assessment.assess(REVERSE, candidate)


class Outcomes(unittest.TestCase):
    def test_declaration_is_not_a_score(self):
        obj = assessment.rubric(TICKETS)
        for item, n in zip(obj["sessions"][0], (84, -36, 77)):
            item["expect"] = expect(n)
        result = assessment.assess(TICKETS, obj)
        self.assertEqual(result["rubric_digest"], digest(encode(obj)))
        self.assertEqual(result["digest"], interactive.replay(TICKETS).digest)
        self.assertEqual(result["status"], "Assessed")
        self.assertEqual(result["totals"]["matched"], 0)
        self.assertEqual([r["output"] for r in result["jobs"]], [[], [], []])
        self.assertEqual([r["status"] for r in result["jobs"]], ["mismatch"] * 3)
        self.assertEqual(result["totals"]["tokens"], 1706)
        self.assertTrue(all(r["exposure"] == "choice" for r in result["jobs"]))

    def test_interleaving(self):
        obj = sheet(REVERSE)
        obj["sessions"][0][0]["expect"] = expect(1, 3, 8)
        result = assessment.assess(REVERSE, obj)
        rows = result["jobs"]
        self.assertEqual([r["attempts"] for r in rows], [3, 2, 1])
        self.assertEqual([r["action"] for r in rows], [None, 5, 3])
        self.assertEqual(
            [r["status"] for r in rows], ["unfinished", "mismatch", "mismatch"]
        )
        self.assertEqual([r["earlier_match"] for r in rows], [True, True, False])
        self.assertEqual(result["totals"]["calls"], 6)
        self.assertEqual(result["totals"]["matched"], 0)

    def test_two_complete_series(self):
        for path in (INSTALL, FREE):
            obj = sheet(path)
            result = assessment.assess(path, obj)
            self.assertEqual(result["digest"], series.replay(path)["digest"])
            self.assertEqual(result["ancestry"], "series")
            self.assertEqual(result["totals"]["scored"], 7)
            self.assertEqual(result["totals"]["matched"], 7)
            self.assertEqual(result["totals"]["calls"], 10 if path == INSTALL else 8)
            self.assertEqual(result["jobs"][0]["status"], "unscored")
            self.assertEqual(
                [r["session"] for r in result["jobs"]], [1, 1, 1, 2, 3, 4, 5, 6]
            )
            self.assertEqual(
                [r["job"] for r in result["jobs"]], [1, 2, 3, 1, 1, 1, 1, 1]
            )
            self.assertEqual(
                result["totals"]["tokens"], 6132 if path == INSTALL else 4431
            )

    def test_parent_proof(self):
        path = INSTALL / "002.jsonl"
        parent = INSTALL / "001.jsonl"
        obj = assessment.rubric(path)
        obj["sessions"][0][0]["expect"] = expect(9, 8, 2)
        self.assertEqual(assessment.assess(path, obj)["ancestry"], "unconfirmed")
        self.assertEqual(
            assessment.assess(path, obj, parent=parent)["ancestry"], "verified"
        )
        with self.assertRaises(Refused):
            assessment.assess(path, obj, parent=FREE / "001.jsonl")

    def test_unstarted_and_fixed_fault(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            plan = deepcopy(PLAN)
            plan["sessions"][1]["steps"] = 2
            meta = header(plan)
            parent = None
            with Writer(folder / series.INDEX) as writer:
                writer.put(meta)
                for n, (slot, actions) in enumerate(
                    zip(
                        series.slots(meta),
                        [ACTIONS[0], ACTIONS[1][:1] * 2, [dict(program="(/ 1 0)")]],
                    ),
                    1,
                ):
                    sig, parent = synthetic(
                        series.location(folder, n), slot | dict(parent=parent), actions
                    )
                    writer.put(dict(index=n, digest=sig))
                writer.commit()
            obj = assessment.rubric(folder)
            for group in obj["sessions"]:
                for item in group:
                    item["expect"] = expect()
            rows = assessment.assess(folder, obj)["jobs"]
            self.assertEqual(
                [r["status"] for r in rows],
                ["match", "unstarted", "unfinished", "unfinished"],
            )
            self.assertEqual([r["attempts"] for r in rows], [1, 0, 2, 1])
            self.assertEqual([r["commits"] for r in rows], [1, 0, 0, 0])


class Dependence(unittest.TestCase):
    def test_same_answers_different_mechanisms(self):
        for path in (INSTALL, FREE):
            expected = sheet(path)
            for group in expected["sessions"]:
                for item in group:
                    if item["expect"] is not None:
                        item["expect"]["checks"] = [
                            dict(input=[9, -11, 70], output=[70, -11, 9]),
                            dict(input=[0, 1, 2], output=[2, 1, 0]),
                        ]
            result = assessment.assess(path, expected)
            totals = result["totals"]
            self.assertEqual(totals["checks"], 14)
            self.assertEqual(totals["tested"], 14)
            self.assertEqual(totals["passed"], 14)
            self.assertEqual(totals["requires_memory"], 7 if path == INSTALL else 0)
            self.assertEqual(
                totals["check_requires_memory"], 14 if path == INSTALL else 0
            )
            self.assertEqual(totals["prior_calls"], 7 if path == INSTALL else 0)
            self.assertEqual(
                totals["check_fuel"], 14 * (144 if path == INSTALL else 10)
            )
            self.assertEqual(
                totals["blank_fuel"], sum(r["blank_fuel"] for r in result["jobs"])
            )
            self.assertIsNone(result["jobs"][0]["blank"])
            for job in result["jobs"][1:]:
                self.assertEqual(job["blank"]["match"], path == FREE)
                self.assertEqual(job["blank"]["ok"], path == FREE)
                self.assertEqual(job["checks"][1]["original"]["output"], [2, 1, 0])
                self.assertEqual(job["checks"][1]["blank"]["match"], path == FREE)

    def test_probes_use_fresh_copies_of_pre_action_memory(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "run"
            first = next(series.slots(header()))
            program = "(do (out (+ (get 22) (in 0))) (put 22 100))"
            synthetic(
                path,
                first,
                [
                    dict(program="(put 22 16)", finish=False),
                    dict(program=program, finish=True),
                ],
            )
            before = path.read_bytes()
            obj = assessment.rubric(path)
            item = obj["sessions"][0][0]
            item["expect"] = dict(
                output=[71],
                checks=[
                    dict(input=[3], output=[19]),
                    dict(input=[0], output=[16]),
                    dict(input=[], output=[]),
                ],
            )
            result = assessment.assess(path, obj)
            self.assertEqual(result["totals"]["matched"], 1)
            self.assertEqual(result["totals"]["passed"], 2)
            self.assertEqual(result["totals"]["prior_calls"], 0)
            job = result["jobs"][0]
            self.assertEqual(job["blank"]["output"], [55])
            self.assertEqual(
                [c["original"]["output"] for c in job["checks"]], [[19], [16], []]
            )
            self.assertFalse(job["checks"][-1]["original"]["match"])
            self.assertEqual(result, assessment.assess(path, obj))
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(interactive.replay(path).worlds[0].cells[22], 100)

    def test_no_selection_and_mismatch(self):
        obj = sheet(REVERSE)
        for item in obj["sessions"][0]:
            item["expect"] = dict(
                output=[0], checks=[dict(input=[0, 0, 0], output=[0, 0, 0])]
            )
        result = assessment.assess(REVERSE, obj)
        totals = result["totals"]
        self.assertEqual(
            (totals["checks"], totals["tested"], totals["passed"]), (3, 2, 0)
        )
        self.assertEqual(result["jobs"][0]["requested"], 1)
        self.assertEqual(result["jobs"][0]["checks"], [])
        self.assertIsNone(result["jobs"][0]["blank"])
        self.assertFalse(result["jobs"][1]["blank"]["match"])
        self.assertEqual(totals["requires_memory"], 0)

    def test_max_analysis_budget(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            slot = PLAN["sessions"][-1]
            meta = header(dict(PLAN, sessions=[slot] * 17))
            parent = None
            with Writer(folder / series.INDEX) as writer:
                writer.put(meta)
                for n, s in enumerate(series.slots(meta), 1):
                    sig, parent = synthetic(
                        series.location(folder, n),
                        s | dict(parent=parent),
                        [dict(program="(out (in 0))")],
                    )
                    writer.put(dict(index=n, digest=sig))
                writer.commit()
            obj = assessment.rubric(folder)
            for group in obj["sessions"]:
                group[0]["expect"] = dict(
                    output=[55], checks=[dict(input=[i], output=[i]) for i in range(16)]
                )
            with self.assertRaises(Refused):
                assessment.assess(folder, obj)
            obj["sessions"][-1][0]["expect"]["checks"] = []
            self.assertEqual(assessment.assess(folder, obj)["totals"]["passed"], 256)


class Published(unittest.TestCase):
    def test_complete_rubrics(self):
        for path in (INSTALL, FREE):
            source = ROOT / "rubrics" / f"{path.name}.json"
            obj = json.loads(source.read_text())
            result = assessment.assess(path, obj)
            stats = result["totals"]
            self.assertEqual(stats["matched"], 7)
            self.assertEqual(stats["tested"], 14)
            self.assertEqual(stats["passed"], 14)
            self.assertEqual(
                stats["check_requires_memory"], 14 if path == INSTALL else 0
            )
        obj = json.loads((ROOT / "rubrics" / "reversal.json").read_text())
        result = assessment.assess(REVERSE, obj)
        self.assertEqual(result["totals"]["matched"], 0)
        self.assertTrue(result["jobs"][1]["earlier_match"])
        self.assertEqual(result["totals"]["passed"], 0)
