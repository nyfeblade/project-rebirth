import json
import unittest

from vm import judge


def check(expr, x=3, expected=3, bank=None, write=None):
    raw = json.dumps(dict(write=write or {}, run=expr))
    return judge(bank or {}, raw, [(x, expected)])


class MachineTests(unittest.TestCase):
    def test_compose_and_replace(self):
        bank = {"a": "b(x)", "b": "x", "c": "x", "d": "x"}
        r = check("a(c(x))", expected=6, bank=bank, write={"b": "2*x", "d": None})
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["bank"], {"a": "b(x)", "b": "2*x", "c": "x"})
        self.assertEqual(r["used"], ["a", "c"])
        self.assertEqual(r["error"], "")
        self.assertEqual(bank["d"], "x")
        self.assertEqual(bank["b"], "x")

    def test_recursion(self):
        r = check("s(x)", list(range(128)), sum(range(128)),
                  write={"s": "0 if len(x)==0 else x[0]+s(x[1:])"})
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["used"], [])

    def test_grammar(self):
        for expr, x, out in [
            ("[x[-1]]+x[1:3]+x[::-1]", [1,2,3], [3,2,3,3,2,1]),
            ("x//3-x%2", 11, 2), ("-x", 4, -4),
            ("1 if x else 2", [], 2), ("x!=0", 3, 1),
            ("1 if x<=1 else 2 if x>4 else 3", 2, 3),
        ]:
            r = check(expr, x, out)
            self.assertTrue(r["ok"], r)
        self.assertEqual(check("x+x", expected=6)["fuel"], 3)

    def test_rollback(self):
        bank = {"a": "x"}
        r = judge(bank, '{"write":{"a":"x*x"},"run":"a(x)"}', [(1,1),(2,2)])
        self.assertFalse(r["ok"])
        self.assertEqual(r["bank"], {"a": "x"})
        self.assertEqual(bank, r["bank"])
        self.assertTrue(r["error"])

    def test_hostile(self):
        for expr in ["open(x)", "__import__('os')", "(lambda:3)()", "x.__class__",
                     "3 if x else open(0)", "3 if x else y", "3 if x else 2**99",
                     "[i for i in x]", "3.0", "True", "x;", "", "x # é",
                     "x if x else f(x)", "len(x)", "len([] , [])", "x[0]",
                     "[[x]]", "[x]*999999", "1000000+1", "1000001-1",
                     "1//0", "x%0", "x<1<4", "x in [x]", "[][::-0]",
                     "x"*241, "-"*100+"x", "3 if x else ()", "len", "x(x)"]:
            with self.subTest(expr=expr):
                r = check(expr)
                self.assertFalse(r["ok"])
                self.assertTrue(0 < len(r["error"]) <= 160)
        for raw in ['{}', '[]', '{"write":{},"run":"x","run":"x"}',
                    '{"write":[],"run":"x"}', '{"write":{},"run":0}',
                    '{"write":{},"run":"x","extra":1}', '['*10000, None]:
            self.assertFalse(judge({}, raw, [(3,3)])["ok"])
        for name in ["x", "len", "if", "A", "", "_", "x"*21, "a\n", "λ"]:
            self.assertFalse(check("x", write={name:"x"})["ok"])

    def test_limits(self):
        self.assertFalse(check("x", write={f"a{i}":"x" for i in range(25)})["ok"])
        self.assertFalse(check("x", write={f"a{i}":"x"+" "*200 for i in range(10)})["ok"])
        self.assertFalse(check("x", write={"bad": "x.foo"})["ok"])
        self.assertFalse(check("x+x", [0]*65, [0]*130)["ok"])
        self.assertFalse(check("x", True, 1)["ok"])
        r = check("a(x)", write={"a":"a(x)"})
        self.assertFalse(r["ok"])
        self.assertEqual(r["fuel"], 5000)

class SourceTests(unittest.TestCase):
    def test_printable(self):
        for expr in ['x # secret','x #\x1b[1m','x\n']:
            self.assertFalse(check(expr)['ok'])
