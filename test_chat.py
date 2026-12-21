import json
import tempfile
import unittest
from pathlib import Path

from genesis2.chat import page, snapshot


class Channel(unittest.TestCase):
    def test_only_public_messages(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "Team"
            root.mkdir()
            record = {
                "round": 1,
                "who": "Astra",
                "at": 8,
                "message": "</script><script>x",
                "submission": "hidden-source",
            }
            data = {
                "phase": "Finished",
                "start": 2,
                "updated": 9,
                "ended": True,
                "seed": "hidden-seed",
                "rows": [record, {**record, "message": ""}],
            }
            (root / "session.json").write_text(json.dumps(data))
            newer = root.parent / "Team-two"
            newer.mkdir()
            (newer / "session.json").write_text(json.dumps({**data, "start": 10}))
            chat = snapshot(root)
            self.assertEqual([s["name"] for s in chat], ["Team", "Team-two"])
            self.assertEqual(len(chat[0]["messages"]), 1)
            for secret in [b"hidden-source", b"hidden-seed", b"</script><script>x"]:
                self.assertNotIn(secret, page(chat))
