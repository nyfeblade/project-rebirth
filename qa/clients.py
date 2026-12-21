"""Run only with explicitly supplied approved Docker image IDs."""

import argparse
import hashlib
import json
from genesis2.supervisor import Docker, session
from genesis2.profiles import builtin


def qualification(docker, name, image):
    task = 'GENESIS TASK\nReturn an action for the input. Payload has "quotes", braces {} and spaces.'
    raw = '{"program":"(out 13)"}'
    with session(docker, image, timeout=60) as client:
        client.wire.send(dict(op="run", profile=builtin(name), task=task))
        request = client.wire.read()
        assert (
            request["kind"] == "inference"
            and request["task_sha256"] == hashlib.sha256(task.encode()).hexdigest()
        )
        client.wire.send(dict(kind="completion", raw=raw, input=5, output=3))
        assert client.wire.read() == dict(kind="result", text=raw)
    print(
        json.dumps(dict(client=name, request=request, proof=client.proof())), flush=True
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("clients", nargs="+", help="name=sha256:...")
    args = parser.parse_args()
    with Docker() as docker:
        for pair in args.clients:
            qualification(docker, *pair.split("=", 1))
