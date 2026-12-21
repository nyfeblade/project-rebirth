"""Fixed read-only routes for Project Rebirth. No directory or arbitrary file serving."""

import base64
import hashlib
import json
import os
import re
import sqlite3
from contextlib import closing
from html import escape
from pathlib import Path

from . import chat, continuum_watch, quarry_watch, report, spectator, team, team_watch
from .continuum import LEGACY
from .portfolio import contract
from .surface import UI, template
from .team_mail import public

ROOT = Path(__file__).resolve().parents[1]
NAV = [
    (
        "Workspace",
        [
            (
                "overview",
                "Overview",
                "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
            ),
            (
                "chat",
                "Team chat",
                "M5 4h14a2 2 0 012 2v10a2 2 0 01-2 2H9l-5 3v-4a2 2 0 01-1-2V6a2 2 0 012-2zM7 9h10M7 13h6",
            ),
            (
                "",
                "Tideglass",
                "M2 7q4-5 10 0t10 0M2 12q4-5 10 0t10 0M2 17q4-5 10 0t10 0",
            ),
        ],
    ),
    (
        "Experiments",
        [
            ("antigravity", "Antigravity", "M12 2l3 7 7 3-7 3-3 7-3-7-7-3 7-3z"),
            ("raw-c", "Raw C", "M8 6l-6 6 6 6M16 6l6 6-6 6M14 3l-4 18"),
            (
                "continuum",
                "Continuum",
                "M12 12C9 8 8 6 5 7c-4 1-4 9 0 10 3 1 5-2 7-5 3-4 5-6 7-5 4 1 4 9 0 10-3 1-5-2-7-5z",
            ),
            (
                "quarry",
                "Quarry",
                "M4 6a8 3 0 1016 0 8 3 0 10-16 0v12a8 3 0 0016 0V6M4 12a8 3 0 0016 0",
            ),
            (
                "team",
                "Shared workspace",
                "M9 19v-4a3 3 0 00-3-3H4a3 3 0 00-3 3v4M6 3a3 3 0 100 6 3 3 0 100-6M18 3a3 3 0 100 6 3 3 0 100-6M14 19v-4a3 3 0 013-3h2a3 3 0 013 3v4",
            ),
        ],
    ),
    (
        "Research",
        [
            ("research", "Reset study", "M4 20V4M4 20h17M9 16v-5M14 16V6M19 16V9"),
            (
                "protocol.md",
                "Successor study",
                "M6 3h9l4 4v14H6zM14 3v6h5M9 13h7M9 17h5",
            ),
            (
                "physical",
                "Physical design",
                "M2 18h20M4 18V7M20 18V7M2 10h20M4 10l4 8 4-8 4 8 4-8",
            ),
            ("library", "Reports", "M4 4v16M9 4v16M14 7l5 13"),
        ],
    ),
]
RUNS = {
    "antigravity": ("Antigravity", "Gemini Neon High"),
    "raw-c": ("RawC", "Astra 6.3"),
    "continuum": ("Continuum", "Astra 6.3"),
}
REPORTS = (
    "StartHere",
    "Planning",
    "Approvals",
    "Bare",
    "Choices",
    "Automation",
    "ToolTrials",
    "Handoff",
    "Decisions",
    "Invoice",
    "OpusHistory",
    "OpusRun",
    "Repair",
    "Service",
)


def icon(d):
    return f'<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="{d}"/></svg>'


def shell(route, html, nav=NAV):
    title = "Reports" if route.endswith(".html") else "Methods"
    mark = icon("M2 7l10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5")
    find = icon("M17 10a7 7 0 11-14 0 7 7 0 1114 0M15 15l6 6")
    links = ""
    for group, items in nav:
        links += f'<div class="rb-group">{group}</div>'
        for key, name, d in items:
            selected = ""
            if route == key or (key == "library" and route.endswith(".html")):
                title = name
                selected = ' aria-current="page"'
            links += f'<a class="rb-link" href="./{key}"{selected}>{icon(d)}{name}</a>'
    parts = f"""
    <div id="rb-rail" class="rb-ui" role="navigation" aria-label="Workspace">
      <a class="rb-home" href="./overview">{mark}Project Rebirth</a>
      <button class="rb-find" id="rb-find">{find}Find a page<kbd>⌘ K</kbd></button>
      {links}<div class="rb-foot"><span class="rb-dot"></span>Local workspace</div>
    </div>
    <div class="rb-ui" id="rb-bar"><button id="rb-mobile" aria-label="Find a page">{icon("M3 6h18M3 12h18M3 18h18")}</button><a href="./overview">Rebirth</a><span class="rb-sep">/</span>{title}<span class="rb-hint">{icon("M5 10h14v11H5zM8 10V7a4 4 0 018 0v3")}Observer</span></div>
    <dialog id="rb-search" class="rb-ui" aria-label="Find a page"><form>{find}<input autocomplete="off" id="rb-query" placeholder="Find a page…" aria-label="Search pages"><button type="button" id="rb-close">Esc</button></form><div id="rb-results"></div></dialog>
    <script>{(UI / "shell.js").read_text()}</script>"""
    text = html.decode() if isinstance(html, bytes) else html
    return (
        text.replace("</style>", (UI / "shell.css").read_text() + "</style>", 1)
        .replace("</html>", parts + "</html>", 1)
        .encode()
    )


