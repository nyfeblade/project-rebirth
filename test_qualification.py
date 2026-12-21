"""Offline end-to-end tool qualification through the operator CLI."""

import io
import json
from contextlib import contextmanager, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from genesis2 import broker, cli, interactive, supervisor
from genesis2.evidence import digest
from genesis2.isolation import Refused
from genesis2.transport import encode
from test_broker import IMAGE, LOCK, MODEL


class Qualification(TestCase):
    def setUp(self):
        self.lock = Path(self.enterContext(TemporaryDirectory())) / "client"
        self.lock.write_text(json.dumps(LOCK))
        self.docker = self.enterContext(patch.object(cli, "Docker"))
        self.text = self.enterContext(
            patch.object(cli, "qualify", return_value=dict(kind="fixture"))
        )
        self.live = self.enterContext(
            patch.object(cli, "live", return_value=dict(objective_passed=False))
        )
        self.model = self.enterContext(patch.object(interactive, "Provider"))
        self.enterContext(patch.object(interactive, "session", self.session))
        self.frames = []
        self.defect = (0, "")

    @contextmanager
    def session(self, docker, image, timeout):
        self.assertEqual(image, IMAGE)
        frames = []
        self.frames.append(frames)
        number = len(self.frames)
        change = self.defect[1] if number == self.defect[0] else ""

        class Guest:
            def __init__(self):
                self.wire = self
                self.next = {}

            def send(self, frame):
                frames.append(frame)
                if "op" in frame:
                    self.index = 0
                    self.infer()
                elif frame["kind"] == "dispatch":
                    self.index += 1
                    self.next = dict(
                        kind="call", index=self.index, program=frame["program"]
                    )
                else:
                    self.next = dict(
                        kind="returned",
                        index=self.index,
                        sha256=digest(encode(frame["value"])),
                    )

            def infer(self):
                self.next = dict(
                    kind="infer",
                    index=self.index + 1,
                    task=broker.text_id(frames[0]["task"]),
                )

            def read(self):
                result = self.next
                if result["kind"] == "returned":
                    if frames[-1].get("end") or self.index == frames[0]["steps"]:
                        self.next = dict(kind="done", steps=self.index)
                    else:
                        self.infer()
                return result | (dict(extra=True) if result["kind"] == change else {})

            def proof(self):
                return dict(
                    policy="local-container-1",
                    image=image,
                    driver_sha256=broker.driver_id(),
                    runtime=supervisor.expected()["kernel"],
                    removed=change != "proof",
                )

        yield Guest()

    def invoke(self, *opts):
        out = io.StringIO()
        with redirect_stdout(out):
            cli.main(["--json", "qualify", str(self.lock), "--model", MODEL, *opts])
        return json.loads(out.getvalue())

    def test_fixed_and_early_close(self):
        report = self.invoke("--tools")
        tools = report["tools"]
        self.assertEqual(tools["identity"], LOCK)
        self.assertEqual(tools["driver"], broker.driver_id())
        self.assertEqual(tools["model_calls"], 0)
        sessions = tools["sessions"]
        self.assertEqual([s["mode"] for s in sessions], ["fixed", "directed", "choice"])
        self.assertEqual([s["actions"] for s in sessions], [10, 4, 4])
        self.assertEqual([s["commits"] for s in sessions], [10, 3, 3])
        self.assertEqual([s["reused"] for s in sessions], [0, 2, 2])
        self.assertEqual([s["limit"] for s in sessions], [10] * 3)
        self.assertEqual(sessions[-1]["summary"]["order"], [2, 1, 1, 2])
        self.assertEqual(
            [f[0]["op"] for f in self.frames], ["tools", "directed", "directed"]
        )
        self.assertEqual(
            [f[-1].get("end", False) for f in self.frames], [False, True, True]
        )
        self.assertEqual([len(f["program"]) for f in self.frames[0][1::2]], [4096] * 10)
        self.live.assert_not_called()
        self.model.assert_not_called()
        self.text.assert_called_once()

    def test_live(self):
        self.model.return_value.ask.side_effect = [
            dict(raw=json.dumps(dict(program=p)), input=100, output=7, seconds=0.0)
            for p in ("(out (in 0))", "(do (out (in 0)) (/ 1 0))")
        ]
        data = self.invoke("--live", "--tools")
        self.live.assert_called_once()
        self.assertFalse(data["live"]["objective_passed"])
        info = data["live_tools"]
        self.assertEqual(info["model"], MODEL)
        self.assertEqual(info["model_calls"], 2)
        self.assertEqual(info["matches"], [True, False])
        self.assertEqual(info["input_tokens"], 200)
        self.assertEqual(info["output_tokens"], 14)
        self.assertEqual(len(self.frames), 4)
        self.assertEqual(self.model.return_value.ask.call_count, 2)
        self.assertEqual(self.frames[-1][0]["steps"], 2)

    def test_exact_proof_and_frames_before_inference(self):
        for n in range(1, 4):
            for defect in ["infer", "call", "returned", "done", "proof"]:
                self.frames.clear()
                self.defect = (n, defect)
                with self.subTest(defect=self.defect):
                    with self.assertRaisesRegex(
                        Refused, ["fixed", "directed", "choice"][n - 1]
                    ):
                        self.invoke("--tools", "--live")
                    self.assertEqual(len(self.frames), n)
        self.live.assert_not_called()
        self.model.assert_not_called()

    def test_text_only_profile(self):
        profile = dict(
            version=1, name="demo", protocol="stdio", argv=["/opt/run"], output="text"
        )
        self.lock.write_text(json.dumps(LOCK | dict(profile=profile)))
        with self.assertRaisesRegex(Refused, "tool client"):
            self.invoke("--tools")
        self.docker.assert_not_called()
        self.text.assert_not_called()
        self.assertNotIn("tools", self.invoke())
        self.text.assert_called_once()

    def test_live_needs_replay_and_valid_schema(self):
        self.model.return_value.ask.return_value = dict(
            raw="[]", input=9, output=2, seconds=0.0
        )
        with self.assertRaises(Refused):
            self.invoke("--live", "--tools")
        self.assertEqual(self.model.return_value.ask.call_count, 1)
        self.model.return_value.ask.return_value = dict(
            raw='{"program":"(out (in 0))"}', input=9, output=2, seconds=0.0
        )
        with patch.object(interactive, "replay") as replay:
            replay.return_value.digest = "0" * 64
            with self.assertRaisesRegex(Refused, "replay mismatch"):
                self.invoke("--live", "--tools")
            self.assertFalse(replay.call_args.args[0].exists())

    def test_live_text_unchanged(self):
        d = self.invoke("--live")
        self.assertNotIn("tools", d)
        self.assertNotIn("live_tools", d)
        self.live.assert_called_once()
        self.model.assert_not_called()
        self.assertFalse(self.frames)

    def test_protocol_success_cannot_mask_an_incorrect_world(self):
        accept = interactive.initiative.Session.accept

        def altered(state, answer):
            event, view = accept(state, answer)
            if state.used == 3:
                event["receipt"]["output"] = []
            return event, view

        with patch.object(interactive.initiative.Session, "accept", altered):
            with self.assertRaisesRegex(Refused, "stored program output mismatch"):
                self.invoke("--tools", "--live")
        self.live.assert_not_called()
