"""Appended to mcp.py inside the guest. This has no model or host interface."""

from http.client import HTTPConnection
import json
import sys

if __package__:
    from .mcp import Server


def relay(program):
    conn = HTTPConnection("127.0.0.1", int(sys.argv[1]), timeout=20)
    try:
        conn.request("POST", "/step", json.dumps(dict(program=program)).encode("ascii"))
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError("step refused")
        return json.loads(response.read(65536))
    finally:
        conn.close()


if not __package__:
    Server(relay, int(sys.argv[2]), "Use step.").serve(
        sys.stdin.buffer, sys.stdout.buffer
    )
