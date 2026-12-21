import unittest

from genesis2.isolation import Refused
from genesis2.team import merge, parse, prompt
from genesis2.team_watch import page


class Team(unittest.TestCase):
    def test_concurrent(self):
        base = {"a.c": "old"}
        first, collisions = merge(base, base, {"a.c": "new", "b.c": "kept"})
        self.assertFalse(collisions)
        second, collisions = merge(base, first, {"a.c": "lost"})
        self.assertEqual(collisions, ["a.c"])
        self.assertEqual(second, {"a.c": "lost", "b.c": "kept"})
        self.assertEqual(first["a.c"], "new")
        self.assertEqual(base["a.c"], "old")
        self.assertFalse(merge(base, first, {"a.c": "new"})[1])

    def test_channel(self):
        self.assertEqual(parse("// SAY Hi"), ("Hi", {}))
        self.assertEqual(
            parse("// SAY Test\n// FILE x.c\nint z;\n// FILE note.txt\nhi"),
            ("Test", {"x.c": "int z;", "note.txt": "hi"}),
        )
        self.assertEqual(parse("int i;")[1], {"main.c": "int i;"})
        row = {
            "round": 1,
            "who": "Gemini",
            "message": "Test123",
            "writes": [],
            "passed": [],
            "failures": {},
            "error": "",
        }
        for w in ["Gemini", "Astra"]:
            self.assertIn("Test123", prompt(w, 2, 2, {}, [row]))

    def test_invalid_names(self):
        for name in ["../hello.c", "/tmp/a.c", "hi.py", "a.c\nx\n// FILE a.c"]:
            with self.assertRaises(Refused):
                parse("// FILE " + name + "\nhello")

    def test_page(self):
        self.assertNotIn(b"</script><script>x", page({"message": "</script><script>x"}))
