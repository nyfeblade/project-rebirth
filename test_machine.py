"""Genesis integer machine acceptance, adversarial and reference-model checks."""

import hashlib
import json
import random
import unittest

from genesis2.machine import CELLS, FUEL, execute

LO, HI = -(2**31), 2**31 - 1


class Machine(unittest.TestCase):
    def run_ok(self, source, inputs=(), memory=None):
        r = execute(source, inputs, memory)
        self.assertTrue(r["ok"], r["error"])
        self.assertEqual(r["error"], "")
        self.assertIn(r["fuel"], range(1, FUEL + 1))
        return r

    def test_zero_and_reset(self):
        self.assertEqual((CELLS, FUEL), (4096, 20000))
        r = self.run_ok("(do (set x255 7) (out x0) (out x255) (put 4095 11))")
        self.assertEqual(r["value"], 11)
        self.assertEqual(r["output"], [0, 7])
        self.assertEqual(r["memory"], [0] * 4095 + [11])
        self.assertEqual(r["touched"], [4095])
        self.assertEqual(r["changed"], {"4095": 11})
        self.assertEqual(json.loads(json.dumps(r)), r)
        r2 = self.run_ok("(do (out x255) (put 4095 0))", memory=r["memory"])
        self.assertEqual(r2["output"], [0])
        self.assertEqual(r2["changed"], {"4095": 0})
        self.assertEqual(r2["memory"], [0] * CELLS)
        self.assertEqual(r["memory"][-1], 11)
        r2["memory"][0] = 44
        self.assertEqual(self.run_ok("(get 0)")["value"], 0)

    def test_loop_and_order(self):
        r = self.run_ok(
            "(while (< x0 (size)) (do (out (* (in x0) -2)) (set x0 (+ x0 1))))",
            list(range(256)),
        )
        self.assertEqual(r["value"], 0)
        self.assertEqual(r["output"], [-2 * i for i in range(256)])
        self.assertEqual(
            self.run_ok("(if -1 (out (put (set x1 1) (+ x1 3))) (/ 1 0))")["value"], 4
        )
        self.assertEqual(self.run_ok("(if 0 (in 0) (+ (set x1 9) x1))")["value"], 18)

    def test_reference_arithmetic(self):
        rng = random.Random(11)
        pairs = [
            (LO, -1),
            (LO, HI),
            (HI, 1),
            (-7, 3),
            (7, -3),
            (-7, -3),
            (0, 7),
            (42, 42),
        ]
        pairs.extend(
            (rng.randint(LO, HI), rng.randint(LO, HI) or 1) for i in range(180)
        )

        def signed(n):
            return (n - LO) % (2**32) + LO

        for a, b in pairs:
            self.assertNotEqual(b, 0)
            q = int(a / b)
            expected = [
                signed(a + b),
                signed(a - b),
                signed(a * b),
                signed(q),
                a - q * b,
                int(a == b),
                int(a < b),
                int(a > b),
            ]
            program = (
                "(do " + " ".join(f"(out ({op} {a} {b}))" for op in "+-*/%=<>") + ")"
            )
            self.assertEqual(self.run_ok(program)["output"], expected)

    def test_reference_memory(self):
        rng = random.Random(88)
        cells = [0] * CELLS
        for _ in range(24):
            writes = [(rng.randrange(0, CELLS), rng.randint(LO, HI)) for j in range(54)]
            writes.extend([writes[-1], (writes[0][0], 0)])
            old = cells.copy()
            for i, n in writes:
                cells[i] = n
            r = self.run_ok(
                "(do " + " ".join(f"(put {i} {n})" for i, n in writes) + ")",
                memory=tuple(old),
            )
            self.assertEqual(r["memory"], cells)
            self.assertEqual(r["touched"], sorted({i for i, n in writes}))
            self.assertEqual(
                r["changed"], {str(i): n for i, n in enumerate(cells) if n != old[i]}
            )

    def test_bytecode_and_composition(self):
        text = "(+ x0 2)"
        r = self.run_ok(
            "(do (store 100 ( +   x0 2 )) (store 200 (* (call 100) 3)) (set x0 4) (call 200))"
        )
        self.assertEqual(r["memory"][100:109], list(text.encode()) + [0])
        self.assertEqual(r["value"], 18)
        self.assertEqual([c["address"] for c in r["calls"]], [200, 100])
        self.assertTrue(all(c["origin"] == "current" and c["ok"] for c in r["calls"]))
        self.assertEqual(
            r["calls"][1]["sha256"], hashlib.sha256(text.encode()).hexdigest()
        )
        self.assertEqual(r["calls"][1]["bytes"], len(text))
        r2 = self.run_ok("(do (set x0 5) (call 200))", memory=r["memory"])
        self.assertEqual(r2["value"], 21)
        self.assertTrue(all(c["origin"] == "inherited" for c in r2["calls"]))
        r3 = self.run_ok("(do (put 106 50) (call 100))", memory=r["memory"])
        self.assertEqual(r3["changed"], {})
        self.assertEqual(r3["touched"], [106])
        self.assertEqual(r3["calls"][0]["origin"], "mixed")
        r4 = self.run_ok("(do (store 100 (+ x0 2)) (call 100))", memory=r["memory"])
        self.assertEqual(r4["changed"], {})
        self.assertEqual(r4["calls"][0]["origin"], "current")

    def test_manufactured_code(self):
        text = "(out (* 12 3))"
        writes = " ".join(
            f"(put {i} (+ {b - 1} 1))" for i, b in enumerate(text.encode())
        )
        r = self.run_ok(f"(do {writes} (call 0))")
        self.assertEqual(r["output"], [36])
        self.assertEqual(r["calls"][0]["origin"], "current")
        self.assertFalse(r["calls"][0]["terminator_written"])
        original = r["memory"]
        r = self.run_ok(f"(do (put {len(text)} 0) (call 0))", memory=original)
        self.assertTrue(r["calls"][0]["terminator_written"])
        self.assertEqual(r["calls"][0]["origin"], "inherited")

    def test_self_modifying_snapshot(self):
        r = self.run_ok(
            "(do (store 0 (do (store 0 9) (out 5))) (call 0) (out (call 0)))"
        )
        self.assertEqual(r["output"], [5, 9])
        a, b = r["calls"]
        self.assertNotEqual(a["sha256"], b["sha256"])

    def test_depth_bounds(self):
        def nested(n):
            return "(get " * n + "0" + ")" * n

        self.run_ok(nested(39))
        self.assertFalse(execute(nested(40))["ok"])
        recursive = "(do (store 0 (if (> (set x0 (- x0 1)) 0) (call 0) 99)) (set x0 {}) (call 0))"
        self.assertEqual(self.run_ok(recursive.format(24))["value"], 99)
        r = execute(recursive.format(25))
        self.assertFalse(r["ok"])
        self.assertIn("depth", r["error"])
        self.assertEqual(len(r["calls"]), 25)
        self.assertTrue(all(not c["ok"] and c["error"] for c in r["calls"]))
        self.assertEqual(r["changed"], {})

    def test_static_bounds(self):
        self.run_ok("1" + " " * 4095)
        self.run_ok("(do" + " 0" * 1023 + ")")
        for s in ["1" + " " * 4096, "(do" + " 0" * 1024 + ")", "(" * 4096, "1" * 4096]:
            self.assertFalse(execute(s)["ok"])

    def test_invalid_input_and_memory(self):
        for seq in [
            True,
            None,
            1,
            "a",
            b"a",
            {},
            ["1"],
            [False],
            [1.0],
            [HI + 1],
            [LO - 1],
            [0] * 257,
        ]:
            self.assertFalse(execute("(out 1)", seq)["ok"])
        for memory in [
            False,
            1,
            [0],
            [0] * 4097,
            [False] * 4096,
            [HI + 1] * 4096,
            [1.0] * 4096,
        ]:
            with self.assertRaises(ValueError):
                execute("42", memory=memory)

    def test_no_host_escape_or_unknown_actions(self):
        invalid = [
            False,
            None,
            12,
            {},
            [],
            b"x0",
            "",
            " ",
            "()",
            "(do)",
            "(do 1) 2",
            "(put 0)",
            "(if 1 2 3 4)",
            "(get 0",
            "(+ 0 1))",
            "(in)",
            "(size 1)",
            "(set (get 1) 2)",
            "(1 2)",
            "(call 1 2)",
            "x256",
            "x-1",
            "x00",
            "+1",
            "1.0",
            "1e2",
            "True",
            "false",
            "_",
            "+",
            "<>",
            str(LO - 1),
            str(HI + 1),
            "λ",
            "(out １)",
            "1\n",
            "\t1",
            "\x00",
            "(do 1\x1b[1m)",
            "(set x 1)",
            "(store 0 (os 7))",
            "(if 0 (open 0) 1)",
            "(exec 4)",
            "(import sys)",
            '__import__("os")',
            "x.__class__",
            '{"write":{"sum":"sum(x)"},"run":"sum(x)"}',
            "x[::-1]",
            "sum_list(x)",
        ]
        for src in invalid:
            with self.subTest(src=repr(src)[:100]):
                r = execute(src)
                self.assertFalse(r["ok"])
                self.assertTrue(0 < len(r["error"]) <= 160)
                self.assertTrue(r["error"].isprintable())
                self.assertEqual(r["touched"], [])

    def test_bad_stored_code(self):
        for payload in [
            [],
            [-1],
            [127],
            [HI],
            list(b"(open 1)"),
            list(b"9 9"),
            [32] * 4096,
            list(b"(do" + b" 0" * 1024 + b")"),
            list(b"(get " * 40 + b"0" + b")" * 40),
        ]:
            state = payload + [0] * (CELLS - len(payload))
            r = execute("(call 0)", memory=state)
            self.assertFalse(r["ok"])
            self.assertEqual(r["memory"], state)
            self.assertEqual(len(r["calls"]), 1)
            self.assertFalse(r["calls"][0]["ok"])

    def test_abort_rolls_back_every_write(self):
        for tail in [
            "(get -1)",
            "(put 4096 1)",
            "(in 0)",
            "(in -1)",
            "(/ 2 0)",
            "(% 2 0)",
            "(store 4095 9)",
            "(call 4096)",
            "(while 1 0)",
            "(while 1 (out 0))",
            "(call 123)",
        ]:
            with self.subTest(tail=tail):
                r = execute(f"(do (put 13 42) (out 7) {tail})")
                self.assertFalse(r["ok"])
                self.assertIsNone(r["value"])
                self.assertEqual(r["touched"], [13])
                self.assertEqual(r["changed"], {})
                self.assertEqual(r["output"], [])
                self.assertEqual(r["memory"], [0] * CELLS)
        r = execute("(do (store 0 1) (store 9 (/ 1 0)) (call 0) (call 9))")
        self.assertEqual([c["ok"] for c in r["calls"]], [True, False])
        self.assertEqual(r["memory"], [0] * CELLS)

    def test_meter_and_log_bound(self):
        self.assertEqual(self.run_ok("(+ 2 3)")["fuel"], 3)
        r = execute("(do (store 0 0) (while 1 (call 0)))")
        self.assertFalse(r["ok"])
        self.assertEqual(r["fuel"], FUEL)
        self.assertIn("fuel", r["error"])
        self.assertLessEqual(len(r["calls"]), 500)
        self.assertLess(len(json.dumps(r)), 180000)
        r2 = execute("(do (store 0 0) (while 1 (call 0)))")
        self.assertEqual(r, r2)
