"""Independent machine implementations stay outside the isolated worlds."""

import json
import unittest

from genesis2.catalog import build, PROJECTS
from genesis2.projects import construct
from genesis2.world import World
from genesis2.isolation import Refused


def binary(op):
    return f"({op} (in 0) (in 1))"


def edits():
    # Disk at 1000 with 3 four-cell buffers and a backup. Save a fourth
    # copy for the base so that mutually incompatible edits are detected.
    def choose(l, r, b):
        return f"(if (= {l} {r}) {l} (if (= {l} {b}) {r} (if (= {r} {b}) {l} {b})))"

    def repeat(body):
        return f"(do (set x0 0) (while (< x0 4) (do {body} (set x0 (+ x0 1)))))"

    backup = repeat(
        "(do "
        + " ".join(f"(put (+ {a} x0) (get (+ 1000 x0)))" for a in (1004, 1008, 1012))
        + ")"
    )
    write = "(put (+ (+ 1000 (* 4 (in 1))) (in 2)) (in 3))"
    join = repeat(
        "(put (+ 1000 x0) "
        + choose(*[f"(get (+ {a} x0))" for a in (1004, 1008, 1012)])
        + ")"
    )
    undo = repeat("(put (+ 1000 x0) (get (+ x0 (- 1012 (* 4 (in 1))))))")
    print_file = repeat("(out (get (+ x0 (+ 1000 (* 4 x1)))))")
    return f"(do (if (= (in 0) 0) (do {write} (set x1 (in 1))) (if (= (in 0) 1) {backup} (if (= (in 0) 2) {join} {undo}))) {print_file})"


def quotes():
    return """(do (set x0 (+ 1800 (in 0)))
    (out (if (= (size) 1) (get x0)
      (put x0 (if (= (size) 2) (in 1)
        (if (= (size) 3) (+ (get (+ 1800 (in 1))) (in 2))
         (- (+ (get (+ 1800 (in 2))) (get (+ 1800 (in 3)))) (get (+ 1800 (in 1))))))))))""".replace(
        "\n", " "
    )


def archive():
    # Test-only reference. Full copies are one possible solution, never assigned.
    source = """(do
        (set x0 (+ 1900 (* 32 (in 0))))
        (if (= (size) 2) (call x0)
            (if (= (size) 1)
                (while (get x0) (do (out (get x0)) (set x0 (+ x0 1))))
                (do
                    (if (> (size) 5)
                        (while (< x1 (- (size) 1)) (do (put (+ x0 x1) (in (+ x1 1))) (set x1 (+ 1 x1))))
                        (do (set x2 (+ 1900 (* 32 (in 1))))
                            (while (get (+ x2 x1))
                                (do (set x3 (get (+ x2 x1)))
                                    (if (= (size) 4)
                                        (set x3 (if (= x1 (in 2)) (in 3) x3))
                                        (do
                                            (set x4 (get (+ (+ 1900 (* 32 (in 2))) x1)))
                                            (set x5 (get (+ (+ 1900 (* 32 (in 3))) x1)))
                                            (set x3 (if (= x4 x3) x5 (if (= x5 x3) x4 (if (in 4) x5 x4))))))
                                    (put (+ x0 x1) x3)
                                    (set x1 (+ 1 x1))))))
                    (out (in 0))))))"""
    return " ".join(source.split())


PRODUCT = binary("*")
PROGRAMS = {
    "invoice": [
        f"(out {PRODUCT})",
        f"(out {PRODUCT})",
        f"(do (out {PRODUCT}) (out (+ {PRODUCT} (in 2))))",
        f"(out {PRODUCT})",
    ],
    "counter": [
        "(out (put 2500 (+ (get 2500) (in 0))))",
        "(out (put 2500 (+ (get 2500) (in 0))))",
        "(do (out (get 2500)) (out (put 2500 (+ (get 2500) (in 0)))))",
    ],
    "edits": [edits()] * 4,
    "quotes": [quotes()] * 3,
    "archive": [archive()] * 4,
}


