import unittest

from genesis2 import portfolio, rawc
from genesis2.continuum_watch import page


class RawTests(unittest.TestCase):
    def test_all_assignments(self):
        for j in range(200):
            task = rawc.prompt([], j, 0, bytes(65536))
            self.assertIn(portfolio.contract(j)[1], task)
            self.assertNotIn("Loom", task)
            self.assertIn("count=0", task)

    def test_viewer(self):
        self.assertIn(b"const raw=true", page(raw=True))
        self.assertIn(b"const raw=false", page())
        self.assertNotIn(
            b"</script><script>bad",
            page([{"program": "</script><script>bad"}], raw=True),
        )

    def test_rollback(self):
        class Failed:
            def compile(self, s):
                return "", b"compiled"

            def run(self, inp):
                return "fault", [], None

        m = bytes(range(256)) * 256
        new, code, event = rawc.assess(Failed(), "bad", m, 1, "seed")
        self.assertEqual(m, new)
        self.assertFalse(event["passed"])
        self.assertEqual(code, b"compiled")
