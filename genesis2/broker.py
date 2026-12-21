"""Trusted policy. The client never picks provider, task, tools, budget or seed."""

from __future__ import annotations

from copy import deepcopy
import hashlib
import math
import re
from time import monotonic

from .models import Provider, resolve
from .isolation import image_id, require
from .profiles import builtin, validate
from .supervisor import driver_source, expected, session
from .transport import check_text, encode

TEST_TASK = "Genesis protocol qualification. Return the requested identity transaction."
TEST_REPLY = '{"program":"(out (in 0))"}'


def text_id(value: str):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def driver_id():
    return text_id(driver_source())


def lock(name, image):
    return validate_lock(
        dict(format="genesis-client-v1", profile=builtin(name), image=image)
    )


def validate_lock(obj):
    require(
        type(obj) is dict
        and set(obj) == {"format", "profile", "image"}
        and obj["format"] == "genesis-client-v1",
        "invalid client lock",
    )
    image_id(obj["image"])
    validate(obj["profile"])
    return obj


def _integer(v, limit):
    return type(v) is int and 0 <= v <= limit


def _usage(value):
    require(
        type(value) is dict
        and set(value) == {"raw", "input", "output", "seconds"}
        and type(value["raw"]) is str
        and 0 < len(value["raw"]) <= 65536
        and _integer(value["input"], 8192)
        and _integer(value["output"], 512)
        and type(value["seconds"]) is float
        and math.isfinite(value["seconds"])
        and 0 <= value["seconds"] < 1e6,
        "invalid model result",
    )
    check_text(value["raw"])


def validate_task(task):
    require(type(task) is str, "expected text task")
    check_text(task)
    require(
        0 < len(task.encode()) <= 7168
        and not any(ord(ch) < 32 and ch not in "\n\t" for ch in task)
        and task == task.strip(),
        "task must be trimmed UTF-8 text within 7168 bytes",
    )


def validate_seed(seed):
    require(_integer(seed, 2**31 - 1), "invalid seed")


def _exchange(docker, identity, task, infer, timeout):
    validate_lock(identity)
    validate_task(task)
    with session(docker, identity["image"], timeout=timeout) as client:
        client.wire.send(dict(op="run", profile=identity["profile"], task=task))
        req = client.wire.read()
        require(
            type(req) is dict
            and set(req) == {"kind", "task_sha256", "client_tools"}
            and req["kind"] == "inference"
            and req["task_sha256"] == text_id(task)
            and _integer(req["client_tools"], 256),
            "client did not request assigned task",
        )
        reply = infer()
        _usage(reply)
        client.wire.send(
            dict(
                kind="completion",
                raw=reply["raw"],
                input=reply["input"],
                output=reply["output"],
            )
        )
        require(
            client.wire.read() == dict(kind="result", text=reply["raw"]),
            "client result does not match provider response",
        )
    return dict(
        **reply,
        proof=client.proof(),
        task_sha256=text_id(task),
        client_tools=req["client_tools"],
        model_tools=0,
    )


def qualify(docker, identity):
    def fixture():
        return dict(raw=TEST_REPLY, input=0, output=0, seconds=0.0)

    return dict(kind="fixture", **_exchange(docker, identity, TEST_TASK, fixture, 60))


def validate_answer(item, task, seed, identity, model, mode, driver):
    validate_task(task)
    validate_seed(seed)
    validate_lock(identity)
    require(
        type(driver) is str and re.fullmatch("[0-9a-f]{64}", driver),
        "invalid driver identity",
    )
    require(
        type(item) is dict
        and set(item)
        == {
            "raw",
            "input",
            "output",
            "seconds",
            "proof",
            "task_sha256",
            "client_tools",
            "model_tools",
            "model",
            "digest",
            "mode",
            "seed",
            "elapsed",
        },
        "invalid answer fields",
    )
    _usage({k: item[k] for k in ["raw", "input", "output", "seconds"]})
    require(
        item["task_sha256"] == text_id(task)
        and type(item["seed"]) is int
        and item["seed"] == seed
        and item["mode"] == mode
        and mode in ("machine", "benchmark", "strategy")
        and item["model"] == model
        and item["digest"] == resolve(model).digest
        and _integer(item["model_tools"], 0)
        and _integer(item["client_tools"], 256)
        and type(item["elapsed"]) is float
        and item["seconds"] <= item["elapsed"] < 1e6,
        "inconsistent client evidence",
    )
    proof = dict(
        policy="local-container-1",
        image=identity["image"],
        driver_sha256=driver,
        runtime=expected()["kernel"],
        removed=True,
    )
    require(
        type(item["proof"]) is dict and encode(item["proof"]) == encode(proof),
        "runtime evidence mismatch",
    )


class Broker:
    def __init__(
        self, docker, identity, model, *, budget: int, mode="machine", custody=None
    ):
        require(type(budget) is int and 1 <= budget <= 14000, "invalid call budget")
        resolve(model)
        require(
            mode in ("machine", "benchmark", "strategy"),
            "unsupported model or action mode",
        )
        self.docker = docker
        self.identity = deepcopy(validate_lock(identity))
        self.model = model
        self.mode = mode
        self.budget = budget
        self.custody = custody
        self.driver = driver_id()
        self.provider = Provider(model)
        self.requests = 0
        self.last_usage = None

    def ask(self, task, seed):
        validate_seed(seed)
        if self.custody is not None:
            self.custody()
        require(self.requests < self.budget, "model call budget exhausted")
        start = monotonic()
        self.last_usage = None

        def infer():
            require(self.requests < self.budget, "model call budget exhausted")
            # Client startup can take time. Check again after its request.
            if self.custody is not None:
                self.custody()
            self.requests += 1
            reply = self.provider.ask(task, seed, mode=self.mode)
            _usage(reply)
            self.last_usage = {k: reply[k] for k in ("input", "output", "seconds")}
            return reply

        result = _exchange(self.docker, self.identity, task, infer, 420)
        result.update(
            mode=self.mode,
            model=self.model,
            digest=self.provider.digest,
            seed=seed,
            elapsed=monotonic() - start,
        )
        validate_answer(
            result, task, seed, self.identity, self.model, self.mode, self.driver
        )
        return result
