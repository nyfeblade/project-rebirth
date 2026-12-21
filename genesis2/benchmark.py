"""Exercise Genesis 1's unchanged tasks through a supervised harness."""

from __future__ import annotations

from copy import deepcopy
import engine
from .models import resolve

from .broker import Broker, driver_id, validate_answer, validate_lock
from .evidence import Reader, Writer, opened
from .isolation import require
from .transport import encode


def header(identity, model, config, driver):
    engine.validate(config)
    validate_lock(identity)
    selection = resolve(model)
    return dict(
        format="genesis-benchmark-v2",
        identity=identity,
        model=model,
        config=config,
        digest=selection.digest,
        driver=driver,
    )


def run(path, docker, identity, model, config, observe):
    meta = deepcopy(header(identity, model, config, driver_id()))
    config, identity = meta["config"], meta["identity"]
    with Writer(path) as file:
        file.put(meta)
        client = Broker(
            docker,
            identity,
            model,
            budget=config["budget"],
            mode="benchmark",
            custody=file.check_custody,
        )

        def record(row):
            file.put(row)
            observe(deepcopy(row))

        try:
            engine.Play(config, client.ask, record)
        except BaseException:
            file.failure(attempts=client.requests, last_usage=client.last_usage)
            raise
        return file.commit()


def verify(path, observe, *, on_request=None):
    with opened(path) as source:
        reader = Reader(source)
        meta = reader.take()
        require(
            set(meta) == {"format", "identity", "model", "config", "digest", "driver"}
            and type(meta["config"]) is dict,
            "invalid benchmark header",
        )
        identity, model, config, driver = (
            meta[k] for k in ("identity", "model", "config", "driver")
        )
        require(
            encode(meta) == encode(header(identity, model, config, driver)),
            "benchmark metadata mismatch",
        )
        pending = []

        def answer(prompt, seed):
            row = reader.take()
            pending.append(row)
            a = row.get("answer")
            validate_answer(a, prompt, seed, identity, model, "benchmark", driver)
            if on_request is not None:
                on_request(prompt, seed, mode="benchmark")
            return a

        def check(row):
            actual = pending.pop() if pending else reader.take()
            require(encode(row) == encode(actual), "benchmark replay mismatch")
            observe(deepcopy(row))

        engine.Play(config, answer, check)
        return meta, reader.finish()
