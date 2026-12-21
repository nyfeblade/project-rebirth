"""Hermetic tests for the optional host-only Messages adapter."""

from http.client import HTTPResponse
from io import BytesIO
import json
import os
import unittest
import threading
from unittest.mock import Mock, patch

from genesis2 import opus


KEY = "sk-ant-synthetic-auth-value"
TASK = "Private test prompt"


def answer(program="(out 2)"):
    return dict(
        id="msg_01ABcD", type="message", role="assistant", model="claude-opus-5-5",
        stop_reason="end_turn", stop_sequence=None,
        usage=dict(input_tokens=100, output_tokens=200, service_tier="standard",
                   cache_creation_input_tokens=0, cache_read_input_tokens=0),
        content=[dict(type="thinking", thinking="", signature="opaque"),
                 dict(type="text", text=json.dumps(dict(program=program)))],
    )


def response(value, status=200):
    result = Mock(status=status)
    result.read.return_value = value if isinstance(value, bytes) else json.dumps(value).encode()
    result.getheader.side_effect = {
        "Content-Type": "application/json; charset=utf-8",
        "Content-Length": str(len(result.read.return_value)),
    }.get
    return result


def framed(value, kind):
    body = json.dumps(value).encode()
    length = f"Content-Length: {len(body)}\r\n"
    chunked = "Transfer-Encoding: chunked\r\n"
    headers = {
        "truncated": f"Content-Length: {len(body) + 1}\r\n",
        "duplicate": length * 2,
        "mixed": chunked + length,
        "unsupported": "Transfer-Encoding: custom\r\n",
        "chunked": chunked,
        "unfinished": chunked,
        "exact": length,
    }[kind]
    if chunked in headers:
        body = f"{len(body):x}\r\n".encode() + body + b"\r\n"
        if kind != "unfinished":
            body += b"0\r\n\r\n"
    wire = "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n" + headers + "\r\n"
    sock = Mock()
    sock.makefile.return_value = BytesIO(wire.encode() + body)
    reply = HTTPResponse(sock)
    reply.begin()
    return reply


