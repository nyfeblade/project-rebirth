"""Audit the broker's model input only after verifying the complete record."""

from contextlib import redirect_stdout
from copy import deepcopy
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from genesis2 import benchmark, broker, cli, evidence, experiments
from genesis2.isolation import Refused
from genesis2.supervisor import expected
from test_broker import LOCK, MODEL, IMAGE
from test_evidence import FakeClient, CONFIG as FIRST
from test_experiments import Policy, CONFIG, MISSION
from test_provider import reply, TAGS, CHAT

BASE = Path(__file__).parent / "examples"
PLANNER = BASE / "streams/planning/once-first.jsonl"
RETRY = BASE / "repairs/retry/product-once-first.jsonl"
CHOICE = BASE / "agenda/reverse-claude.jsonl"
PARENT = BASE / "native/creation-claude.jsonl"
CHILD = BASE / "handoff/explicit-codex.jsonl"


def events(path):
    return [json.loads(s)["event"] for s in path.read_bytes().splitlines()]


class Audit(TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(TemporaryDirectory()))
        self.log = self.tmp / "study"
        self.enterContext(
            patch.object(cli, "Docker", side_effect=AssertionError("offline"))
        )
        self.enterContext(
            patch("provider.HTTPConnection", side_effect=AssertionError("offline"))
        )

    def audit(self, path, *extra, human=False):
        buf = StringIO()
        with redirect_stdout(buf):
            cli.main(
                [*([] if human else ["--json"]), "prompt", str(path), *map(str, extra)]
            )
        if human:
            return buf.getvalue()
        result = json.loads(buf.getvalue())
        msg = result["request"]["messages"]
        self.assertEqual(len(msg), 1)
        self.assertEqual(msg[0]["role"], "user")
        self.assertEqual(
            result["task_sha256"], sha256(msg[0]["content"].encode()).hexdigest()
        )
        self.assertTrue(result["reconstructed"])
        return result

    def test_planning_retries_and_automatic_calls(self):
        for path, seeds in [
            (PLANNER, [137, 125, 138, 131]),
            (RETRY, [311, 303, 312, 306, 315, 307, 308, 317, 309]),
        ]:
            charged = [r for r in events(path) if r.get("answer")]
            for index, (seed, record) in enumerate(zip(seeds, charged, strict=True), 1):
                got = self.audit(path, "--decision", index)
                self.assertEqual(got["task_sha256"], record["answer"]["task_sha256"])
                self.assertEqual(got["decisions"], len(seeds))
                self.assertEqual(got["decision"], index)
                self.assertEqual(got["mode"], record["answer"]["mode"])
                self.assertEqual(got["request"]["options"]["seed"], seed)
        with self.assertRaises(Refused):
            self.audit(PLANNER, "--decision", 5)

    def test_mode_and_choices_before_the_current_action(self):
        for i, keys in [(3, [1, 2, 3]), (4, [1, 2]), (6, [1])]:
            r = self.audit(CHOICE, "--decision", i)
            self.assertEqual(r["mode"], "choice")
            self.assertEqual(r["request"]["format"]["properties"]["task"]["enum"], keys)
            self.assertEqual(r["task_sha256"], events(CHOICE)[i]["task_sha256"])
        self.assertEqual(
            self.audit(BASE / "series/explicit/001.jsonl")["mode"], "decision"
        )
        self.assertEqual(self.audit(PARENT)["mode"], "machine")

    def test_world_does_not_send_grader(self):
        with patch.object(experiments, "Broker", Policy):
            experiments.run(self.log, None, LOCK, MODEL, CONFIG, deepcopy(MISSION))
        r = self.audit(self.log, "--decision", 3)
        text = json.dumps(r)
        self.assertNotIn("106101", text)
        self.assertNotIn("106102", text)
        self.assertIn("Increment any one integer", text)

    def test_supervised_legacy(self):
        with patch.object(benchmark, "Broker", FakeClient):
            benchmark.run(self.log, None, LOCK, MODEL, FIRST, lambda _: None)
        result = self.audit(self.log)
        self.assertEqual(result["mode"], "benchmark")
        self.assertIn("Existing definitions", json.dumps(result["request"]))
        with self.assertRaises(Refused):
            self.audit(self.log, "--parent", PARENT)

    def test_parent_and_pins(self):
        original = self.audit(CHILD)
        self.assertEqual(original["ancestry"], "unconfirmed")
        bound = self.audit(
            CHILD, "--parent", PARENT, "--expect-journal", original["digest"]
        )
        self.assertEqual(bound["ancestry"], "verified")
        self.assertEqual(bound["matched"], ["journal"])
        for opts in [
            ["--expect-journal", "0" * 64],
            ["--parent", CHOICE],
            ["--decision", 0],
            ["--decision", 1, "--decision=2"],
            ["--decision", 14001],
            ["--expect-driver", "current", "--expect-driver", "current"],
        ]:
            with self.subTest(opts=opts), self.assertRaises(Refused):
                self.audit(CHILD, *opts)

    def test_never_print_before_complete(self):
        rows = events(PARENT)
        for item in ("truncate", "mutate", "tail", "pin"):
            with self.subTest(item=item):
                self.log.unlink(missing_ok=True)
                with evidence.Writer(self.log) as out:
                    for i, event in enumerate(rows[:-1]):
                        out.put(
                            event | dict(task_sha256="0" * 64)
                            if i == 2 and item == "mutate"
                            else event
                        )
                    if item != "truncate":
                        out.commit()
                if item == "tail":
                    with self.log.open("ab") as f:
                        f.write(b"extra\n")
                flags = ["--expect-model", "0" * 64] if item == "pin" else []
                with redirect_stdout(StringIO()) as buf, self.assertRaises(Refused):
                    cli.main(["prompt", str(self.log), *flags])
                self.assertEqual(buf.getvalue(), "")

    def test_matches_mock_http_body(self):
        def transport(docker, identity, task, infer, timeout):
            return dict(
                **infer(),
                task_sha256=broker.text_id(task),
                client_tools=0,
                model_tools=0,
                proof=dict(
                    policy="local-container-1",
                    image=IMAGE,
                    driver_sha256=broker.driver_id(),
                    runtime=expected()["kernel"],
                    removed=True,
                ),
            )

        with (
            patch("provider.HTTPConnection") as http,
            patch.object(broker, "_exchange", transport),
        ):
            conn = http.return_value
            conn.getresponse.side_effect = [reply(x) for x in (TAGS, TAGS, CHAT, TAGS)]
            config = CONFIG | dict(worlds=1, generations=1, workers=1, tries=1)
            experiments.run(
                self.log,
                None,
                LOCK,
                MODEL,
                config,
                experiments.open_goal("Make a counter.", [9]),
            )
            sent = json.loads(conn.request.call_args_list[2].kwargs["body"])
        result = self.audit(self.log)
        self.assertEqual(result["request"], sent)
        human = self.audit(self.log, human=True)
        self.assertIn("Make a counter.", human)
        self.assertIn("Reconstructed", human)
        self.assertNotIn("\x1b", human)

    def test_detached_legacy_schema(self):
        import provider
        from genesis2.request_audit import reconstruct

        with patch.object(benchmark, "Broker", FakeClient):
            benchmark.run(self.log, None, LOCK, MODEL, FIRST, lambda _: None)
        first = reconstruct(self.log)
        self.assertEqual(first["request"]["format"], provider.SCHEMA)
        self.assertIsNot(
            first["request"]["format"]["properties"], provider.SCHEMA["properties"]
        )

    def test_quoted_data_only(self):
        from genesis2 import request_audit

        sample = self.audit(PARENT)
        sample["request"]["messages"][0]["content"] = "hello\x1b[0m\r\n\u202e\nbye"
        with (
            redirect_stdout(StringIO()) as buffer,
            patch.object(request_audit, "dispatch", return_value=sample),
        ):
            cli.main(["prompt", str(PARENT)])
        text = buffer.getvalue()
        self.assertIn(r"hello\x1b[0m\r", text)
        self.assertIn(r"\u202e", text)
        self.assertNotIn("\x1b", text)
        self.assertNotIn("\r", text)
        self.assertNotIn("\u202e", text)

    def test_prompt_parse_errors_omit_sensitive_pin(self):
        with self.assertRaises(Refused) as err:
            self.audit(PARENT, "--expect-d", "SYNTHETIC_CANARY")
        self.assertNotIn("SYNTHETIC_CANARY", str(err.exception))
