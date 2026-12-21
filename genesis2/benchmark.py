"""Exercise Genesis 1's unchanged tasks through a supervised harness."""

from __future__ import annotations

import engine
from provider import DIGESTS

from .broker import Broker, driver_id, validate_answer, validate_lock
from .evidence import Reader, Writer, opened
from .isolation import require
from .transport import encode


def header(identity, model, config, driver):
    engine.validate(config)
    validate_lock(identity)
    require(type(model) is str and model in DIGESTS, "unsupported model")
    return dict(
        format="genesis-benchmark-v2",
        identity=identity,
        model=model,
        config=config,
        digest=DIGESTS[model],
        driver=driver,
    )


def run(path, docker, identity, model, config, observe):
    meta = header(identity, model, config, driver_id())
    with Writer(path) as file:
        file.put(meta)
        client = Broker(
            docker, identity, model, budget=config["budget"], mode="benchmark"
        )

        def record(row):
            file.put(row)
            observe(row)

        try:
            engine.Play(config, client.ask, record)
        except BaseException:
            file.put(
                dict(
                    failed=True, attempts=client.requests, last_usage=client.last_usage
                )
            )
            raise
        return file.commit()


def verify(path, observe):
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
            return a

        def check(row):
            actual = pending.pop() if pending else reader.take()
            require(encode(row) == encode(actual), "benchmark replay mismatch")
            observe(row)

        engine.Play(config, answer, check)
        return meta, reader.finish()
