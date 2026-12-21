import sqlite3
import unittest

from genesis2 import loom, portfolio
from genesis2.continuum import History, progress, STRIDE
from genesis2.continuum_watch import page


class Continuum(unittest.TestCase):
    def test_archive(self):
        db = sqlite3.connect(":memory:")
        db.execute("CREATE TABLE history(id INTEGER, image BLOB, event TEXT)")
        h = History(db)
        h.add(bytes(65536), "out(42)")
        m = bytes(65536)
        r = loom.execute("save(0,read(131072,7))\ncall(0)", [], m, archive=h)
        self.assertEqual(r["output"], [42])
        self.assertEqual(h.access, {1})
        for s in ["put(65536,1)", "out(read(135167,2))", f"out(get({65536 + STRIDE}))"]:
            r = loom.execute("put(0,1)\n" + s, [], m, archive=h)
            self.assertFalse(r["ok"])
            self.assertEqual(r["memory"], m)
        self.assertFalse(loom.execute("out(get(65536))", [], m)["ok"])
        db.close()

    def test_queue(self):
        e = [{"job": 0, "passed": False}] * 24 + [{"job": 1, "passed": True}]
        q, n, done = progress(e)
        self.assertEqual((q[0], q[-1], n, done), (2, 0, 0, 1))

    def test_projects(self):
        self.assertEqual(len({portfolio.contract(j) for j in range(200)}), 200)
        for j in range(200):
            self.assertEqual(len(list(portfolio.cases(j, 7))), 8)
        self.assertEqual(
            portfolio.answer(0, [(0, 4, 0)] * 3 + [(2, 0, 0)]), [5, 10, 15, 5]
        )
        self.assertEqual(portfolio.answer(19, [(2, 0, 0), (0, 0, 0)]), [70, 0])
        self.assertEqual(portfolio.answer(21, [(1, 0, 9)]), [405])

    def test_page(self):
        self.assertNotIn(
            b"</script><script>bad", page([{"program": "</script><script>bad"}])
        )
