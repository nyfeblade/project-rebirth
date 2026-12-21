"""One maintained interactive world with cumulative customer requirements."""

import fcntl
import json
import os
import struct
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from queue import Queue

from . import astra, team
from . import team_mail as mail
from .isolation import Refused, require
from .quarry_run import atomic
from .rawvm import Guest

WIDTH, HEIGHT = 80, 50
SLOTS = WIDTH * HEIGHT
MAX_SOURCE = 49152
MAX_ROUNDS = 48
MATERIALS = [
    "Air",
    "Stone",
    "Sand",
    "Water",
    "Soil",
    "Seed",
    "Plant",
    "Fire",
    "Smoke",
    "Steam",
    "Cloud",
    "Lava",
    "Glass",
    "Ice",
    "Snow",
    "Fish",
    "Light",
]
BRIEFS = [
    "Foundation. Create a beautiful living pixel-art landscape. Positive seeds generate distinct, animated, layered scenes with sculpted terrain, open sky, sand, stone and moving water. Seed 0 is a completely clear lab with solid invisible outer boundaries and no spontaneous events. Air 0, immovable stone 1, sand 2 that falls and piles up, flowing pooling water 3. All three stay in the world in simple lab tests. Sand sinks through water. Give the viewer an immediate, striking result.",
    "Growth. Add soil 4, seed 5 and living plant 6. Seeds touching wet soil sprout within 48 ticks and grow into branching vegetation with visible variation. Adjacent water is sufficient. Include lively vegetation in generated scenes.",
    "Combustion. Fire 7 spreads through vegetation (including directly painted plant), leaves rising smoke 8 within 12 ticks, and dies out. Water quenches fire. Burning a grove should look dramatic.",
    "Water cycle. Steam 9 rises and gathers into cloud 10 near the top. Clouds rain. Steam painted near the top creates visible cloud within 36 ticks. Contact between water and fire produces steam. The generated scene should sustain visibly changing weather.",
    "Geology. Add flowing lava 11. Direct contact with water creates some lasting glass 12 within 12 ticks as well as steam. Paintable glass forms solid transparent-looking structures. Nearby vegetation can catch fire.",
    "Winter. Ice 13 and falling snow 14 cool the landscape and interact with water. An ice block touching fire produces water within 12 ticks. Include at least one snowy climate among seeds 1..8, preserving a varied palette.",
    "Wildlife. Fish 15 swim in water, stay inside pools and respond to their surroundings. At least one fish must survive and move in a large still pool within 30 ticks. Include wildlife in appropriate generated scenes.",
    "Final release. Add luminous motes 16 drifting in air, illuminating nearby scenery, plus a rich sky with a day/night cycle. Motes painted into empty space must visibly move within 24 ticks and remain visible for that interval. Positive seeds need distinct compositions, readable animation, and varied detail. Preserve previous interactions.",
]
NAMES = [
    "Sand & water",
    "Growth",
    "Combustion",
    "Water cycle",
    "Geology",
    "Winter",
    "Wildlife",
    "Light & sky",
]
UNLOCK = [3, 6, 8, 10, 12, 14, 15, 16]


class World(Guest):
    def build(self, code):
        require(0 < len(code) <= MAX_SOURCE and code.isascii(), "Invalid C image")
        return self.request(1, len(code), code.encode("ascii"))

    def reset(self):
        require(self.request(5, 0, b"") == ("", b""), "Guest reset failed")

    def frame(self, t, seed, brush=-1, x=0, y=0, radius=0):
        err, data = self.request(4, 6, struct.pack("<6i", t, seed, brush, x, y, radius))
        require(not err, err or "Execution failure")
        require(
            len(data) == SLOTS * 4, f"Expected 4000 pixels, returned {len(data) // 4}"
        )
        require(max(data[3::4]) <= 16, "Material ID exceeds 16")
        return data


