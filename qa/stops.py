"""Opt-in, local Docker stop and recovery campaign. No real inference."""

from pathlib import Path
import argparse
import json
import secrets
import signal
from tempfile import TemporaryDirectory

from genesis2 import supervisor as s
from genesis2.broker import TEST_TASK, text_id, validate_lock
from genesis2.cancellation import managed_stops, ownership_transition
from genesis2.evidence import Reader, Writer, read_object, opened
from genesis2.isolation import Refused, require


class StopProbe(s.Docker):
    """Only send a signal to this Python process."""

    def arm(self, phase, number):
        self.phase = phase
        self.number = number
        self.owner = None
        self.cid = None
        self.sent = False

    def stop_at(self, point):
        if self.phase == point and not self.sent:
            self.sent = True
            signal.raise_signal(self.number)

    def run(self, *args, **kw):
        if args[0] == "rm":
            self.stop_at("removal")
        data = super().run(*args, **kw)
        if args[0] == "create":
            self.cid = s.container_id(data.decode("ascii").strip())
            info = super().inspect("container", self.cid)
            self.owner = s.token(info["Config"]["Labels"][s.OWNER])
            require(info["Name"] == "/genesis-" + self.owner, "guest identity changed")
            self.stop_at("creation")
        return data

    def inspect(self, kind, ident):
        result = super().inspect(kind, ident)
        if kind == "container" and result["State"]["Running"]:
            self.stop_at("preauthorization")
        return result


def refused(operation, *args):
    try:
        operation(*args)
    except Refused as exc:
        return str(exc)
    raise AssertionError("unexpected success")


def check_stop(d, lock, path, phase, number):
    image = lock["image"]
    d.arm(phase, number)
    client = None
    try:
        with managed_stops(), Writer(path) as out:
            out.put(dict(phase=phase))
            with s.session(d, image, timeout=60) as client:
                if phase == "inference":
                    require(
                        "stopped guest" in refused(s.recover, d, image, d.owner),
                        "unexpected running recovery",
                    )
                    client.wire.send(
                        dict(op="run", profile=lock["profile"], task=TEST_TASK)
                    )
                    req = client.wire.read()
                    require(
                        req["kind"] == "inference"
                        and req["task_sha256"] == text_id(TEST_TASK),
                        "missing inference",
                    )
                    d.stop_at("inference")
                client.wire.send(dict(op="probe"))
                require(client.wire.read() == dict(kind="probed"), "missing probe")
            out.commit()
    except KeyboardInterrupt as error:
        if str(error) != number.name:
            raise
    require(d.sent and d.owner and not s.owned(d, d.owner), "probe failed cleanup")
    if client is not None:
        refused(client.proof)
    with opened(path) as file:
        reader = Reader(file)
        require(
            reader.take() == dict(phase=phase) and "aborted" in refused(reader.finish),
            "missing aborted footer",
        )
    print(
        json.dumps(
            dict(
                phase=phase,
                signal=number.name,
                model_calls=0,
                removed=True,
                aborted=True,
            )
        ),
        flush=True,
    )


def recover_created(d, image):
    with managed_stops():
        _manual(d, image)


def _manual(d, image):
    d.arm(None, None)
    owner = secrets.token_hex(16)
    script = s.driver_source()
    d.preflight()
    s.check_image(d.inspect("image", image), image)
    try:
        with ownership_transition():
            cid = s.container_id(
                d.run(*s.create_args(image, owner, script)).decode("ascii").strip()
            )
        require(
            s.recover(d, image, owner) == cid and not s.owned(d, owner),
            "manual recovery failed",
        )
    finally:
        with ownership_transition():
            if s.owned(d, owner):
                s.cleanup(d, owner, d.cid)
    print(json.dumps(dict(phase="manual", removed=True)), flush=True)


def check_signals():
    for number in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        handler = signal.getsignal(number)
        require(
            handler is signal.SIG_DFL
            or (number == signal.SIGINT and handler is signal.default_int_handler),
            "run the stop probe in a foreground shell with default signal handlers",
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lock", type=Path)
    args = parser.parse_args()
    check_signals()
    lock = validate_lock(read_object(args.lock))
    with StopProbe() as docker, TemporaryDirectory() as folder:
        for number in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            for phase in ("creation", "preauthorization", "inference", "removal"):
                check_stop(
                    docker, lock, Path(folder) / f"{number.name}-{phase}", phase, number
                )
        recover_created(docker, lock["image"])
