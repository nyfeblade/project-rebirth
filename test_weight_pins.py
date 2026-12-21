"""Operator-specified weights. Synthetic local metadata, never a live daemon."""

import json
import unittest
from typing import Any
from unittest.mock import patch

from genesis2 import broker, cli
from test_provider import NAME, DIGEST, CHAT, reply
from provider import DIGESTS

LABEL = "lab-code:7b-q4"
SHA = "2" * 64
PIN = LABEL + "@sha256:" + SHA
DETAILS = dict(format="gguf", family="lab", context_length=8192)
CAP = ["completion", "tools"]
ITEM = dict(
    name=LABEL, model=LABEL, size=1 << 31, digest=SHA, details=DETAILS, capabilities=CAP
)
TAGS = dict(models=[ITEM])
SHOW = dict(capabilities=CAP, details=DETAILS, template="{{ .Prompt }}")
REPLY = CHAT | dict(model=LABEL, message=dict(content="{}", role="assistant"))


class LocalModel(unittest.TestCase):
    def setUp(self):
        self.http = self.enterContext(patch("provider.HTTPConnection"))
        self.conn = self.http.return_value

    def queue(self, *items):
        self.conn.getresponse.side_effect = [reply(item) for item in items]

    def chat_paths(self):
        return [c.args[:2] for c in self.conn.request.call_args_list]

    def test_builtin_tags_require_unambiguous_identity(self):
        tag = dict(name=NAME, digest=DIGEST)
        for models in [
            [tag | dict(model="different")],
            [tag, dict(name="other", model=NAME, digest=DIGEST)],
            [tag | dict(remote_model="private")],
            [tag | dict(details=DETAILS | dict(remote_host="private"))],
            [tag | dict(capabilities=["completion", "remote"])],
            [tag | dict(size=False)],
        ]:
            with self.subTest(models=models), self.assertRaises(ValueError):
                self.queue(dict(models=models))
                broker.Provider(NAME)
        self.assertNotIn(("POST", "/api/chat"), self.chat_paths())

    def test_builtin_response_contradictions(self):
        tags = dict(models=[dict(name=NAME, digest=DIGEST)])
        for change in [
            dict(digest=SHA),
            dict(remote_host="private"),
            dict(remote_model="private"),
            dict(message=dict(content="{}", role="user")),
            dict(message=dict(content="{}", role=None)),
            dict(message=dict(content="{}", role="assistant", remote_host="private")),
            dict(message=dict(content="{}", images=["private"])),
        ]:
            self.conn.reset_mock()
            self.queue(tags, tags, CHAT | change, tags)
            with self.subTest(change=change), self.assertRaises(ValueError):
                broker.Provider(NAME).ask("Assigned", 1)
            self.assertEqual(self.chat_paths().count(("POST", "/api/chat")), 1)

    def test_builtin_compatible_omissions(self):
        tag = dict(name=NAME, digest=DIGEST)
        for row in (
            tag,
            tag | dict(model=NAME, details=DETAILS),
            tag | dict(capabilities=CAP),
        ):
            for change in (
                {},
                dict(digest=DIGEST, message=dict(content="{}", role="assistant")),
            ):
                tags = dict(models=[row])
                self.queue(tags, tags, CHAT | change, tags)
                self.assertEqual(broker.Provider(NAME).ask("Assigned", 1)["raw"], "{}")

    def test_explicit_policy(self):
        self.queue(TAGS, SHOW, TAGS, SHOW, REPLY, TAGS, SHOW)
        provider = broker.Provider(PIN)
        self.assertEqual(provider.digest, SHA)
        answer = provider.ask("Canonical objective", 14, mode="machine")
        self.assertEqual(answer["raw"], "{}")
        for call in self.http.call_args_list:
            self.assertEqual(call.args, ("127.0.0.1", 11434))
            self.assertLessEqual(call.kwargs["timeout"], 120)
        checks = [("GET", "/api/tags"), ("POST", "/api/show")]
        self.assertEqual(
            self.chat_paths(), checks * 2 + [("POST", "/api/chat")] + checks
        )
        calls = self.conn.request.call_args_list
        for index in (1, 3, 6):
            self.assertEqual(json.loads(calls[index].kwargs["body"]), dict(model=LABEL))
        payload = json.loads(calls[4].kwargs["body"])
        self.assertEqual(payload["model"], LABEL)
        self.assertEqual(
            payload["messages"], [dict(role="user", content="Canonical objective")]
        )
        self.assertFalse(payload["think"] or payload["stream"] or payload.get("tools"))
        self.assertEqual(
            payload["options"],
            dict(temperature=0, seed=14, num_predict=512, num_ctx=8192),
        )
        self.assertNotIn(PIN, DIGESTS)
        self.assertNotIn(LABEL, DIGESTS)

    def test_malformed_selection_never_connects(self):
        for label in [
            None,
            True,
            {},
            LABEL,
            "/model:4b",
            "alias",
            "alias:",
            "lab:cloud",
            "lab:latest-cloud",
            "lab-cloud:7b",
            "lab:cloud-q4",
            "lab:7b@other",
            "lab../a:7b",
            "https://lab:7b",
            "lab:7b\n",
            "lab:4B",
            "lab:7b?auth=a",
            "lab: 4b",
            "lab:x:7b",
            "a" * 120 + ":b",
            NAME,
        ]:
            ref: Any = label + "@sha256:" + SHA if type(label) is str else label
            if label == LABEL:
                ref = LABEL
            with self.subTest(ref=ref), self.assertRaises(ValueError):
                broker.Provider(ref)
        for ref in (
            PIN + "a",
            PIN[:-1],
            PIN + "\n",
            PIN.upper(),
            LABEL + "@" + SHA,
            LABEL + "@sha256:" + "g" * 64,
        ):
            with self.subTest(ref=ref), self.assertRaises(ValueError):
                broker.Provider(ref)
        self.http.assert_not_called()

    def test_operator_pin_argument(self):
        for label in [PIN, NAME, NAME + "@sha256:" + DIGEST]:
            args = cli.parser().parse_args(
                ["qualify", "client.lock", "--live", "--model", label]
            )
            self.assertEqual(args.model, label)
        self.http.assert_not_called()

    def test_ineligible_manifest(self):
        for entry in (
            dict(remote_model="other"),
            dict(remote_host="relay"),
            dict(server="elsewhere"),
            dict(model="other"),
            dict(digest="a" * 64),
            dict(size=0),
            dict(size=True),
            dict(details={}),
            dict(details=DETAILS | dict(format="remote")),
            dict(capabilities=["embedding"]),
            dict(capabilities=["completion", True]),
        ):
            self.http.reset_mock()
            self.queue(dict(models=[ITEM | entry]))
            with self.subTest(entry=entry), self.assertRaises(ValueError):
                broker.Provider(PIN)
            self.assertEqual(self.chat_paths(), [("GET", "/api/tags")])

    def test_missing_ambiguous(self):
        for matches in ([], [ITEM, ITEM], [ITEM, ITEM | dict(digest="1" * 64)]):
            self.queue(dict(models=matches))
            with self.assertRaises(ValueError):
                broker.Provider(PIN)

    def test_ineligible_description(self):
        for change in (
            dict(remote_model="private"),
            dict(remote_host="private"),
            dict(system="private"),
            dict(messages=[dict(content="private")]),
            dict(capabilities=[]),
            dict(details=DETAILS | dict(family="other")),
            dict(details=DETAILS | dict(format="remote")),
            dict(template=""),
        ):
            self.http.reset_mock()
            self.queue(TAGS, SHOW | change)
            with self.subTest(keys=list(change)), self.assertRaises(ValueError) as err:
                broker.Provider(PIN)
            self.assertNotIn("private", str(err.exception))
            self.assertEqual(
                self.chat_paths(), [("GET", "/api/tags"), ("POST", "/api/show")]
            )

    def test_drift(self):
        for before in (True, False):
            self.http.reset_mock()
            self.queue(
                TAGS,
                SHOW,
                *([] if before else [TAGS, SHOW, REPLY]),
                TAGS,
                SHOW | dict(system="altered"),
            )
            p = broker.Provider(PIN)
            with self.assertRaises(ValueError):
                p.ask("Assigned", 1)
            self.assertEqual(
                self.chat_paths().count(("POST", "/api/chat")), int(not before)
            )

    def test_json_repetition_is_invalid(self):
        data = json.dumps(dict(models=[dict(name=NAME, digest=DIGEST)])).encode()
        for prefix in (b'"models":[],', b'"extra":NaN,', b'"field":1e400,'):
            self.queue(b"{" + prefix + data[1:])
            with self.assertRaises(ValueError):
                broker.Provider(NAME)

    def test_hidden_name_is_not_echoed(self):
        with self.assertRaises(ValueError) as error:
            cli.parser().parse_args(
                ["qualify", "client", "--model", "hidden-name?secret"]
            )
        self.assertNotIn("hidden-name", str(error.exception))

    def test_metadata_deadlines(self):
        self.queue(TAGS, SHOW)
        broker.Provider(PIN)
        for call in self.http.call_args_list:
            self.assertLessEqual(call.kwargs["timeout"], 10)

    def test_nested_remote_fields(self):
        for change in (dict(remote_host="private"), dict(remote_model="private")):
            self.queue(dict(models=[ITEM | dict(details=DETAILS | change)]), SHOW)
            with self.assertRaises(ValueError):
                broker.Provider(PIN)

    def test_explicit_dry_run(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from genesis2.evidence import write_object
        from test_broker import LOCK

        with TemporaryDirectory() as dest:
            path = Path(dest) / "lock"
            write_object(path, LOCK)
            for value, policy in ((PIN, "operator"), (NAME, "built-in")):
                args = cli.parser().parse_args(
                    [
                        "--json",
                        "run",
                        str(path),
                        str(path) + ".out",
                        "--goal",
                        "Choose freely",
                        "--model",
                        value,
                        "--dry-run",
                    ]
                )
                with patch.object(cli, "Docker", side_effect=AssertionError):
                    result = cli.dispatch(args)
                self.assertEqual(result["weight_policy"], policy)
        self.http.assert_not_called()

    def test_explicit_tools_roundtrip(self):
        from genesis2 import interactive, reports
        import test_interactive as fixture

        case = fixture.Interactive()
        case.setUp()
        self.addCleanup(case.doCleanups)
        sig = interactive.run(case.log, None, fixture.LOCK, PIN, **fixture.CONF)
        result = reports.summarize(case.log)
        self.assertEqual(result["model"], PIN)
        self.assertEqual(result["model_digest"], SHA)
        self.assertEqual(result["digest"], sig)
        self.assertEqual(result["weight_policy"], "operator")
        self.http.assert_not_called()

    def test_nested_shapes(self):
        for field, value in (
            ("runner", {"remote_host": "x"}),
            ("runner", "external"),
            ("context_length", False),
            ("context_length", 256),
            ("families", "lab"),
            ("families", [1]),
            ("parameter_size", {"wrong": 0}),
        ):
            self.queue(
                dict(models=[ITEM | dict(details=DETAILS | {field: value})]), SHOW
            )
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                broker.Provider(PIN)
        for change in (
            dict(model_info=dict(remote_host="x")),
            dict(model_info={"lab.context_length": 512}),
            dict(model_info=[1]),
            dict(licenses=[{}]),
            dict(thinking={"links": ["remote"]}),
            dict(parameters=42),
            dict(license=False),
        ):
            self.queue(TAGS, SHOW | change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                broker.Provider(PIN)

    def test_stability(self):
        family = DETAILS | dict(family="changed")
        for row, desc in (
            (ITEM | dict(size=4242), SHOW),
            (ITEM, SHOW | dict(template="changed")),
            (ITEM | dict(details=family), SHOW | dict(details=family)),
        ):
            self.http.reset_mock()
            self.queue(
                TAGS, SHOW, dict(models=[row]), desc, REPLY, dict(models=[row]), desc
            )
            p = broker.Provider(PIN)
            with self.subTest(row=row, desc=desc), self.assertRaises(ValueError):
                p.ask("job", 1)
            self.assertNotIn(("POST", "/api/chat"), self.chat_paths())

    def test_response_consistency(self):
        for change in (
            dict(message=dict(content="{}", role="system")),
            dict(remote_host="x"),
            dict(remote_model="x"),
            dict(digest="1" * 64),
            dict(message=dict(content="{}", role="assistant", remote="x")),
            dict(message=dict(content="{}", role="assistant", images=["x"])),
        ):
            self.queue(TAGS, SHOW, TAGS, SHOW, REPLY | change, TAGS, SHOW)
            with self.subTest(change=change), self.assertRaises(ValueError):
                broker.Provider(PIN).ask("job", 1, mode="machine")

    def test_missing_role_or_structured_metrics(self):
        for change in (
            dict(message=dict(content="{}")),
            dict(done_reason=dict(remote_host="x")),
            dict(total_duration=False),
        ):
            self.queue(TAGS, SHOW, TAGS, SHOW, REPLY | change, TAGS, SHOW)
            with self.subTest(change=change), self.assertRaises(ValueError):
                broker.Provider(PIN).ask("job", 1, mode="machine")

    def test_cache_usage_field(self):
        for count in (0, 14, False, 1.0, -1, 8193):
            self.queue(
                TAGS,
                SHOW,
                TAGS,
                SHOW,
                REPLY | dict(prompt_eval_cached_count=count),
                TAGS,
                SHOW,
            )
            p = broker.Provider(PIN)
            with self.subTest(count=count):
                if type(count) is int and 0 <= count <= 8192:
                    self.assertEqual(p.ask("job", 1, mode="machine")["input"], 14)
                else:
                    with self.assertRaises(ValueError):
                        p.ask("job", 1, mode="machine")

    def test_locality_indicators(self):
        for tag, desc in (
            (TAGS | dict(remote_host="x"), SHOW),
            (TAGS, SHOW | dict(capabilities=["completion", "remote"])),
            (TAGS, SHOW | dict(details=DETAILS | dict(parent_model="lab:cloud"))),
            (TAGS, SHOW | dict(details=DETAILS | dict(families=["lab", "cloud"]))),
            (TAGS, SHOW | dict(model_info={"general.architecture": "remote"})),
        ):
            self.http.reset_mock()
            self.queue(tag, desc)
            with self.subTest(tag=tag, desc=desc), self.assertRaises(ValueError):
                broker.Provider(PIN)
            self.assertNotIn(("POST", "/api/chat"), self.chat_paths())
