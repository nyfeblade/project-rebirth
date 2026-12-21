"""Live monitoring and standalone offline reports for an individual lab."""

import json
import time
from html import escape

from genesis2 import (
    chat,
    continuum_watch,
    quarry_watch,
    team,
    team_watch,
    tide_watch,
)
from genesis2.portfolio import contract
from genesis2.quarry_run import atomic
from genesis2.surface import template
from genesis2.team_mail import public
from genesis2.watch import Watch

from .solo import load_rows


def read(root, name):
    return json.loads((root / name).read_bytes())


def labels(page, config):
    names = [escape(n) for n in config["participants"]]
    return (
        page.decode()
        .replace("Astra 6.3 · Codex", names[0], 1)
        .replace("Gemini Neon High · Antigravity", names[-1], 1)
        .replace("Claude Code · Opus 5.5", names[0], 1)
        .replace("Opus chooses", names[0] + " chooses", 1)
        .replace("Codex · GPT-6.3-Astra", names[0])
        .replace("104 inherited snapshots", "Empty initial archive")
        .replace(
            "104 Quarry + '+rows.length+' Astra snapshots", "'+rows.length+' snapshots"
        )
        .replace("if(raw && s.model===", "if(raw && !s.portable && s.model===")
        .encode()
    )


def channel(state):
    return [
        {
            **{
                k: state.get(k)
                for k in (
                    "phase",
                    "start",
                    "updated",
                    "round",
                    "ended",
                    "channel",
                    "coding",
                    "participants",
                )
            },
            "name": "Tideglass",
            "messages": public(state),
        }
    ]


def tide_routes(base, state, key):
    config = state
    if key in ("", "overview"):
        html = template("tide").replace(
            "<h2>Team channel</h2>", '<h2><a href="./chat">Team chat ↗</a></h2>'
        )
        return html.encode(), "text/html; charset=utf-8"
    if key == "chat":
        return labels(chat.page(), config), "text/html; charset=utf-8"
    if key == "events":
        return json.dumps([channel(state)]).encode(), "application/json"
    return None


def report(root, config):
    kind = config["experiment"]
    if kind in ("team", "tideglass"):
        s = read(root, "session.json")
        s.pop("seed", None)
        if kind == "team":
            s["names"] = {str(j): contract(j)[0] for j in team.ASSIGNMENTS}
        return s
    return load_rows(root) + [read(root, "status.json")]


def document(config, rows=None):
    kind = config["experiment"]
    if kind == "team":
        html = team_watch.page()
    elif kind == "quarry":
        html = quarry_watch.page()
    elif kind == "tideglass":
        html = chat.page()
        if rows is not None:
            rows = channel(rows)
    else:
        html = continuum_watch.page(raw=kind == "raw-c")
    # Personalize only the template. Source text and messages are evidence.
    page = labels(html, config)
    if rows is None:
        return page
    payload = json.dumps(rows, ensure_ascii=True).replace("<", r"\u003c").encode()
    if page.count(b"saved=null") != 1:
        raise ValueError("Missing replay placeholder")
    return page.replace(b"saved=null", b"saved=" + payload, 1)


def export(root, config):
    data = report(root, config)
    atomic(root / "Replay.html", document(config, data))
    if config["experiment"] == "tideglass":
        # Only inert text and test results in the standalone release.
        parts = [
            '<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">',
            "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none';style-src 'unsafe-inline'\">",
            "<title>Tideglass submissions</title>",
            template("tide").split("<body")[0].split("</title>")[1],
            '<main><h1>Tideglass</h1><a href="Replay.html">Public conversation ↗</a>',
        ]
        for r in data["rows"]:
            title = f"Round {r['round']} · {r['who']} · {len(r['passed'])} / {r['n']} checks"
            parts.append(
                "<details><summary>"
                + escape(title)
                + "</summary><p>"
                + escape(r["error"] or str(r["failures"]))
                + "</p><pre>"
                + escape(r["submission"])
                + "</pre></details>"
            )
        atomic(root / "Submissions.html", ("".join(parts) + "</main>").encode())


def watch(root, config, world):
    if config["experiment"] == "tideglass":
        return tide_watch.observe(root, world=world, routes=tide_routes)
    with Watch() as w:
        w.html = document(config)
        print(w.url, flush=True)
        sent = 0
        last = None
        while True:
            rows = report(root, config)
            if config["experiment"] == "team":
                if last != rows:
                    w.emit(rows)
                    last = rows
            else:
                for row in rows[sent:-1]:
                    w.emit(row)
                    sent += 1
                if last != rows[-1]:
                    last = rows[-1]
                    w.emit(last)
            time.sleep(1)
