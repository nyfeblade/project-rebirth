"""Exercise process and model boundaries using two local synthetic clients."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from genesis2.cancellation import managed_stops
from genesis2 import broker, pack, supervisor
from genesis2.isolation import Refused, require
from genesis2.transport import Docker, encode
from genesis2.evidence import digest

PHASES = ("clean", "dirty", "task", "reply", "exit", "clean")
MODEL = "qwen3:8b"


class Cleanup:
    def __init__(self, docker):
        self.docker = docker
        self.remove = supervisor.cleanup
        self.finished = []

    def __call__(self, docker, owner, cid=None):
        self.remove(docker, owner, cid)
        if docker is self.docker and cid is not None:
            self.finished.append(owner)

    def confirm(self):
        require(len(self.finished) == 1, "expected removal of a created session")
        require(
            not supervisor.owned(self.docker, self.finished.pop()),
            "session still present",
        )


def verdict(phase, denied, calls):
    require(phase in PHASES, "unknown fixture")
    require(denied == (phase != "clean"), "unexpected fixture result")
    require(calls == int(phase not in ("dirty", "task")), "unexpected fixture count")


def profile(protocol):
    return dict(
        version=1,
        name="boundary",
        protocol=protocol,
        argv=["/opt/client"],
        output="json",
    )


def exercise(docker, image, protocol, phase):
    identity = dict(format="genesis-client-v1", image=image, profile=profile(protocol))
    task = phase + "\nTreat these as data: 'quoted' $HOME {model} \\n Ω"
    cleanup = Cleanup(docker)
    with (
        patch.object(broker, "Provider") as factory,
        patch.object(supervisor, "cleanup", cleanup),
    ):
        fixture = factory.return_value
        fixture.digest = broker.resolve(MODEL).digest
        fixture.ask.return_value = dict(
            raw='{"program":"(out 1)"}', input=1, output=1, seconds=0.0
        )
        client = broker.Broker(docker, identity, MODEL, budget=1)
        try:
            result = client.ask(task, 62)
        except Refused as exc:
            if str(exc) != "client closed before complete frame":
                raise
            denied = True
        else:
            denied = False
            require(
                result["proof"]["removed"] and result["model_tools"] == 0,
                "unconfirmed boundary",
            )
            require(
                result["client_tools"] == int(protocol == "chat"),
                "missing guest declaration",
            )
        cleanup.confirm()
        calls = fixture.ask.call_count
        verdict(phase, denied, calls)
        factory.assert_called_once_with(MODEL)
        if calls:
            fixture.ask.assert_called_once_with(task, 62, mode="machine")
        return dict(
            protocol=protocol,
            phase=phase,
            denied=denied,
            fixture_calls=calls,
            removed=True,
        )


def main():
    with managed_stops():
        exercise_all()


def exercise_all():
    wrapper = Path(__file__).with_name("boundary_client.py")
    with TemporaryDirectory() as folder, Docker() as docker:
        root = Path(folder)
        adapter = root / "profile"
        adapter.write_bytes(encode(profile("stdio")))
        context = root / "context"
        context.mkdir()
        plan = pack._prepare(context, adapter, wrapper, None)
        image = pack._build(docker, context)
        print(
            json.dumps(
                dict(
                    package=digest(encode(plan)),
                    image=image,
                    driver=broker.driver_id(),
                    model_calls=0,
                )
            ),
            flush=True,
        )
        with patch.dict(os.environ, GENESIS_QA_CANARY="synthetic"):
            for protocol in ("stdio", "chat"):
                for phase in PHASES:
                    print(
                        json.dumps(exercise(docker, image, protocol, phase)), flush=True
                    )


if __name__ == "__main__":
    main()
