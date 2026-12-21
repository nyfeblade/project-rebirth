"""Observe several independent run directories from a single, read-only page."""

import json
import re
import time
from html import escape

from genesis2.studio import document, shell
from genesis2.watch import Watch

from . import viewer, wire

TITLES = {
    "loom": "Loom",
    "raw-c": "Raw C",
    "quarry": "Quarry",
    "tideglass": "Tideglass",
    "team": "Shared workspace",
}


def discover(base):
    for root in sorted(base.iterdir()):
        path = root / "manifest.json"
        if root.is_symlink() or not path.is_file() or path.is_symlink():
            continue
        try:
            cfg = viewer.read(root, "manifest.json")
            if cfg["protocol"] != wire.VERSION or cfg["experiment"] not in TITLES:
                continue
            if not all(
                re.fullmatch("[A-Za-z][A-Za-z0-9_-]{0,23}", n)
                for n in cfg["participants"]
            ):
                continue
            yield root, cfg
        except (KeyError, ValueError, TypeError, FileNotFoundError):
            continue


def overview():
    return document(
        "Experiments",
        """<p>Local runs · Select a run to inspect its latest saved results.</p>
<div class="metrics" id="totals"></div><div id="list"></div>
<script>
(()=>{
const el=(tag,t)=>{let e=document.createElement(tag);e.textContent=t;return e};
async function poll(){
 try{
 let rows=(await (await fetch('./events')).json())[0]||[];
 let stats=[['Runs',rows.length],['Active',rows.filter(r=>!r.ended).length],['Actions',rows.reduce((a,r)=>a+r.count,0)],['Messages',rows.reduce((a,r)=>a+r.messages,0)]];
 document.getElementById('totals').replaceChildren(...stats.map(([key,n])=>{const box=el('a','');box.append(el('span',key),el('strong',n));return box}));
 let list=document.getElementById('list');
 list.replaceChildren(...rows.map(r=>{
 let a=el('a',''),v=el('div',''),status=el('div','');a.className='rb-report';a.href='./'+r.key;
 v.append(el('b',r.name+' / '+r.title),el('p',r.people));status.style.textAlign='right';status.append(el('b',r.phase),el('p',r.count+' actions · '+r.messages+' messages'));a.append(v,status);return a
 }));
 if(!rows.length)list.append(el('p','Waiting for a run in this directory…'))
 }catch{document.getElementById('list').textContent='Disconnected · retrying'}setTimeout(poll,2000)}
poll()
})()
</script>""",
    )


def state(root, cfg):
    kind = cfg["experiment"]
    joint = kind in ("team", "tideglass")
    s = viewer.read(root, "session.json" if joint else "status.json")
    return {
        "name": root.name,
        "title": TITLES[kind],
        "phase": s["phase"],
        "ended": s["ended"],
        "people": " + ".join(cfg["participants"]),
        "count": len(s["rows"]) if joint else s["total"],
        "messages": len(s["messages"])
        if "messages" in s
        else sum(bool(row["message"]) for row in s.get("rows", [])),
    }


def watch(base):
    runs = {}

    def menu():
        return [
            (
                "Workspace",
                [("overview", "Experiments", "M3 3h18v18H3zM3 10h18M10 3v18")],
            ),
            (
                "Runs",
                [
                    (k, escape(r.name), "M5 4l15 8-15 8z")
                    for k, (r, _) in runs.copy().items()
                ],
            ),
        ]

    def render(key):
        if key == "overview":
            return shell(key, overview(), menu())
        if key not in runs:
            return None
        root, cfg = runs[key]
        if root.is_symlink():
            return None
        result = viewer.report(root, cfg)
        page = viewer.document(cfg, result)
        return shell(key, page, menu())

    with Watch() as w:
        w.route = render
        while True:
            items = []
            for root, cfg in discover(base):
                try:
                    info = state(root, cfg)
                except (FileNotFoundError, KeyError):
                    continue
                key = "run-" + root.name.encode().hex()
                runs[key] = (root, cfg)
                items.append({**info, "key": key})
            w.rows = [json.dumps(items).encode()]
            w.html = render("overview")
            if not getattr(w, "announced", False):
                print(w.url, flush=True)
                w.announced = True
            time.sleep(1)