class Messages(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {
            "ANTHROPIC_API_KEY": KEY, "ANTHROPIC_BASE_URL": "http://invalid",
            "HTTPS_PROXY": "http://invalid",
        }, clear=True))
        self.enterContext(patch.object(opus.ssl.SSLContext, "load_default_certs"))
        self.factory = self.enterContext(patch.object(opus, "HTTPSConnection"))
        self.conn = self.factory.return_value
        self.count = response({"input_tokens": 100})

    def fail_closed(self, client, task=TASK):
        with self.assertRaises(ValueError) as caught:
            client.complete(task)
        for s in (KEY, TASK, "SENSITIVE"):
            self.assertNotIn(s, str(caught.exception))
        self.assertIsNone(caught.exception.__context__)

    def test_success(self):
        client = opus.Opus(1.0, 1)
        program = "x = 2\nif x:\n\tprint(x)"
        self.conn.getresponse.side_effect = [self.count, response(answer(program))]
        self.assertEqual(client.complete(TASK), dict(
            program=program, input=100, output=200, usd=0.0044))
        self.assertEqual(client.remaining_usd, 0.9956)
        self.fail_closed(client)
        self.assertEqual(self.factory.call_count, 2)
        for call in self.factory.call_args_list:
            self.assertEqual(call.args[0], "api.anthropic.com")
            self.assertGreater(call.kwargs["timeout"], 0)
        count, paid = self.conn.request.call_args_list
        self.assertEqual(count.args, ("POST", "/v1/messages/count_tokens"))
        self.assertEqual(paid.args, ("POST", "/v1/messages"))
        payload = json.loads(paid.kwargs["body"])
        self.assertEqual(payload.pop("max_tokens"), 4096)
        self.assertEqual(payload.pop("inference_geo"), "global")
        self.assertEqual(payload.pop("service_tier"), "standard_only")
        self.assertEqual(json.loads(count.kwargs["body"]), payload)
        self.assertEqual(payload["output_config"]["format"]["schema"]["required"], ["program"])
        for call in (count, paid):
            self.assertEqual(call.kwargs["headers"]["x-api-key"], KEY)
            self.assertNotIn(KEY.encode(), call.kwargs["body"])
        self.assertEqual(self.conn.close.call_count, 2)

    def test_local(self):
        for b, n in [(0,1), (-1,1), (True,1), (float("nan"),1),
                     (float("inf"),1), (1,False), (1,0), (1,1.0)]:
            with self.assertRaises(ValueError):
                opus.Opus(b, n)
        for task in (False, " ", "é"*32769, "\udcff", KEY):
            self.fail_closed(opus.Opus(1, 1), task)
        for key in ("", "x\nSENSITIVE", " ", "é"):
            os.environ["ANTHROPIC_API_KEY"] = key
            with self.assertRaises(ValueError):
                opus.Opus(1, 1).complete(TASK)
        self.factory.assert_not_called()

    def test_preflight(self):
        for value in [True, 0, -1, 32769, 1.5, None, "100", 100]:
            client = opus.Opus(0.086515, 1)
            self.conn.getresponse.return_value = response({"input_tokens":value})
            self.conn.request.reset_mock()
            self.fail_closed(client)
            self.fail_closed(client)
            self.assertEqual(client.remaining_usd, 0.086515)
            self.assertEqual(self.conn.request.call_count, 1)
        self.conn.getresponse.side_effect = [self.count, response(answer())]
        self.assertEqual(opus.Opus(.086516,1).complete(TASK)["input"], 100)

    def test_malformed(self):
        changes = [dict(id=""), dict(id="SENSITIVE"), dict(model="other"),
                   dict(role="user"), dict(type="error"), dict(stop_reason="max_tokens"),
                   dict(stop_reason="refusal"), dict(stop_sequence="x"), dict(content=[]),
                   dict(content=[dict(type="tool_use")]), dict(usage={})]
        for name, vals in dict(input_tokens=[0,True,1150], output_tokens=[1.5,0,4097],
                               cache_creation_input_tokens=[False,1], cache_read_input_tokens=[3],
                               service_tier=["priority"], speed=["fast"], inference_geo=["us"]).items():
            changes.extend(dict(usage=answer()["usage"] | {name:v}) for v in vals)
        for raw in ['{"program":"x","program":"y"}','{"program":"x","extra":1}', '[]']:
            changes.append(dict(content=[dict(type="text", text=raw)]))
        for p in (1, "", " ", "x"*4097, "é", "\r", "x\x00", "x\x7f", KEY):
            changes.append(answer(p))
        for change in changes:
            with self.subTest(change=change):
                client = opus.Opus(1, 2)
                self.conn.getresponse.side_effect = [self.count, response(answer() | change)]
                self.conn.request.reset_mock()
                self.fail_closed(client)
                self.assertEqual(client.remaining_usd, .913484)
                self.fail_closed(client)
                self.assertEqual(self.conn.request.call_count, 2)

    def test_transport(self):
        for result in (TimeoutError(KEY), response(b"\xff"), response(b"{" + b"x"*1100000),
                       response(b'{"input_tokens":1,"input_tokens":1}'),
                       response(b'{"input_tokens":1,"v":NaN}'),
                       response({}, 307), response({}, 429), response({}, 503)):
            self.conn.getresponse.side_effect = [result]
            self.conn.request.reset_mock()
            self.fail_closed(opus.Opus(1,1))
            self.assertEqual(self.conn.request.call_count, 1)

    def test_duplicate_message(self):
        client = opus.Opus(1,2)
        self.conn.getresponse.side_effect = [self.count, response(answer())]*2
        client.complete(TASK)
        self.fail_closed(client)

    def test_paid_timeout(self):
        client = opus.Opus(1, 3)
        self.conn.getresponse.side_effect = [self.count, TimeoutError(KEY)]
        self.fail_closed(client)
        self.assertEqual(client.remaining_usd, .913484)
        self.fail_closed(client)
        self.assertEqual(self.conn.request.call_count, 2)

    def test_deadline_before_send(self):
        caller = threading.current_thread()

        def clock():
            return 0 if threading.current_thread() == caller else 55

        with patch.object(opus, "monotonic", side_effect=clock):
            self.fail_closed(opus.Opus(1, 1))
        self.conn.request.assert_not_called()

    def test_oversized_valid_body(self):
        self.conn.getresponse.return_value = response(b'{"input_tokens":1}' + b' ' * 1048576)
        self.fail_closed(opus.Opus(1,1))
        self.assertEqual(self.conn.request.call_count, 1)

    def test_http_framing(self):
        count = {"input_tokens": 100}
        for kind in ("truncated", "duplicate", "mixed", "unsupported", "unfinished"):
            for paid in (False, True):
                with self.subTest(kind=kind, paid=paid):
                    client = opus.Opus(1, 1)
                    self.conn.request.reset_mock()
                    self.conn.getresponse.side_effect = [
                        framed(count, "exact" if paid else kind),
                        framed(answer(), kind if paid else "exact"),
                    ]
                    self.fail_closed(client)
                    self.assertEqual(self.conn.request.call_count, 2 if paid else 1)
                    self.assertEqual(client.remaining_usd, .913484 if paid else 1)
        for kind in ("exact", "chunked"):
            self.conn.getresponse.side_effect = [framed(count, kind), framed(answer(), kind)]
            self.assertEqual(opus.Opus(1, 1).complete(TASK)["usd"], .0044)
