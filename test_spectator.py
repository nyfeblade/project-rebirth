"""Spectator is inert until explicitly opened by the observer."""

import base64
import hashlib
import json
import re
import unittest

from genesis2.spectator import page


class Spectator(unittest.TestCase):
    def test_recording_is_data(self):
        payload = "</script><img src=x onerror=alert(1)>\u2028\x00&\udfff"
        events = [{"kind": "action", "program": payload, "goal": payload}]
        html = page(events).decode()
        self.assertNotIn("<img", html)
        self.assertNotIn("fetch(", html)
        self.assertNotIn("connect-src 'self'", html)
        raw = re.findall(r'<div hidden id="data">([^<]+)</div>', html)
        self.assertEqual(json.loads(base64.b64decode(raw[0])), events)

    def test_modes(self):
        live = page().decode()
        self.assertIn("connect-src 'self'", live)
        self.assertIn('fetch("./events"', live)
        self.assertNotIn("fetch(", page([]).decode())
        self.assertNotEqual(page(), page([]))
        with self.assertRaises(ValueError):
            page([{"usd": float("nan")}])

    def test_locked_scripts(self):
        for html in (page(), page([]), page([{"kind": "end", "complete": False}])):
            text = html.decode()
            self.assertIn("default-src 'none'", text)
            for tag in ("script", "style"):
                content = re.findall(f"<{tag}>(.*?)</{tag}>", text, re.DOTALL)
                self.assertEqual(len(content), 1)
                digest = hashlib.sha256(content[0].encode()).digest()
                self.assertIn("sha256-" + base64.b64encode(digest).decode(), text)
            for token in ("unsafe-inline", "innerHTML", "eval(", "document.write"):
                self.assertNotIn(token, text)
            for control in ("timeline", "play", "memory", "program"):
                self.assertIn(f'id="{control}"', text)