def read(path):
    return json.loads(path.read_bytes())


def active(s):
    if s.get("ended"):
        return False
    try:
        os.kill(s["pid"], 0)
    except ProcessLookupError:
        return False
    return True


def summary(base, tide):
    rows = []

    def add(route, name, agent, s, live, done, value, goal, unit):
        rows.append(
            {
                "route": route,
                "name": name,
                "agent": agent,
                "active": live,
                "finished": done,
                "status": s["phase"]
                if live and s.get("phase") in ("Client retry", "Account limit")
                else "Running"
                if live
                else "Complete"
                if done
                else "Stopped",
                "value": value,
                "max": goal,
                "unit": unit,
                "at": s["updated"],
            }
        )

    passed = 8 if tide["phase"] == "All milestones passed" else tide["stage"]
    add(
        "",
        "Tideglass",
        "Astra + Gemini",
        tide,
        active(tide),
        passed == 8,
        passed,
        8,
        "Milestones completed",
    )
    for key, (folder, agent) in RUNS.items():
        s = read(base / folder / "status.json")
        add(
            key,
            "Raw C" if key == "raw-c" else folder,
            agent,
            s,
            active(s),
            s["done"] == 200,
            s["done"],
            200,
            "Assignments passed",
        )
    pilot = read(base / "Team" / "session.json")
    add(
        "team",
        "Shared workspace",
        "Astra + Gemini",
        pilot,
        active(pilot),
        pilot["phase"] == "All services passed",
        len(pilot["rows"][-1]["passed"]) if pilot["rows"] else 0,
        12,
        "Services passed",
    )
    q = read(base / "Quarry" / "status.json")
    add(
        "quarry",
        "Quarry",
        "Opus 5.5",
        q,
        not q["done"] and active(q),
        q["score"] == 17 and q.get("phase") != "Stopped",
        q["score"],
        17,
        "Test suites passed",
    )
    messages = public(tide)
    return {
        "runs": rows,
        "messages": messages[-2:][::-1],
        "metrics": [
            ["Tideglass", str(passed) + " / 8", "Milestones completed", "./"],
            [
                "Shared builds",
                str(len(tide["rows"])),
                "Round " + str(tide["round"]),
                "./",
            ],
            [
                "Messages",
                str(len(messages)),
                str(sum(bool(m.get("reply_to")) for m in messages)) + " direct replies",
                "./chat",
            ],
            [
                "Solo tasks",
                str(sum(r["value"] for r in rows if r["route"] in RUNS)) + " / 600",
                "Across three runs",
                "./antigravity",
            ],
        ],
    }


def history(base, key, start):
    folder = base / RUNS[key][0]
    state = read(folder / "status.json")
    if not state.get("ended") and not active(state):
        state.update(phase="Interrupted", ended=True)
    with closing(
        sqlite3.connect((folder / "world.sqlite").as_uri() + "?mode=ro", uri=True)
    ) as db:
        rows = []
        for (event,) in db.execute(
            "SELECT event FROM history WHERE id>? ORDER BY id",
            (start + (LEGACY if key == "continuum" else 0),),
        ):
            row = json.loads(event)
            row.pop("proof", None)
            row.pop("original", None)
            rows.append(row)
    return rows + [state]


def pilot_page(base):
    data = read(base / "Team" / "session.json")
    data.pop("seed", None)
    data["names"] = {str(j): contract(j)[0] for j in team.ASSIGNMENTS}
    return team_watch.page(data)


def quarry_page(base):
    q = base / "Quarry"
    s = read(q / "status.json")
    rows = []
    with (q / "actions.jsonl").open() as stream:
        for line in stream:
            r = json.loads(line)["event"]
            if r.get("kind") == "action":
                rows.append(
                    {
                        k: r[k]
                        for k in (
                            "turn",
                            "program",
                            "output",
                            "error",
                            "seconds",
                            "changed",
                            "occupied",
                            "blocks",
                            "report",
                            "at",
                            "ok",
                        )
                    }
                )
    if (q / "validation.json").is_file():
        s["validation"] = [v["score"] for v in read(q / "validation.json")]
    return quarry_watch.page(rows + [s])


def document(title, body):
    return (
        template("overview").split("<main>")[0].replace("Overview ·", title + " ·")
        + f'<main class="rb-document"><h1>{title}</h1>{body}</main></html>'
    )


