"""Static, offline and self-contained reports. No journal text enters markup."""

import base64
import hashlib
import os
from pathlib import Path

from .evidence import new_file
from .timeline import collect
from .transport import encode

ASSETS = Path(__file__).with_name("viewer")


def _hash(text):
    return base64.b64encode(hashlib.sha256(text.encode()).digest()).decode("ascii")


def render(page, *, score=False, challenge=False):
    assets = ASSETS / "score" if score else ASSETS
    title = "Stream assessment" if score else "World report"
    if challenge:
        assets, title = ASSETS / "challenge", "Tool trials"
    css = (assets / "style.css").read_text(encoding="utf-8")
    body = (assets / "body.html").read_text(encoding="utf-8")
    script = (assets / "viewer.js").read_text(encoding="utf-8")
    policy = (
        "default-src 'none'; base-uri 'none'; form-action 'none'; "
        f"style-src 'sha256-{_hash(css)}'; script-src 'sha256-{_hash(script)}'"
    )
    data = base64.b64encode(encode(page)).decode("ascii")
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{policy}">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Project Rebirth · {title}</title>
<style>{css}</style>
</head>
<body>
{body}
<template id="payload">{data}</template>
<script>{script}</script>
</body>
</html>
"""


def write(path, destination, **options):
    page = collect(path, **options)
    document = render(page).encode("utf-8")
    with new_file(destination) as out:
        out.write(document)
        out.flush()
        os.fsync(out.fileno())
    return dict(
        ok=True,
        status="Reported",
        actions=len(page["events"]),
        world=page["world"],
        next_start=page["next"],
        digest=page["summary"]["digest"],
    )
