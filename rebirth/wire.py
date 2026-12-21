"""Rebirth v1. One trusted inference adapter, one explicit text response per call."""

import json
import os
import re
import secrets
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from genesis2.isolation import Refused, require

VERSION = "rebirth/1"
CAP = 256 * 1024
HERE = Path(__file__).resolve().parent


def unique(pairs):
    row = dict(pairs)
    require(len(row) == len(pairs), "Duplicate JSON key")
    return row


def parse(raw, request):
    require(
        len(raw) <= CAP and raw.endswith(b"\n") and raw.count(b"\n") == 1,
        "Expected one JSON line",
    )
    try:
        r = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise Refused("Malformed response") from exc
    require(
        type(r) is dict
        and set(r) == {"protocol", "id", "text", "input_tokens", "output_tokens"},
        "Unexpected response fields",
    )
    require(
        r["protocol"] == VERSION and r["id"] == request["id"], "Mismatched response"
    )
    require(
        all(
            type(r[k]) is int and 0 <= r[k] <= 10**9
            for k in ("input_tokens", "output_tokens")
        ),
        "Bad usage counters",
    )
    require(
        isinstance(r["text"], str)
        and r["text"].strip()
        and "\0" not in r["text"]
        and not re.search(r"[\ud800-\udfff]", r["text"]),
        "Invalid agent text",
    )
    return {
        "program": r["text"],
        "input": r["input_tokens"],
        "output": r["output_tokens"],
    }


def invoke(argv, env, packet, timeout):
    body = json.dumps(packet, ensure_ascii=True).encode() + b"\n"
    require(len(body) <= 1024 * 1024, "Request exceeds 1 MiB")
    deadline = time.monotonic() + timeout
    with tempfile.TemporaryDirectory() as cwd, tempfile.TemporaryFile() as task:
        task.write(body)
        task.seek(0)
        with subprocess.Popen(
            argv,
            stdin=task,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            cwd=cwd,
            env=env,
            start_new_session=True,
        ) as proc:
            try:
                buf = bytearray()
                while True:
                    ready = select.select(
                        [proc.stdout], [], [], max(0, deadline - time.monotonic())
                    )[0]
                    if not ready or time.monotonic() >= deadline:
                        raise TimeoutError("Agent timed out")
                    chunk = os.read(proc.stdout.fileno(), 16384)
                    if not chunk:
                        break
                    buf.extend(chunk)
                    require(len(buf) <= CAP, "Response exceeds 256 KiB")
                require(
                    proc.wait(timeout=max(0.01, deadline - time.monotonic())) == 0,
                    "Agent process failed",
                )
                return parse(bytes(buf), packet)
            finally:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass


class Client:
    def __init__(self, record, base, experiment):
        self.name = record["name"]
        self.experiment = experiment
        require(
            isinstance(self.name, str)
            and re.fullmatch("[A-Za-z][A-Za-z0-9_-]{0,23}", self.name),
            "Choose a short agent name",
        )
        self.env = {"PATH": os.environ.get("PATH", os.defpath), "LANG": "C.UTF-8"}
        provider = record.get("provider", "stdio")
        if provider == "stdio":
            require(
                set(record) <= {"name", "argv", "pass_env", "provider"},
                "Unknown adapter property",
            )
            argv = record.get("argv")
            require(
                type(argv) is list
                and argv
                and all(type(x) is str and x and "\0" not in x for x in argv),
                "Expected argv array",
            )
            self.argv = [
                str((base / x[2:]).resolve()) if x.startswith("./") else x for x in argv
            ]
            require(shutil.which(self.argv[0]), "Adapter executable missing")
            keys = record.get("pass_env", [])
            require(
                type(keys) is list
                and all(
                    isinstance(k, str)
                    and re.fullmatch("[A-Za-z_][A-Za-z0-9_]*", k)
                    and k in os.environ
                    for k in keys
                ),
                "Missing or invalid environment variable",
            )
        else:
            require(
                provider in ("claude", "codex", "antigravity")
                and set(record) == {"provider", "name", "model"},
                "Unknown client or fields",
            )
            model = record["model"]
            require(
                type(model) is str
                and re.fullmatch("[a-zA-Z0-9][A-Za-z0-9_.:-]{0,127}", model),
                "Bad model identity",
            )
            self.argv = [
                sys.executable,
                "-I",
                "-B",
                str(HERE / "signed_in.py"),
                provider,
                model,
            ]
            keys = [name for name in ("HOME", "LOGNAME", "USER") if name in os.environ]
        self.env.update({k: os.environ[k] for k in keys})

    def ask(self, task, kind, timeout):
        packet = {
            "protocol": VERSION,
            "id": secrets.token_hex(16),
            "experiment": self.experiment,
            "participant": self.name,
            "kind": kind,
            "timeout_seconds": timeout,
            "prompt": task,
        }
        return invoke(self.argv, self.env, packet, timeout)

    def complete(self, task, *, raw_c=False, timeout=280):
        return self.ask(task, "c17" if raw_c else "loom", timeout)

    def message(self, task, *, raw_c, timeout):
        return self.ask(task, "message", timeout)


def load(path, experiment):
    records = json.loads(path.read_text(), object_pairs_hook=unique)
    require(
        type(records) is dict
        and set(records) == {"protocol", "agents"}
        and records["protocol"] == VERSION,
        "Expected a rebirth/1 configuration",
    )
    agents = records["agents"]
    require(
        type(agents) is list
        and len(agents) == (2 if experiment in ("tideglass", "team") else 1),
        "Wrong number of agents",
    )
    clients = {}
    for record in agents:
        require(type(record) is dict and "name" in record, "Missing agent name")
        c = Client(record, path.parent, experiment)
        require(c.name not in clients, "Duplicate participant")
        clients[c.name] = c
    return clients
