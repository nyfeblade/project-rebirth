"""A local spectator with a network-free recorded variant."""

import base64
import hashlib
import json
from pathlib import Path

_ASSETS = Path(__file__).with_name("viewer") / "spectator"


def _digest(text: str) -> str:
    return base64.b64encode(hashlib.sha256(text.encode()).digest()).decode()


def page(events=None) -> bytes:
    """Only an absent event array opts into same-origin polling."""

    def read(name):
        return (_ASSETS / name).read_text(encoding="utf-8")

    css = read("style.css")
    js = read("viewer.js")
    data = ""
    connect = ""
    if events is None:
        js += "\n" + read("live.js")
        connect = "connect-src 'self'; "
    else:
        raw = json.dumps(
            events, sort_keys=True, ensure_ascii=True, allow_nan=False, separators=(",", ":")
        )
        data = base64.b64encode(raw.encode("ascii")).decode()
    policy = (
        "default-src 'none'; base-uri 'none'; form-action 'none'; "
        f"{connect}style-src 'sha256-{_digest(css)}'; script-src 'sha256-{_digest(js)}'"
    )
    return f"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{policy}">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Project Rebirth · Experiment monitor</title>
<style>{css}</style></head>
<body>{read("body.html")}
<div hidden id="data">{data}</div>
<script>{js}</script></body></html>""".encode()
