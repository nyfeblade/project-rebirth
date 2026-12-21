"""Optional host-only, single-turn Anthropic Messages client."""

from fractions import Fraction
from http.client import HTTPSConnection
import os
from queue import Queue, Empty
import re
import ssl
from threading import Lock, Thread
from time import monotonic

from .isolation import Refused, require
from .transport import decode, encode

MODEL = "claude-opus-5-5"
OUTPUT = 4096
LIMIT = 1 << 20
ERROR = "Opus request refused or incomplete"
COUNT = "/v1/messages/count_tokens"
CREATE = "/v1/messages"


def _request(task):
    schema = dict(type="object", required=["program"], additionalProperties=False,
                  properties={"program": {"type": "string"}})
    return dict(
        model=MODEL,
        messages=[dict(role="user", content=task)],
        output_config=dict(format=dict(type="json_schema", schema=schema)),
    )


def _read_body(reply):
    # HTTPResponse.read(n) can return a valid JSON prefix on premature EOF.
    # getheader joins repeated fields with commas, which both checks reject.
    length = reply.getheader("Content-Length")
    transfer = reply.getheader("Transfer-Encoding")
    if transfer is not None:
        require(length is None and transfer.lower() == "chunked" and reply.chunked, ERROR)
    if length is not None:
        require(re.fullmatch(r"[0-9]{1,10}", length), ERROR)
        require(0 < int(length) <= LIMIT, ERROR)
    raw = reply.read(LIMIT + 1)
    require(len(raw) <= LIMIT, ERROR)
    require(length is None or len(raw) == int(length), ERROR)
    return raw


def _post(path, body, key, seconds):
    # Bound caller wait even if DNS stalls or a peer trickles response bytes.
    deadline = monotonic() + seconds
    results = Queue(maxsize=1)

    def worker():
        result = None
        try:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            context.load_default_certs()
            conn = HTTPSConnection("api.anthropic.com", timeout=seconds, context=context)
            try:
                conn.connect()
                require(monotonic() < deadline, ERROR)
                conn.request("POST", path, body=encode(body), headers={
                    "x-api-key": key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                })
                reply = conn.getresponse()
                require(reply.status == 200, ERROR)
                mime = reply.getheader("Content-Type", "").split(";")[0].strip()
                require(mime.lower() == "application/json", ERROR)
                result = decode(_read_body(reply))
            finally:
                conn.close()
        except Exception:
            result = None
        results.put(result)

    Thread(target=worker, daemon=True).start()
    try:
        result = results.get(timeout=max(0, deadline - monotonic()))
    except Empty:
        result = None
    require(result is not None and monotonic() < deadline, ERROR)
    return result


def _tokens(number, cap):
    require(type(number) is int and 0 < number <= cap, ERROR)
    return number


def _validated(reply, ids, ceiling, key):
    require(reply["type"] == "message" and reply["role"] == "assistant", ERROR)
    require(reply["model"] == MODEL and reply["stop_reason"] == "end_turn", ERROR)
    require(reply.get("stop_sequence") is None, ERROR)
    ident = reply["id"]
    require(re.fullmatch(r"msg_[A-Za-z0-9_-]{1,160}", ident) and ident not in ids, ERROR)
    usage = reply["usage"]
    inputs = _tokens(usage["input_tokens"], ceiling)
    outputs = _tokens(usage["output_tokens"], OUTPUT)
    require(usage.get("service_tier", "standard") == "standard", ERROR)
    require(usage.get("inference_geo") in (None, "global"), ERROR)
    require(usage.get("speed") in (None, "standard"), ERROR)
    for field in ("cache_creation_input_tokens", "cache_read_input_tokens"):
        value = usage.get(field, 0)
        require(type(value) is int and value == 0, ERROR)
    for field in ("cache_creation", "server_tool_use"):
        block = usage.get(field)
        if block is not None:
            require(all(type(n) is int and n == 0 for n in block.values()), ERROR)
    blocks = reply["content"]
    require(type(blocks) is list and blocks and blocks[-1]["type"] == "text", ERROR)
    for item in blocks[:-1]:
        require(item["type"] in ("thinking", "redacted_thinking"), ERROR)
    value = decode(blocks[-1]["text"].encode("utf-8"))
    require(set(value) == {"program"}, ERROR)
    program = value["program"]
    require(re.fullmatch(r"[ -~\t\n]{1,4096}", program) and program.strip(), ERROR)
    require(key not in program, ERROR)
    ids.add(ident)
    return program, inputs, outputs


class Opus:
    """Per-instance accounting in integer microdollars. No automatic retries."""

    def __init__(self, budget_usd: float, max_calls: int):
        require(type(budget_usd) in (int, float) and 0.000001 <= budget_usd <= 1e6,
                "invalid Opus budget")
        require(type(max_calls) is int and 1 <= max_calls <= 1_000_000,
                "invalid Opus call limit")
        self._balance = int(Fraction(str(budget_usd)) * 1_000_000)
        self._calls = max_calls
        self._ids = set()
        self._lock = Lock()
        self._pending = False

    @property
    def remaining_usd(self) -> float:
        return self._balance / 1_000_000

    def complete(self, task: str) -> dict:
        require(self._lock.acquire(blocking=False), ERROR)
        try:
            try:
                return self._complete(task)
            except Exception:
                pass
            # Do not chain exception text, partial response bytes or header values.
            raise Refused(ERROR)
        finally:
            self._lock.release()

    def _complete(self, task):
        require(not self._pending and self._calls > 0, ERROR)
        require(type(task) is str and len(task) <= 65536 and task.strip(), ERROR)
        require(len(task.encode("utf-8")) <= 65536, ERROR)
        key = os.environ.get("ANTHROPIC_API_KEY", "")
        require(re.fullmatch(r"[!-~]{16,512}", key) and key not in task, ERROR)
        require(self._balance >= OUTPUT * 20 + 1026 * 4, ERROR)
        request = _request(task)
        self._calls -= 1
        count = _tokens(_post(COUNT, request, key, 30)["input_tokens"], 32768)
        ceiling = count + 1024 + (count + 3) // 4
        reserve = 4 * ceiling + 20 * OUTPUT
        require(reserve <= self._balance, ERROR)
        self._pending = True
        self._balance -= reserve
        reply = _post(CREATE, dict(request, max_tokens=OUTPUT,
                                   inference_geo="global", service_tier="standard_only"), key, 180)
        program, inputs, outputs = _validated(reply, self._ids, ceiling, key)
        cost = 4 * inputs + 20 * outputs
        self._balance += reserve - cost
        self._pending = False
        return dict(program=program, input=inputs, output=outputs, usd=cost / 1_000_000)
