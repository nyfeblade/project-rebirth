import unittest
from pathlib import Path

from genesis2 import cli
from genesis2.isolation import Refused


class ScalarArguments(unittest.TestCase):
    def test_duplicates_before_dispatch(self):
        parser = cli.parser()
        for args in [
            "--socket /one --socket=/two doctor lock",
            "run lock log --workers=1 --workers 2",
            "run lock log --goal one --goal=two",
            "tools lock log --steps 1 --steps=10",
            "benchmark lock log --budget=2 --budget=4",
            "pack config file lock --binary one --binary two",
            "mcp --input=[] --input=[1]",
        ]:
            with self.subTest(args=args), self.assertRaisesRegex(Refused, "duplicate"):
                parser.parse_args(args.split())

    def test_literals_lists_and_parser_reuse(self):
        parser = cli.parser()
        args = "tools lock log --goal=--steps --steps=1".split()
        for _ in range(2):
            self.assertEqual(parser.parse_args(args).goal, "--steps")
        result = parser.parse_args("challenge log suite --tool 1:2 --tool=3:4".split())
        self.assertEqual(result.tool, ["1:2", "3:4"])
        result = parser.parse_args("compare -- --model --model".split())
        self.assertEqual(result.logs, [Path("--model")] * 2)
