"""All data entering or leaving a local channel has a finite budget."""

import unittest
from unittest.mock import patch

from genesis2.broker import _usage
from genesis2.transport import Refused, decode, encode, FRAME
from test_transport import pipe


class Limits(unittest.TestCase):
    def test_bad_budget_before_spawn(self):
        for field, bad in dict(
            timeout=[True, 0, -1, 901, float("nan"), float("inf")],
            frames=[True, 0, -1, 33, 1.5],
            limit=[0, False, 4 * FRAME + 1, 3.5],
        ).items():
            for value in bad:
                with (
                    self.subTest(field=field, value=value),
                    patch(
                        "genesis2.transport.subprocess.Popen",
                        side_effect=AssertionError("attempted launch"),
                    ) as spawn,
                ):
                    with self.assertRaises(Refused):
                        pipe("pass", **(dict(timeout=2) | {field: value}))
                    spawn.assert_not_called()

    def test_send_limit_includes_line_ending_and_collect(self):
        with patch("genesis2.transport.SEND_BYTES", 6, create=True):
            with pipe("import sys;sys.stdin.buffer.read()", timeout=2) as c:
                c.send({})
                c.send({})
                with self.assertRaisesRegex(Refused, "send limit"):
                    c.collect(b"x")
            with pipe("import sys;sys.stdin.buffer.read()", timeout=2) as c:
                c.send({})
                c.collect(b"123")

    def test_send_frame_limit(self):
        with pipe("import sys;sys.stdin.buffer.read()", timeout=2, frames=1) as c:
            c.send({})
            with self.assertRaisesRegex(Refused, "outgoing frame budget"):
                c.send({})

    def test_surrogate_not_text(self):
        for key in ("\ud800", "\udfa1", "a\udfff"):
            for item in ({key: 0}, dict(a=[key])):
                with self.subTest(item=ascii(item)), self.assertRaises(Refused):
                    decode(encode(item))
            with self.subTest(raw=ascii(key)), self.assertRaises(Refused):
                _usage(dict(input=2, output=4, seconds=0.0, raw=key))

    def test_malformed_inbound_string(self):
        for data in (b'{"a":"\\udfff"}', b'{"\\udaaa":{}}'):
            with self.subTest(data=data), self.assertRaises(Refused):
                decode(data)

    def test_malformed_outbound_string(self):
        with pipe("import sys;sys.stdin.buffer.read()", timeout=2) as c:
            with self.assertRaises(Refused):
                c.send({"a": "\udfff"})

    def test_valid_surrogate_pairs(self):
        item = {"🕙": ["ä", "𐀀", "\\ud800"]}
        self.assertEqual(decode(encode(item)), item)
        self.assertEqual(decode(b'{"a":"\\ud83d\\ude00"}'), {"a": "😀"})

    def test_typed_memoryviews_are_not_raw_bytes(self):
        with (
            patch("genesis2.transport.SEND_BYTES", 4),
            pipe("import sys;sys.stdin.buffer.read()", timeout=2) as c,
        ):
            with self.assertRaises(Refused):
                c.collect(memoryview(bytes(16)).cast("I"))

    def test_exact_python_text(self):
        from genesis2.broker import validate_task

        for text in ("\ud83d\ude00", "\ud800"):
            with self.subTest(task=ascii(text)), self.assertRaises(Refused):
                validate_task(text)
            with (
                self.subTest(message=ascii(text)),
                pipe("import sys;sys.stdin.buffer.read()", timeout=2) as c,
            ):
                with self.assertRaises(Refused):
                    c.send({"data": [text]})