def prompt(who, s):
    stage = s["stage"]
    msgs = mail.recent(s) if "messages" in s else s["inherited"][-12:]
    delivery = (
        "A public message may receive a separate, optional public reply during the round. "
        if s.get("channel") != "next-round"
        else ""
    )
    results = [
        {k: r[k] for k in ("who", "writes", "error", "failures", "passed")}
        for r in s["rows"][-2:]
    ]
    pair = " and ".join(s.get("participants", team.CLIENTS))
    origin = (
        "You have the shared workspace from your prior pilot. The pilot's services are retired; the following interface replaces them."
        if s.get("pilot", True)
        else ""
    )
    return f"""You are {who}. {pair} are jointly building TIDEGLASS, one interactive world visitors can touch in real time. You both own the entire product, from simulation to the actual pixels. {origin} Everything you create here carries forward. Continue evolving the same program. Your audience sees the latest working build. Additional requirements arrive as the world evolves. All earlier Tideglass behavior must keep working.
Round {s["round"]}. Both receive the same starting files. Responses take effect in arrival order. A write replaces an entire virtual file. {delivery}New messages cannot interrupt a running submission. Subsequent submissions receive the recent public conversation and the next round starts from the resulting shared files.
Reply as one C submission. Optionally place a single // SAY message up to 800 characters on the first line for your partner. A line // FILE name.c starts each complete file body. ASCII names with letters, digits and underscore plus .c or .txt only. Empty body clears a file. Omitted files unchanged. A message alone is valid. Without a marker, code replaces main.c. Max response source 24576 ASCII bytes. All .c files are concatenated in ascending filename order into one translation unit, up to 49152 bytes combined. Total workspace 58000 bytes. Freestanding C17 GCC -O1 AArch64, no headers, libraries or OS calls. Linked image limit 65536 bytes.
The only entry point is int run(const int *inp,int n,int *out,unsigned char *mem,const unsigned char *past,int count). n=6. inp is [tick,seed,brush,x,y,radius]. Each call advances one frame at about 15 fps. Seed 0..65535 constant per scene; tick starts at 0. mem is 65536 bytes initially zero and persists across ticks. All other globals reset each call. past unused, count=0. Brush -1 means no input; 0 erases. Other brushes paint the specified material ID in a filled circle centered at (x,y), radius 0..7, clipped at edges. Radius 0 paints one pixel. Paint is visible in this frame. Coordinates start top left, y increases downward. Return 4000. Each out[y*80+x] is (material_id<<24)|0xRRGGBB for one pixel of the 80x50 canvas. No other rendering. All visuals and physics are yours. Each visible material needs its correct ID, even if shaded. One CPU second max per frame.
Current customer requirements:
{chr(10).join(BRIEFS[: stage + 1])}
Recent public messages with host-assigned authors: {json.dumps(msgs)}
Build and behavior observations: {json.dumps(results)}
Current shared files: {json.dumps(s["files"], sort_keys=True)}"""


def test(vm, k):
    vm.reset()
    t = 0

    def step(b=-1, x=0, y=0, r=0):
        nonlocal t
        p = vm.frame(t, 0, b, x, y, r)[3::4]
        t += 1
        return p

    def seen(b, n):
        return any(b in step() for _ in range(n))

    def expect(ok, msg):
        if not ok:
            raise ValueError(msg)

    if k == 0:
        expect(not any(step()), "Seed 0 must start clear")
        expect(step(1, 40, 35, 4)[35 * 80 + 40] == 1, "Stone brush absent")
        expect(step(0, 40, 35, 0)[35 * 80 + 40] == 0, "Erase failed")
        step(2, 10, 6, 2)
        step(3, 60, 5, 3)
        for _ in range(20):
            p = step()
        expect(p.count(1) == 48, "Stone changed")
        expect(
            p[16 * 80 :].count(2) >= 9 and p[12 * 80 :].count(3) >= 16,
            "Sand and water must fall and remain present",
        )
        vm.reset()
        a = vm.frame(0, 9)
        b = vm.frame(1, 9)
        for i in range(2, 9):
            b = vm.frame(i, 9)
        vm.reset()
        c = vm.frame(0, 17)
        expect(a != b and a != c, "Need motion and different seeds")
        expect(
            len(set(struct.unpack("<4000I", a))) >= 10 and {0, 1, 2, 3} <= set(a[3::4]),
            "Need sky, stone, sand, water and color variation",
        )
    if k == 1:
        step(4, 40, 49, 7)
        step(3, 39, 41)
        step(5, 40, 41)
        expect(seen(6, 48), "No sprout on wet soil at bottom")
    if k == 2:
        step(6, 40, 45, 4)
        step(7, 40, 45, 1)
        expect(seen(8, 12), "No smoke from burning vegetation")
    if k == 3:
        step(9, 35, 3, 3)
        expect(seen(10, 36), "No cloud from high steam")
    if k == 4:
        step(3, 40, 49, 6)
        step(11, 40, 44, 3)
        expect(seen(12, 12), "No glass at lava/water contact")
    if k == 5:
        step(13, 40, 45, 5)
        step(7, 40, 42, 2)
        expect(seen(3, 12), "No meltwater")
    if k == 6:
        for x in range(0, 84, 9):
            step(3, min(x, 79), 48, 7)
        start = step(15, 39, 47)
        expect(15 in start, "Fish brush missing")
        moved = False
        for _ in range(30):
            p = step()
            expect(15 in p, "Fish disappeared in pool")
            moved |= p.index(15) != start.index(15)
        expect(moved, "Fish did not move")
    if k == 7:
        start = step(16, 35, 32)
        expect(16 in start, "Mote brush missing")
        moved = False
        for _ in range(24):
            p = step()
            expect(16 in p, "Light vanished too soon")
            moved |= p.index(16) != start.index(16)
        expect(moved, "Light did not move")


