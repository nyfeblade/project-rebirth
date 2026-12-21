"""Explicit public messages. Only the worker assigns identities and reply links."""

import json
import re
import time

from .isolation import Refused, require
from .team import split_message

PARTNER = {"Astra": "Gemini", "Gemini": "Astra"}
CHAT_TIMEOUT = 100
MODES = ("next-round", "direct", "delayed")


def post(s, who, text, *, build=None, reply_to=None, at=None, rnd=None):
    messages = s["messages"]
    partners = s.get("participants", PARTNER)
    require(who in partners and len(partners) == 2, "Unexpected participant")
    entry = {
        "id": len(messages) + 1,
        "who": who,
        "to": next(k for k in partners if k != who),
        "round": s["round"] if rnd is None else rnd,
        "at": time.time() if at is None else at,
        "message": text,
        "reply_to": reply_to,
        "build": build,
        "status": "queued",
    }
    messages.append(entry)
    return entry


def restore(s):
    """Upgrade older checkpoints. Never ask for a second published reply."""
    s.setdefault("channel", "direct")
    require(s["channel"] in MODES, "Unknown channel")
    if "messages" not in s:
        s["messages"] = []
        for i, row in enumerate(s["rows"], 1):
            if not row["message"] and row.get("submission"):
                # Legacy parse failures could discard an otherwise valid header.
                try:
                    row["message"], body = split_message(row["submission"])
                except Refused:
                    continue
                if row.get("error") == "Invalid source bytes" and len(body) > 24576:
                    row["error"] = "C submission exceeds 24576 bytes"
            if row["message"]:
                m = post(
                    s,
                    row["who"],
                    row["message"],
                    build=i,
                    at=row["at"],
                    rnd=row["round"],
                )
                if row["round"] < s["round"] - 1:
                    m["status"] = "archive"
    for m in s["messages"]:
        if m["status"] == "sending":
            m["status"] = "queued"


def recent(s):
    # A delayed comparison withholds only short replies for one extra round.
    records = [
        {k: m[k] for k in ("id", "who", "message", "reply_to")}
        for m in s["messages"]
        if not (
            s["channel"] == "delayed" and m["reply_to"] and m["round"] + 1 >= s["round"]
        )
    ]
    inherited = [
        {"who": m["who"], "message": m["message"]}
        for m in s["inherited"]
        if m["message"]
    ]
    return (inherited + records)[-12:]


def request(s, target, brief):
    # A chat request never sees an in-progress generation. Give it the same
    # public inputs as the next build, including the latest committed workspace.
    results = [
        {k: r[k] for k in ("who", "writes", "error", "failures", "passed")}
        for r in s["rows"][-2:]
    ]
    return f"""You are {target["to"]} on Tideglass. This is a separate public message turn with {target["who"]}. Your coding turn may be running independently. The next coding turns receive the public conversation. You cannot edit files or interrupt a running turn here.
Return one C comment on one line. Use // SAY followed by up to 800 characters to reply to message #{target["id"]}, or // PASS for no reply. No code or other text.
Customer requirements:
{brief}
Recent public messages, with host-assigned authors and IDs: {json.dumps(recent(s))}
Latest build results: {json.dumps(results)}
Current shared files: {json.dumps(s["files"], sort_keys=True)}"""


def answer(s, target, response):
    line = response["program"].strip()
    if line == "// PASS":
        target["status"] = "passed"
        return
    m = re.fullmatch(r"// SAY ([^\r\n\x00]{1,800})", line)
    require(m and m[1].strip() and len(m[1].splitlines()) == 1, "Invalid public reply")
    post(s, target["to"], m[1].strip(), reply_to=target["id"], rnd=target["round"])
    target["status"] = "replied"


def confirm(s, who, ids):
    """Only a completed provider request establishes inclusion in a build."""
    for m in s["messages"]:
        if m["id"] in ids and m["to"] == who:
            m.setdefault("included", s["round"])


def public(s):
    if "messages" not in s:
        return [
            {k: r[k] for k in ("round", "who", "message", "at")}
            for r in s["rows"]
            if r["message"]
        ]
    return [
        {
            k: m[k]
            for k in (
                "id",
                "round",
                "who",
                "to",
                "message",
                "at",
                "reply_to",
                "build",
                "status",
                "included",
                "sent",
                "finished",
            )
            if k in m
        }
        for m in s["messages"]
    ]
