"""All operator-facing QA clients honor the normal ownership stop policy."""

from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
import runpy
import sys

from genesis2 import cancellation, transport


class QAStops(TestCase):
    def test_qa_lifecycle(self):
        before = cancellation._active.get()
        names = "adapter_failures adapters choice clients delivery initiative portable pressure reference series tools"
        for name in names.split():
            with self.subTest(module=name):
                args = {
                    "adapter_failures": [],
                    "portable": [],
                    "adapters": ["stdio", "lock"],
                    "clients": ["client=image"],
                    "delivery": ["dir", "--run", "lock"],
                    "reference": ["dir", "--run", "lock"],
                }.get(name, ["lock"])
                observed = []

                def start(*a, **kw):
                    observed.append(cancellation._active.get())
                    raise KeyboardInterrupt()

                path = Path(__file__).parent / "qa" / (name + ".py")
                with (
                    patch.object(transport.Docker, "__init__", start),
                    patch.object(sys, "argv", [str(path), *args]),
                    self.assertRaises(KeyboardInterrupt),
                ):
                    with patch.dict(sys.modules):
                        sys.modules.pop("qa." + name, None)
                        runpy.run_module("qa." + name, run_name="__main__")
                self.assertEqual(len(observed), 1)
                self.assertIsNotNone(observed[0])
                self.assertIsNot(observed[0], before)
                self.assertIs(cancellation._active.get(), before)