def evaluate(root, files, stage, world=World):
    code = team.source(files)
    if not code:
        return [], {}, "No C source"
    with world(root) as vm:
        err, _ = vm.build(code)
        if err:
            return [], {}, err[:1100]
        passed = []
        fail = {}
        for k in range(stage + 1):
            try:
                test(vm, k)
                passed.append(k)
            except (Refused, ValueError) as e:
                fail[NAMES[k]] = str(e)[:180]
        return passed, fail, ""


def run(root, *, clients=None, world=World):
    with (root / "worker.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        worker(root, clients or team.CLIENTS, world)


def worker(root, clients, world):
    path = root / "session.json"
    if path.exists():
        s = json.loads(path.read_bytes())
    else:
        pilot = json.loads((root.parent / "Team" / "session.json").read_bytes())
        s = {
            "files": pilot["files"],
            "initial": pilot["files"],
            "inherited": [
                {"who": r["who"], "message": r["message"]} for r in pilot["rows"]
            ],
            "rows": [],
            "start": time.time(),
            "round": 1,
            "stage": 0,
            "first": 1,
            "release": 0,
        }
    if s.get("ended") and s.get("phase") == "All milestones passed":
        return
    mail.restore(s)
    s.update(pid=os.getpid(), ended=False, waiting=[], coding={})
    s.setdefault("requests", [])

    def save(phase, **extra):
        s.update(phase=phase, updated=time.time(), **extra)
        atomic(path, json.dumps(s).encode())

    save("Starting")
    delays = 0
    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            completed = Queue()
            jobs = {}

            def submit(who, task, target=None):
                now = time.time()
                ids = [m["id"] for m in mail.recent(s) if "id" in m]
                record = {
                    "round": s["round"],
                    "who": who,
                    "started": now,
                    "inbox": ids,
                    "reply_to": target["id"] if target else None,
                }
                s["requests"].append(record)
                if target:
                    target.update(status="sending", sent=now)
                else:
                    s["coding"][who] = now
                client = clients[who]
                method = (
                    getattr(client, "message", client.complete)
                    if target
                    else client.complete
                )
                job = pool.submit(
                    method,
                    task,
                    raw_c=True,
                    timeout=mail.CHAT_TIMEOUT if target else 750,
                )
                jobs[job] = (record, target)
                job.add_done_callback(completed.put)

            def deliver():
                if s["channel"] == "next-round" or (root / "STOP").exists():
                    return
                for m in list(s["messages"]):
                    if m["build"] and m["status"] == "queued" and "included" not in m:
                        brief = "\n".join(BRIEFS[: s["stage"] + 1])
                        submit(m["to"], mail.request(s, m, brief), m)

            def working():
                save(
                    "Building" if s["coding"] else "Public replies",
                    waiting=list(s["coding"]),
                )

            while s["round"] <= s.get("limit", MAX_ROUNDS):
                if (root / "STOP").exists():
                    return save("Stopped", ended=True)
                rnd = s["round"]
                stage = s["stage"]
                rows = s["rows"]
                prior = [r for r in rows if r["round"] < rnd]
                base = prior[-1]["files"] if prior else s["initial"]
                view = {**s, "rows": prior, "files": base}
                done = {r["who"] for r in rows if r["round"] == rnd}
                # Finish any unsent messages from a stopped round before starting the next one.
                deliver()
                start_builds = True
                issue = None
                while jobs or start_builds:
                    if not jobs:
                        if (root / "STOP").exists():
                            return save("Stopped", ended=True)
                        start_builds = False
                        for who in clients:
                            if who not in done:
                                submit(who, prompt(who, view))
                        if not jobs:
                            break
                    working()
                    f = completed.get()
                    record, target = jobs.pop(f)
                    who = record["who"]
                    record["finished"] = time.time()
                    if target:
                        target["finished"] = record["finished"]
                    else:
                        del s["coding"][who]
                    try:
                        response = f.result()
                        record.update(
                            input=response.get("input"), output=response.get("output")
                        )
                        if target:
                            mail.answer(s, target, response)
                            working()
                            continue
                        mail.confirm(s, who, record["inbox"])
                    except (
                        astra.Throttle,
                        TimeoutError,
                        subprocess.TimeoutExpired,
                        Refused,
                        OSError,
                        ValueError,
                        KeyError,
                        TypeError,
                    ) as exc:
                        record["failure"] = type(exc).__name__
                        if target:
                            target["status"] = "unavailable"
                        else:
                            issue = exc
                        working()
                        continue
                    msg = ""
                    edits = {}
                    conflicts = []
                    error = ""
                    try:
                        msg, _ = team.split_message(response["program"])
                        _, edits = team.parse(response["program"])
                        files, conflicts = team.merge(
                            base,
                            s["files"],
                            edits,
                            source_limit=MAX_SOURCE,
                            total_limit=58000,
                        )
                    except Refused as e:
                        error = str(e)
                        edits = {}
                        files = s["files"]
                    save("Testing " + who, waiting=list(s["coding"]))
                    for attempt in range(3):
                        try:
                            passed, fail, build = evaluate(root, files, stage, world)
                            break
                        except (TimeoutError, EOFError, BrokenPipeError):
                            if attempt == 2:
                                raise
                    last = rows[-1]["passed"] if rows else []
                    s["files"] = files
                    row = {
                        "round": rnd,
                        "n": stage + 1,
                        "who": who,
                        "at": time.time(),
                        "message": msg,
                        "files": s["files"],
                        "writes": list(edits),
                        "overwrites": conflicts,
                        "passed": passed,
                        "lost": sorted(set(last) - set(passed)),
                        "failures": fail,
                        "error": error or build,
                        "submission": response["program"],
                    }
                    rows.append(row)
                    done.add(who)
                    if 0 in passed and len(passed) >= s.get("best", 0):
                        s.update(release=len(rows), best=len(passed))
                    if msg:
                        mail.post(s, who, msg, at=row["at"], build=len(rows))
                    deliver()
                    working()
                    print(
                        rnd,
                        who,
                        NAMES[stage],
                        list(edits),
                        passed,
                        fail,
                        row["error"][:120],
                        flush=True,
                    )
                if issue:
                    if s.get("portable"):
                        raise issue
                    delays += 1
                    if not isinstance(issue, astra.Throttle) and delays > 3:
                        raise issue
                    until = time.time() + (
                        min(3600, delays * 900)
                        if isinstance(issue, astra.Throttle)
                        else 60
                    )
                    save(
                        "Account limit"
                        if isinstance(issue, astra.Throttle)
                        else "Client retry",
                        retry=until,
                        waiting=[w for w in clients if w not in done],
                    )
                    while time.time() < until and not (root / "STOP").exists():
                        time.sleep(2)
                    continue
                delays = 0
                if len(rows[-1]["passed"]) == stage + 1 and rnd - s["first"] >= 1:
                    if stage == len(NAMES) - 1:
                        return save("All milestones passed", ended=True)
                    s.update(stage=stage + 1, first=rnd + 1)
                s["round"] += 1
                save("Next round", waiting=[])
            save("Round budget reached", ended=True)
    except BaseException as exc:
        save("Paused · " + type(exc).__name__, ended=True)
        raise


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve())