def markdown(text):
    """Small, escaped subset for the two local study notes."""
    lines = []
    table = block = False
    for line in text.splitlines()[1:] + [""]:
        if line.startswith("```"):
            lines.append("</pre>" if block else "<pre>")
            block = not block
            continue
        if block:
            lines.append(escape(line) + "\n")
            continue
        text = escape(line)
        text = re.sub(r"\*\*(.*?)\*\*", r"<b>\1</b>", text)
        text = text.replace("](index.html)", "](research)")
        text = re.sub(
            r"\[([^\]]+)\]\((https://arxiv.org/abs/[0-9.]+|research|protocol.md)\)",
            r'<a href="\2">\1</a>',
            text,
        )
        if line.startswith("|"):
            if line.startswith("| ---"):
                continue
            tag = "td" if table else "th"
            if not table:
                lines.append('<div class="table-scroll"><table>')
                table = True
            lines.append(
                "<tr>"
                + "".join(
                    f"<{tag}>{c.strip()}</{tag}>" for c in text.strip("|").split("|")
                )
                + "</tr>"
            )
            continue
        if table:
            lines.append("</table></div>")
            table = False
        if line:
            tag = "h2" if line.startswith("## ") else "p"
            lines.append(f"<{tag}>" + text.removeprefix("## ") + "</" + tag + ">")
    return lines


def legacy(path):
    """Read only the archived payload. Render it with the current trusted scripts."""
    source = path.read_text()
    if path.stem == "StartHere":
        # The guide has no program payload. Link the same curated reports directly.
        return shell(
            path.name,
            document(
                "Experiment guide",
                "".join(
                    f'<a class="rb-report" href="./{name}.html">{name}<span>↗</span></a>'
                    for name in REPORTS
                    if name != "StartHere"
                ),
            ),
        )
    if m := re.search('<template id="payload">([A-Za-z0-9+/=]+)</template>', source):
        data = json.loads(base64.b64decode(m[1], validate=True))
        trusted = report.render(
            data,
            score="Stream assessment</title>" in source,
            challenge="Tool trials</title>" in source,
        )
    else:
        m = re.search('<div hidden id="data">([A-Za-z0-9+/=]+)</div>', source)
        if not m:
            raise ValueError
        trusted = spectator.page(
            json.loads(base64.b64decode(m[1], validate=True))
        ).decode()
    # Keep the archive's hash-based CSP when adding the workspace controls.
    html = shell(path.name, trusted).decode()

    def hashes(tag):
        contents = re.findall("<" + tag + ">(.*?)</" + tag + ">", html, re.DOTALL)
        return " ".join(
            "'sha256-"
            + base64.b64encode(hashlib.sha256(item.encode()).digest()).decode()
            + "'"
            for item in contents
        )

    for tag in ("style", "script"):
        html = re.sub(
            tag + "-src 'sha256-[^']+'", tag + "-src " + hashes(tag), html, count=1
        )
    return html.encode()


def route(base, tide, key):
    def data(obj):
        return json.dumps(obj).encode(), "application/json"

    if key == "summary":
        return data(summary(base, tide))
    if key == "events":
        return data([chat.snapshot(base / "Team")])
    if match := re.fullmatch(r"run/(antigravity|raw-c|continuum)/([0-9]{1,6})", key):
        return data(history(base, match[1], int(match[2])))
    if key == "overview":
        body = template("overview")
    elif key == "":
        body = template("tide")
    elif key == "chat":
        body = chat.page()
    elif key in RUNS:
        body = (
            continuum_watch.page(raw=key != "continuum")
            .decode()
            .replace(
                "fetch('./events/'+cursor)", "fetch('./run/" + key + "/'+rows.length)"
            )
        )
    elif key == "team":
        body = pilot_page(base)
    elif key == "quarry":
        body = quarry_page(base)
    elif key == "research":
        records = read(base / "Research" / "Rebirth" / "records.json")
        body = (
            (ROOT / "qa/rebirth.html")
            .read_text()
            .replace("/*DATA*/null", json.dumps(records).replace("<", r"\u003c"))
        )
    elif key == "physical":
        text = (ROOT / "docs" / "physical-design.md").read_text()
        body = document("Physical design", "".join(markdown(text)))
    elif key in ("protocol.md", "README.md"):
        name = "successor-study" if key == "protocol.md" else "rebirth-study"
        text = (ROOT / "docs" / (name + ".md")).read_text()
        lines = markdown(text)
        body = document(
            "Successor study" if name == "successor-study" else "Methods",
            "".join(lines),
        )
    elif key == "records.json":
        return data(read(base / "Research" / "Rebirth" / key))
    elif key == "library":
        body = document(
            "Reports",
            "".join(
                f'<a class="rb-report" href="./{k}.html">{k} <span>↗</span></a>'
                for k in REPORTS
                if k != "StartHere" and (base / (k + ".html")).is_file()
            ),
        )
    elif key in {k + ".html" for k in REPORTS} and not (base / key).is_symlink():
        return legacy(base / key), "text/html; charset=utf-8"
    else:
        return None
    return shell(key, body), "text/html; charset=utf-8"