class CatalogTests(unittest.TestCase):
    def test_independent_solutions(self):
        self.assertEqual(set(PROJECTS), set(PROGRAMS))
        for name, programs in PROGRAMS.items():
            for seed in [0, 11, 2**30]:
                obj = build(name, seed)
                self.assertEqual(obj, build(name, seed))
                self.assertNotEqual(
                    obj, build(name, seed + 1 if seed == 0 else seed - 1)
                )
                state = World()
                for i, (stage, source) in enumerate(
                    zip(obj["steps"], programs, strict=True), 1
                ):
                    with self.subTest(name=name, seed=seed, stage=i):
                        raw = json.dumps(dict(program=f"(store 0 {source})"))
                        state, r = construct(state, stage, raw, str(i))
                        self.assertTrue(r["passed"], r["error"])
                        self.assertEqual(r["probes"], len(stage["checks"]))
                        self.assertFalse(any(state.cells[1000:]))

    def test_bad_params(self):
        for name, seed in [
            ("unknown", 0),
            ("counter", True),
            ("edits", -1),
            ("invoice", 2**30 + 1),
        ]:
            with self.assertRaises(Refused):
                build(name, seed)

    def test_merge_coverage(self):
        cases = build("edits", 41)["steps"][-1]["checks"]
        self.assertEqual(
            {tuple(case[-1]["input"]) for case in cases}, {(3, 0), (3, 1), (3, 2)}
        )
        for case in cases:
            self.assertIn([2], [r["input"] for r in case])
            self.assertTrue(all(len(r["expected"]) == 4 for r in case))
        self.assertTrue(
            any(any(0 in req["input"][3:] for req in case) for case in cases)
        )

    def test_distinct_states_for_identical_request(self):
        for name in ("counter", "edits"):
            by_input = {}
            for case in build(name, 9)["steps"][-1]["checks"]:
                for request in case:
                    by_input.setdefault(tuple(request["input"]), set()).add(
                        tuple(request["expected"])
                    )
            self.assertTrue(any(len(v) > 1 for v in by_input.values()))

    def test_release_kills_nonpositive_quantity_mutant(self):
        for stage, program in zip(
            build("invoice", 7)["steps"], PROGRAMS["invoice"], strict=True
        ):
            if stage["role"] != "release":
                continue
            for excluded in ("(< (in 0) 0)", "(= (in 0) 0)"):
                mutant = f"(store 0 (if {excluded} (out 9999) {program}))"
                _, r = construct(World(), stage, json.dumps(dict(program=mutant)), "1")
                self.assertTrue(r["locked"])
                self.assertFalse(r["passed"])

    def test_opening_negative_change(self):
        for stage in build("counter", 7)["steps"][1:]:
            self.assertTrue(any(case[0]["input"][0] < 0 for case in stage["checks"]))

    def test_archive_requests(self):
        from genesis2.machine import execute

        for seed in (0, 17, 2**30):
            job = build("archive", seed)
            for i, stage in enumerate(job["steps"]):
                self.assertEqual(stage["role"], "release")
                policies = set()
                executions = 0
                differing = False
                for case in [stage["public"], *stage["checks"]]:
                    versions = {}
                    for request in case:
                        name, *rest = request["input"]
                        self.assertTrue(0 <= name < 64)
                        expected = request["expected"]
                        if len(rest) == 0:
                            self.assertEqual(expected, list(versions[name]))
                            continue
                        if len(rest) == 1:
                            response = execute(
                                versions[name].decode("ascii"), request["input"]
                            )
                            self.assertTrue(response["ok"])
                            self.assertEqual(response["output"], expected)
                            executions += 1
                            continue
                        self.assertNotIn(name, versions)
                        if len(rest) == 3:
                            old, pos, value = rest
                            copy = bytearray(versions[old])
                            self.assertNotEqual(value, copy[pos])
                            copy[pos] = value
                            versions[name] = bytes(copy)
                        elif len(rest) == 4:
                            orig, l, r, prefer = rest
                            policies.add(prefer)
                            triplets = list(
                                zip(
                                    versions[orig],
                                    versions[l],
                                    versions[r],
                                    strict=True,
                                )
                            )
                            differing |= any(len(set(t)) == 3 for t in triplets)
                            versions[name] = bytes(
                                b if a == x else a if b == x else [a, b][prefer]
                                for x, a, b in triplets
                            )
                        else:
                            self.assertTrue(5 <= len(rest) <= 30)
                            versions[name] = bytes(rest)
                        self.assertEqual(expected, [name])
                self.assertEqual(executions > 0, i >= 2)
                if i == 3:
                    self.assertEqual(policies, {0, 1})
                    self.assertTrue(differing)

    def test_archive_conflict_policy_matters(self):
        for choice in ("x4", "x5"):
            program = archive().replace("(if (in 4) x5 x4)", choice)
            job = build("archive", 1)
            raw = json.dumps(dict(program=f"(store 0 {program})"))
            _, r = construct(World(), job["steps"][-1], raw, "1")
            self.assertFalse(r["passed"])

    def test_quotes_require_history(self):
        for seed in (2, 400, 2**30):
            for index, stage in enumerate(build("quotes", seed)["steps"]):
                self.assertEqual(stage["role"], "release")
                signs = set()
                for case in stage["checks"]:
                    seen = {}
                    reads = set()
                    for r in case:
                        key, *xs = r["input"]
                        self.assertTrue(0 <= key < 128)
                        if not xs:
                            reads.add(key)
                            self.assertEqual(r["expected"], [seen[key]])
                            continue
                        self.assertNotIn(key, seen)
                        if len(xs) == 1:
                            v = xs[0]
                        elif len(xs) == 2:
                            v = seen[xs[0]] + xs[1]
                        else:
                            base, left, right = (seen[k] for k in xs)
                            v = base + (left - base) + (right - base)
                        self.assertEqual(r["expected"], [v])
                        seen[key] = v
                        signs.add((v > 0) - (v < 0))
                    self.assertGreaterEqual(len(reads), 2)
                    self.assertEqual(max(len(r["input"]) for r in case), index + 2)
                self.assertEqual(signs, {-1, 0, 1})

    def test_archive_variety(self):
        for seed in [0, 11, 2**30]:
            for i, stage in enumerate(build("archive", seed)["steps"]):
                lengths = set()
                offsets = set()
                derived = False
                for case in stage["checks"]:
                    edits = set()
                    for request in case:
                        key, *body = request["input"]
                        if len(body) >= 5:
                            lengths.add(len(body))
                        if len(body) == 3:
                            derived |= body[0] in edits
                            edits.add(key)
                            offsets.add(body[1])
                self.assertGreaterEqual(len(lengths), 4)
                self.assertIn(30, lengths)
                if i:
                    self.assertGreaterEqual(len(offsets), 4)
                if i == 1:
                    self.assertTrue(derived)

    def test_quote_lineage_matters(self):
        for seed in (0, 1, 401, 2**30):
            for phase, stage in enumerate(build("quotes", seed)["steps"]):
                queries = {}
                parents = set()
                merge_bases = set()
                for case in stage["checks"]:
                    ids = [r["input"][0] for r in case[:2]]
                    for r in case:
                        row = r["input"]
                        if len(row) == 1:
                            queries.setdefault(row[0], set()).add(tuple(r["expected"]))
                        elif len(row) == 3:
                            parents.add(ids.index(row[1]))
                        elif len(row) == 4:
                            merge_bases.add(ids.index(row[1]))
                self.assertTrue(any(len(answers) > 1 for answers in queries.values()))
                if phase:
                    self.assertEqual(parents, {0, 1})
                if phase == 2:
                    self.assertEqual(merge_bases, {0, 1})

    def test_ambiguity_and_mixed_parents(self):
        for seed in (0, 11, 401, 2**30):
            for family in ("quotes", "archive"):
                for index, stage in enumerate(build(family, seed)["steps"]):
                    answers = {}
                    mixed = False
                    for case in stage["checks"]:
                        if (
                            family == "quotes"
                            and len(
                                {r["input"][1] for r in case if len(r["input"]) == 3}
                            )
                            > 1
                        ):
                            mixed = True
                        for r in case:
                            if len(r["input"]) == 1:
                                answers.setdefault(tuple(r["input"]), set()).add(
                                    tuple(r["expected"])
                                )
                    self.assertTrue(
                        any(len(outputs) > 1 for outputs in answers.values())
                    )
                    if family == "quotes" and index == 1:
                        self.assertTrue(mixed)

    def test_cannot_ignore_quote_ancestry(self):
        # Remember the first price and use it in place of every specified parent.
        mutant = quotes().replace("(get (+ 1800 (in 1)))", "(get 3100)")
        mutant = f"(do (if (get 3101) 0 (do (put 3101 1) (put 3100 (in 1)))) {mutant})"
        raw = json.dumps(dict(program=f"(store 0 {mutant})"))
        for seed in (0, 1, 11, 401, 2**30):
            for stage in build("quotes", seed)["steps"][1:]:
                _, r = construct(World(), stage, raw, "1")
                self.assertTrue(r["locked"])
                self.assertFalse(r["passed"])
