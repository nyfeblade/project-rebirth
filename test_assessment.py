"""An operator oracle must never modify or retroactively grade an open session."""

from copy import deepcopy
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
