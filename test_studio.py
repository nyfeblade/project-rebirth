import json
import tempfile
import unittest
from pathlib import Path

from genesis2 import chat, studio
from genesis2.surface import template


class Studio(unittest.TestCase):
    def test_routes(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            (base / "private").write_text("secret")
            for key in (
                "../private",
                "private",
                "%2e%2e/",
                "session.json",
                "./chat",
                "run/secret/0",
                "run/continuum/-1",
                "run/raw-c/9999999",
            ):
                self.assertIsNone(studio.route(base, {}, key))
            for key in (
                "overview",
                "chat",
                "",
                "physical",
                "protocol.md",
                "README.md",
                "library",
                "continuum",
                "antigravity",
                "raw-c",
            ):
                page, kind = studio.route(base, {}, key)
                self.assertIn("text/html", kind)
                self.assertIn(b"rb-rail", page)
                self.assertNotIn(b"/*UI*/", page)
                self.assertIn(b"rb-search", page)
                self.assertNotIn(b"http://127.", page)

    def test_snapshot_filters_private_fields(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "Team"
            root.mkdir()
            record = {
                "id": 1,
                "round": 1,
                "who": "Gemini",
                "message": "</script><script>hello",
                "at": 12,
                "source": "secret",
                "reply_to": None,
                "status": "passed",
                "to": "Astra",
            }
            (root / "session.json").write_text(
                json.dumps(
                    {
                        "messages": [record],
                        "rows": [],
                        "ended": True,
                        "phase": "Done",
                        "updated": 10,
                        "start": 1,
                        "requests": [{"program": "secret"}],
                    }
                )
            )
            page = chat.page(chat.snapshot(root))
            self.assertNotIn(b"secret", page)
            self.assertNotIn(b"</script><script>hello", page)
            self.assertIn(b'"passed"', page)

    def test_no_study_hints_or_agent_control_in_viewer(self):
        for key in ["overview", "continuum", "quarry", "tide", "team", "chat"]:
            self.assertIn("--page:", template(key))
        html = "".join(
            studio.markdown(
                "# Test\n## Notes\n<script>bad()</script>\n| A | B |\n| --- | --- |\n| 1 | 2 |"
            )
        )
        self.assertNotIn("<script>", html)
        self.assertIn("<td>1</td>", html)

    def test_delayed_mode(self):
        from genesis2 import team_mail as mail

        s = {
            "round": 1,
            "messages": [],
            "rows": [],
            "inherited": [],
            "channel": "delayed",
        }
        note = mail.post(s, "Astra", "Message", build=1)
        mail.answer(s, note, {"program": "// SAY here"})
        s["round"] = 2
        self.assertEqual(len(mail.recent(s)), 1)
        s["round"] = 3
        self.assertEqual(len(mail.recent(s)), 2)
