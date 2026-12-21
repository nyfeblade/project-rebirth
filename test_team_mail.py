import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from genesis2 import team, tide
from genesis2 import team_mail as mail
from genesis2.isolation import Refused


def initial():
    return {
        "files": {},
        "round": 1,
        "first": 1,
        "start": 1,
        "stage": 0,
        "rows": [],
        "initial": {},
        "inherited": [],
        "limit": 2,
        "release": 0,
    }


class TestMail(unittest.TestCase):
    def simulate(self, s, fake):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "session.json"
            path.write_text(json.dumps(s))
            clients = dict.fromkeys(mail.PARTNER, fake)
            with (
                patch.dict(team.CLIENTS, clients),
                patch.object(tide, "evaluate", return_value=([0], {}, "")),
            ):
                tide.run(path.parent)
            return json.loads(path.read_bytes())

    def test_chat_can_finish_before_partner_build(self):
        sent = threading.Event()
        tasks = []

        class Client:
            @staticmethod
            def complete(task, *, raw_c, timeout):
                tasks.append(task)
                if timeout == mail.CHAT_TIMEOUT:
                    assert "message #1" in task and "First." in task
                    sent.set()
                    return {"program": "// SAY Got it."}
                if "Round 1." in task:
                    if task.startswith("You are Astra"):
                        return {"program": "// SAY First.\n" + "z" * 25000}
                    assert sent.wait(5)
                else:
                    assert "Got it." in task and "First." in task
                return {"program": "int i;"}

        s = self.simulate(initial(), Client)
        self.assertEqual(len(tasks), 5)
        self.assertEqual(len(s["rows"]), 4)
        self.assertEqual(len(s["messages"]), 2)
        a, b = s["messages"]
        self.assertEqual(
            (a["status"], b["reply_to"], b["who"]), ("replied", 1, "Gemini")
        )
        self.assertEqual((a["included"], b["included"]), (2, 2))
        self.assertEqual(s["rows"][0]["writes"], [])
        self.assertIn("24576", s["rows"][0]["error"])

    def test_resumption_and_timeout(self):
        s = initial()
        s["rows"] = [
            {
                "who": "Astra",
                "message": "",
                "submission": "// SAY recovered.\n" + "a" * 25000,
                "error": "Invalid source bytes",
                "writes": [],
                "passed": [0],
                "failures": {},
                "at": 2,
                "round": 1,
                "files": {},
            }
        ]

        class Client:
            @staticmethod
            def complete(task, *, raw_c, timeout):
                assert "recovered." in task
                if timeout == mail.CHAT_TIMEOUT:
                    raise TimeoutError
                return {"program": "int i;"}

        s = self.simulate(s, Client)
        self.assertEqual(len(s["requests"]), 4)
        self.assertEqual(s["messages"][0]["status"], "unavailable")
        self.assertEqual(s["messages"][0]["included"], 1)
        self.assertEqual(len(s["rows"]), 4)
        self.assertEqual(len(self.simulate(s, Client)["requests"]), 4)

    def test_refuse_edits_in_public_reply(self):
        s = initial()
        mail.restore(s)
        m = mail.post(s, "Gemini", "Hello", build=1)
        for invalid in [
            "// SAY hi\n// FILE x.c",
            "// SAY " + "a" * 801,
            "int main;",
            "// SAY    ",
        ]:
            with self.assertRaises(Refused):
                mail.answer(s, m, {"program": invalid})
        mail.answer(s, m, {"program": "// PASS"})
        self.assertEqual((len(s["messages"]), m["status"]), (1, "passed"))

    def test_baseline(self):
        s = initial()
        s["channel"] = "next-round"

        class Client:
            @staticmethod
            def complete(task, *, raw_c, timeout):
                assert timeout > mail.CHAT_TIMEOUT
                assert ("wave" in task) == ("Round 2." in task)
                return {"program": "// SAY wave"}

        s = self.simulate(s, Client)
        self.assertEqual(len(s["requests"]), 4)
        self.assertEqual([m.get("included") for m in s["messages"]], [2, 2, None, None])
