import unittest

from genesis2 import loom

EMPTY = bytes(65536)


class LoomTests(unittest.TestCase):
    def run_ok(self, code, inputs=None, memory=EMPTY):
        r = loom.execute(code, inputs or [], memory)
        self.assertTrue(r["ok"], r["error"])
        self.assertEqual(r["error"], "")
        self.assertTrue(0 < r["fuel"] <= loom.FUEL)
        return r

    def test_contract(self):
        self.assertEqual(loom.SIZE, len(EMPTY))
        self.assertLessEqual(len(loom.REFERENCE.encode("ascii")), 1800)
        code = """xs=[]
for n in inp:
    if n%2 == 0 and n >= 0:
        xs=xs+[n*n]
    else:
        xs=xs+[0]
i=0
while i<len(xs):
    out(xs[i])
    i=i+1
out(xs[1:-1])
out("a"+chr(ord('z')))
out(-7//3)
"""
        r = self.run_ok(code, [2, -2, 3, 4])
        self.assertEqual(r["output"], [4, 0, 0, 16, 0, 0, 97, 122, -3])
        self.assertEqual(r["memory"], EMPTY)
        self.assertEqual(r["calls"], [])

    def test_stored_worker(self):
        first = self.run_ok("""save(100,"k=k+1\\nout(inp[0]+k)")
save(200,'call(100); call(100)')
write(0,[0,255,65])
write(65534,'hi')
""")
        m = first["memory"]
        self.assertEqual(m[:3], b"\0\xffA")
        self.assertEqual(m[-2:], b"hi")
        self.assertEqual(m[100:120], b"k=k+1\nout(inp[0]+k)\0"[:20])
        second = self.run_ok("k=get(2); call(200); out(read(0,3)); out(k)", [1], m)
        self.assertEqual(second["calls"], [200, 100, 100])
        self.assertEqual(second["output"], [67, 68, 0, 255, 65, 67])
        self.assertEqual(second["memory"], m)
        self.assertFalse(loom.execute("out(k)", [], m)["ok"])

    def test_mutation_and_rollback(self):
        m = self.run_ok("save(0,'out(7)')")["memory"]
        r = self.run_ok("put(4,56); call(0)", [], m)
        self.assertEqual(r["output"], [8])
        bad = loom.execute("call(0); put(4,0); out(1//0)", [], m)
        self.assertFalse(bad["ok"])
        self.assertEqual(bad["memory"], m)
        self.assertEqual(bad["output"], [])
        self.assertEqual(bad["calls"], [0])

    def test_fail_closed(self):
        for code in [
            "import os",
            "out.__class__",
            "open('file')",
            "eval('1')",
            "out([x for x in inp])",
            "out(f'{inp}')",
            "x=[[1]]",
            "out(2**99)",
            "out(2147483647+1)",
            "out(inp[0])",
            "out(True)",
            "put(0,256)",
            "write(-1,'')",
            "get(65536)",
            "write(65535,'AB')",
            "read(0,-1)",
            "save(65535,'a')",
            "save(0,'a\\0b')",
            "call(0)",
            "save(0,'call(0)'); call(0)",
            "save(0,'import os'); call(0)",
            "while 1: put(0,1)",
            "out('a'*2147483647)",
            "out([0]*2147483647)",
            "out(chr(256))",
            "out([1]*4096); out(1)",
            "out('\\u0100')",
            "x=1; " * 2000,
            "out(" + "1+" * 1000 + "1)",
            "out()",
            "x=out(1)",
            "if 0: import os",
            "out(inp[::0])",
            "x=range(2147483647)",
        ]:
            with self.subTest(code=code[:40]):
                r = loom.execute("put(7,9); out(0)\n" + code, [], EMPTY)
                self.assertFalse(r["ok"])
                self.assertEqual(r["memory"], EMPTY)
                self.assertEqual(r["output"], [])
                self.assertTrue(0 < len(r["error"]) <= 128)
                self.assertTrue(0 <= r["fuel"] <= loom.FUEL)

    def test_boundaries(self):
        for inputs in [[True], [2**31], [0] * 4097]:
            self.assertFalse(loom.execute("out(inp)", inputs, EMPTY)["ok"])
        self.assertEqual(self.run_ok("out(inp)", [-(2**31)])["output"], [-(2**31)])
        self.assertEqual(self.run_ok("out([1]*4096)")["output"], [1] * 4096)
        self.assertFalse(loom.execute("call(0)", [], b"a" * 65536)["ok"])
        self.assertFalse(loom.execute("out(1)", [], bytes(4))["ok"])

    def test_sparse_and_snapshot(self):
        r = self.run_ok("""write(2, "ab")
put(65535, 19)
out(used(0))
out(used(4))
out(used(65536))
out(read(1,3))
save(500, "save(500, 'out(8)'); out(7)")
call(500)
call(500)
""")
        self.assertEqual(r["output"], [2, 65535, -1, 0, 97, 98, 7, 8])
        self.assertEqual(r["calls"], [500, 500])
        self.assertEqual(self.run_ok("out(used(0))")["output"], [-1])

    def test_parser_is_quiet(self):
        import contextlib
        import io
        import warnings

        with (
            warnings.catch_warnings(),
            contextlib.redirect_stderr(io.StringIO()) as err,
        ):
            warnings.simplefilter("always")
            for code in [
                "out(1and 2)",
                "out(1_0or 1)",
                r"out('\777')",
                "out(1if 1else 0)",
                "out(9or 0)",
            ]:
                self.assertFalse(loom.execute(code, [], EMPTY)["ok"])
            self.assertFalse(err.getvalue())

    def test_fuel_and_repeated_calls(self):
        for code, msg in [
            ("while 1: out([])", "fuel exhausted"),
            ("while 1: x=used(1)", "fuel exhausted"),
            ('save(20,"out(0)");\nfor i in range(129): call(20)', "call limit"),
        ]:
            r = loom.execute(code, [], EMPTY)
            self.assertEqual(r["error"], msg)
            self.assertEqual(r["memory"], EMPTY)
            self.assertEqual(r["output"], [])
            if msg.startswith("fuel"):
                self.assertEqual(r["fuel"], loom.FUEL)
            else:
                self.assertEqual(len(r["calls"]), 128)
