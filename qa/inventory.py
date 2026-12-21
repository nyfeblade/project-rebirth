"""Replay shipped examples, resolve parent links and fingerprint their files."""

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import stat

import genesis
from genesis2 import benchmark, broker, evidence, interactive, reports, series
from genesis2.isolation import require, Refused
from genesis2.transport import encode
from . import confirmation, delivery, reference


ROOT = Path(__file__).resolve().parents[1] / "examples"
FILES = 2048
SIZE = 8 << 20
TOTAL = 128 << 20
ABORTS = {
    "retention/123-order-cells-choice.aborted": "7e6bb433ee6149f93ff51db42d2d9290785f931b7fd079e916d04591dc7ee53a",
    "retention/445-order-cells-choice.aborted": "6816bf6f55724fd06e74c06f8531b47a23353d7fb0719ac8b961b6a479919e8b",
}
LEGACY = {"workers.jsonl", "qwen.jsonl"}


def _fail(error):
    raise error


def _files():
    require(stat.S_ISDIR(ROOT.lstat().st_mode), "expected examples directory")
    total = 0
    manifest = {}
    endings = {}
    seen = set()
    for folder, dirs, files in os.walk(ROOT, onerror=_fail):
        for child in dirs:
            require(
                stat.S_ISDIR((Path(folder) / child).lstat().st_mode),
                "unexpected directory link",
            )
        for child in files:
            path = Path(folder) / child
            require(stat.S_ISREG(path.lstat().st_mode), "unexpected file type")
            if not child.endswith((".jsonl", ".aborted")):
                continue
            name = path.relative_to(ROOT).as_posix()
            require(
                len(name) <= 256 and re.fullmatch(r"[A-Za-z0-9._/-]+", name),
                "unrecognized journal path",
            )
            require(len(manifest) < FILES, "too many journals")
            with evidence.opened(path) as src:
                require(os.fstat(src.fileno()).st_nlink == 1, "hard-linked journal")
                raw = src.read(SIZE + 1)
            total += len(raw)
            require(
                0 < len(raw) <= SIZE and total <= TOTAL and raw.endswith(b"\n"),
                "journal size or terminator",
            )
            fingerprint = evidence.digest(raw)
            require(fingerprint not in seen, "duplicate journal")
            seen.add(fingerprint)
            manifest[name] = fingerprint
            if name not in LEGACY and child.endswith(".jsonl"):
                end = evidence.digest(raw[raw.rfind(b"\n", 0, -1) + 1 :])
                require(end not in endings, "duplicate terminal digest")
                endings[end] = name
    require(manifest, "no journals found")
    return manifest, endings


def _checked(name, sha, endings):
    path = ROOT / name
    if name.endswith(".aborted"):
        require(ABORTS.get(name) == sha, "unknown failure fixture")
        try:
            interactive.replay(path)
        except Refused as exc:
            require(
                str(exc) in ("aborted run", "invalid model result"),
                "unexpected fixture refusal",
            )
            return dict(format="aborted", status="rejected")
        raise Refused("expected failed run to be refused")
    if name in LEGACY:
        with evidence.opened(path) as f:
            meta = genesis.replay(f, lambda row: None)
        return dict(format="genesis-1", model=meta["model"])
    with evidence.opened(path) as f:
        head = evidence.Reader(f).take()
    kind = head.get("format")
    if name == "development/delivery.jsonl":
        return dict(format="delivery-screen-1", digest=delivery.verify(path)["digest"])
    if name == "development/reference.jsonl":
        return dict(format="reference", digest=reference.verify(path)["digest"])
    old = re.fullmatch(
        r"development/confirmation/H1-confirm-(106|209)-([01])\.jsonl", name
    )
    if old:
        summary = confirmation.check(path, int(old[1]), int(old[2]))
        return dict(format="confirmation", digest=summary["digest"])
    if kind == series.FORMAT:
        require(path.name == series.INDEX, "wrong series index name")
        return dict(format=kind, digest=series.replay(path.parent)["digest"])
    if kind == "genesis-benchmark-v2":
        calls = 0

        def count(row):
            nonlocal calls
            calls += int("answer" in row)

        meta, signature = benchmark.verify(path, count)
    else:
        parent = head.get("parent")
        source = None
        if parent is not None:
            require(
                type(parent) is dict
                and type(parent.get("digest")) is str
                and parent["digest"] in endings,
                "missing parent",
            )
            source = ROOT / endings[parent["digest"]]
        result = reports.summarize(path, source)
        require(
            result["ancestry"] == ("verified" if source else "root"),
            "unconfirmed parent",
        )
        signature = result["digest"]
        calls = result["calls"]
        meta = head
    return dict(
        format=kind,
        digest=signature,
        calls=calls,
        client=meta["identity"]["profile"]["name"],
        image=meta["identity"]["image"],
        model=meta["model"],
        model_digest=meta["digest"],
        driver=meta["driver"],
        parent=(meta.get("parent") or {}).get("digest"),
    )


def audit(expect=None):
    files, endings = _files()
    fingerprint = evidence.digest(encode(files))
    if expect is not None:
        require(fingerprint == expect, "inventory digest mismatch")
    driver = broker.driver_id()
    entries = []
    clients = {}
    for name, sha in sorted(files.items()):
        row = dict(status="verified", path=name, sha256=sha) | _checked(
            name, sha, endings
        )
        if "digest" in row:
            require(endings.get(row["digest"]) == name, "unexpected replay digest")
        if "calls" in row:
            totals = clients.setdefault(
                row["client"], dict(files=0, calls=0, current_driver=0)
            )
            totals["files"] += 1
            totals["calls"] += row["calls"]
            totals["current_driver"] += int(row["driver"] == driver)
        entries.append(row)
    require(_files() == (files, endings), "inventory changed during replay")
    return dict(
        root=fingerprint,
        driver=driver,
        verified=sum(row["status"] == "verified" for row in entries),
        rejected=sum(row["status"] == "rejected" for row in entries),
        linked=sum(bool(row.get("parent")) for row in entries),
        formats=dict(Counter(row["format"] for row in entries)),
        clients=clients,
        entries=entries,
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--expect", action="append", metavar="HEX")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        require(not args.expect or len(args.expect) == 1, "use one expected digest")
        result = audit(args.expect[0] if args.expect else None)
    except (ValueError, KeyError, TypeError, OSError, OverflowError, RecursionError):
        parser.exit(
            2,
            "Bundled journal verification failed. Check the source and expected digest.\n",
        )
    if args.json:
        print(json.dumps(result, sort_keys=True))
        return
    print(
        result["verified"],
        "verified ·",
        result["linked"],
        "parent links ·",
        result["rejected"],
        "expected rejections",
    )
    print("Inventory SHA-256", result["root"])
    print("Guest driver", result["driver"])
    print("Supervised client                          Files    Calls   Same driver")
    for name, totals in sorted(result["clients"].items()):
        print(
            f"{name:40} {totals['files']:7} {totals['calls']:8} {totals['current_driver']:13}"
        )
    print("Excludes legacy studies, indexes and aborted sessions from client totals.")
    print(
        "Replay checks consistency. Unsigned records cannot prove authorship or task success."
    )


if __name__ == "__main__":
    main()
