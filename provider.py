"""Trusted loopback adapter for the two locally verified Qwen3 manifests."""

from copy import deepcopy
from http.client import HTTPConnection, HTTPException
import json
import math
import socket
from threading import Timer
from time import monotonic

DIGESTS = {
    'qwen3:4b': '359d7dd4bcdab3d86b87d73ac27966f4dbb9f5efdfcc75d34a8764a09474fae7',
    'qwen3:8b': '500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41',
}
SCHEMA = {
    'type': 'object', 'required': ['write', 'run'], 'additionalProperties': False,
    'properties': {
        'write': {'type': 'object', 'additionalProperties': {'type': ['string', 'null']}},
        'run': {'type': 'string'},
    },
}
LIMIT = 1 << 20


def _interrupt(sock):
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass  # Connection already closed.


def _pairs(pairs):
    item = dict(pairs)
    if len(item) != len(pairs):
        raise ValueError("Duplicate field in local inference response")
    return item


def _float(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("Nonfinite number in local inference response")
    return number


def _request(payload=None, *, metadata=False, describe=None):
    if metadata:
        if payload is not None:
            raise ValueError("Unexpected metadata request body")
        if describe is not None:
            payload = dict(model=describe)
    elif describe is not None:
        raise ValueError("Unexpected model description")
    timeout = 10 if metadata else 120
    body = json.dumps(payload).encode() if payload is not None else None
    if body and len(body) > 65536:
        raise ValueError('Inference request too large')
    deadline = monotonic() + timeout
    conn = HTTPConnection('127.0.0.1', 11434, timeout=timeout)
    try:
        conn.connect()
        # A socket timeout alone would allow a slow stream to run indefinitely.
        timer = Timer(max(0, deadline - monotonic()), _interrupt, (conn.sock,))
        timer.daemon = True
        timer.start()
        try:
            if body:
                route = '/api/show' if metadata else '/api/chat'
                conn.request('POST', route, body=body,
                             headers={'Content-Type': 'application/json'})
            else:
                conn.request('GET', '/api/tags')
            response = conn.getresponse()
            try:
                if response.status != 200:
                    raise OSError(f'Ollama HTTP {response.status}')
                raw = response.read(LIMIT + 1)
                if len(raw) > LIMIT or response.length:
                    raise ValueError('Oversized or truncated response')
            finally:
                response.close()
        finally:
            timer.cancel()
        if monotonic() >= deadline:
            raise TimeoutError('Ollama deadline exceeded')
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs,
                          parse_constant=_float, parse_float=_float)
        if not isinstance(data, dict) or 'error' in data:
            raise ValueError('Invalid Ollama response')
        return data
    except (HTTPException, RecursionError) as exc:
        raise OSError('Malformed Ollama response') from exc
    finally:
        conn.close()


def completion_payload(model, prompt, seed, *, mode, choices=None):
    """Build the single user request without a connection or model lookup."""
    if choices is not None and mode != "choice":
        raise ValueError("Unexpected task selection")
    if mode == "machine":
        schema = dict(type="object", required=["program"], additionalProperties=False,
                      properties={"program":dict(type="string")})
    elif mode == "strategy":
        schema = dict(type="object", required=["strategy"], additionalProperties=False,
                      properties={"strategy": dict(type="string", enum=["once", "batch"])})
    elif mode == "decision":
        schema = dict(type="object", required=["program", "finish"], additionalProperties=False,
                      properties={"program": dict(type="string"), "finish": dict(type="boolean")})
    elif mode == "choice":
        if (type(choices) is not tuple or not 1 <= len(choices) <= 10
                or not all(type(n) is int and 1 <= n <= 10 for n in choices)
                or tuple(n for n in range(1,11) if n in choices) != choices):
            raise ValueError("Expected active assignment numbers")
        schema = dict(type="object", required=["task", "program", "finish"],
                      additionalProperties=False,
                      properties=dict(task=dict(type="integer", enum=list(choices)),
                                      program=dict(type="string"), finish=dict(type="boolean")))
    elif mode == "benchmark":
        schema = deepcopy(SCHEMA)
    else:
        raise ValueError("Unsupported action type")
    if not isinstance(prompt, str) or len(prompt) > 32768 or type(seed) is not int:
        raise ValueError('Invalid inference request')
    return dict(
        model=model, messages=[dict(role='user', content=prompt)],
        stream=False, think=False, format=schema,
        options=dict(temperature=0, num_predict=512, num_ctx=8192, seed=seed),
    )


class Provider:
    def __init__(self, model):
        if model not in DIGESTS:
            raise ValueError('Unsupported model')
        self.model = model
        self.digest = DIGESTS[model]
        self._check()

    def _check(self):
        models = _request().get('models')
        if isinstance(models, list):
            matches = [m for m in models if isinstance(m, dict) and m.get('name') == self.model]
            if (len(matches) == 1 and matches[0].get('digest') == self.digest
                    and not matches[0].get('remote_host')):
                return
        raise ValueError(f'Expected local {self.model} with digest {self.digest}')

    def _check_response(self, data):
        """Hook for stricter operator-selected model identities."""

    def ask(self, prompt, seed, *, mode="benchmark", choices=None):
        payload = completion_payload(self.model, prompt, seed, mode=mode, choices=choices)
        start = monotonic()
        self._check()
        data = _request(payload)
        self._check()
        self._check_response(data)
        message = data.get('message')
        given, generated = data.get('prompt_eval_count'), data.get('eval_count')
        if (data.get('model') != self.model or data.get('done') is not True
                or not isinstance(message, dict) or message.get('tool_calls')
                or not isinstance(message.get('content'), str)
                or len(message["content"]) > 65536
                or type(given) is not int or not 0 <= given <= 8192
                or type(generated) is not int or not 0 <= generated <= 512):
            raise ValueError('Invalid Ollama completion or token counts')
        return dict(raw=message['content'], input=given, output=generated,
                    seconds=monotonic() - start)
