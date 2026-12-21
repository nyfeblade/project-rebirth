"""Prepare and qualify a private local wrapper image. No client code runs here."""

import hashlib
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from . import broker, profiles, qualification, supervisor
from .evidence import digest, opened, write_object
from .isolation import check_image, image_id, require
from .provision import BASE, MAX_BINARY
from .transport import decode, encode

FORMAT = "genesis-package-v1"


def parser(subs):
    sub = subs.add_parser("pack", help="review or build a local portable adapter image")
    sub.add_argument("profile", type=Path)
    sub.add_argument("wrapper", type=Path, help="in-image /opt/client, up to 2 MiB")
    sub.add_argument(
        "lock", type=Path, help="new destination after successful qualification"
    )
    sub.add_argument(
        "--binary", type=Path, help="optional standalone Linux arm64 /opt/harness"
    )
    action = sub.add_mutually_exclusive_group(required=True)
    action.add_argument(
        "--dry-run",
        action="store_true",
        help="compute the package pin without using Docker",
    )
    action.add_argument(
        "--pin", help="build this reviewed plan (64 lowercase hex digits)"
    )


def _stat(stream):
    s = os.fstat(stream.fileno())
    return s.st_size, s.st_mtime_ns, s.st_ctime_ns


def _copy(source, root, name, limit):
    target = root / name
    h = hashlib.sha256()
    with opened(source) as stream, target.open("xb") as out:
        before = _stat(stream)
        require(0 < before[0] <= limit, f"expected {name} of 1 through {limit} bytes")
        while chunk := stream.read(1 << 18):
            require(
                out.tell() + len(chunk) <= before[0], "package file grew during copy"
            )
            out.write(chunk)
            h.update(chunk)
        require(
            before == _stat(stream) and out.tell() == before[0],
            "package file changed during copy",
        )
    target.chmod(0o755)
    os.utime(target, ns=(0, 0))
    return dict(
        target="/opt/" + name, sha256=h.hexdigest(), size=before[0], mode="0755"
    )


def _prepare(root, profile, wrapper, binary):
    with opened(profile) as stream:
        before = _stat(stream)
        require(0 < before[0] <= 65536, "profile must fit 65536 bytes")
        data = stream.read(65537)
        require(
            before == _stat(stream) and len(data) == before[0],
            "profile changed during read",
        )
    obj = profiles.validate(decode(data))
    require(
        obj["name"] not in profiles.NATIVE and obj["argv"][0] == "/opt/client",
        "pack needs a portable /opt/client profile",
    )
    members = [_copy(wrapper, root, "client", 2 << 20)]
    recipe = f"FROM {BASE}\nCOPY client /opt/client\n"
    if binary is not None:
        members.append(_copy(binary, root, "harness", MAX_BINARY))
        recipe += "COPY harness /opt/harness\n"
    dockerfile = root / "Dockerfile"
    dockerfile.write_bytes(recipe.encode("ascii"))
    dockerfile.chmod(0o644)
    os.utime(dockerfile, ns=(0, 0))
    return dict(format=FORMAT, profile=obj, base=BASE, recipe=recipe, members=members)


def _build(d, root):
    d.preflight()
    base = d.inspect("image", BASE)
    check_image(base, base.get("Id"))
    refs = base.get("RepoDigests")
    require(
        type(refs) is list
        and any(
            type(ref) is str and ref.endswith("@" + BASE.split("@")[1]) for ref in refs
        ),
        "expected pinned local Python base",
    )
    output = d.run(
        "build", "--network=none", "--pull=false", "--quiet", str(root), timeout=300
    )
    image = image_id(output.decode("ascii").strip())
    check_image(d.inspect("image", image), image)
    return image


def _publish(path, identity):
    # Publish only after the complete file has been written and synced. A
    # simultaneous operator command cannot replace an existing destination.
    with TemporaryDirectory(dir=path.parent, prefix=".genesis-") as tmp:
        pending = Path(tmp) / "lock"
        write_object(pending, identity)
        os.link(pending, path)


def dispatch(args, docker):
    require(args.lock.parent.is_dir(), "choose an existing directory for the lock")
    if os.path.lexists(args.lock):
        raise FileExistsError("choose a fresh lock path")
    require(
        args.dry_run or re.fullmatch("[a-f0-9]{64}", args.pin),
        "expected a 64-character package pin",
    )
    with TemporaryDirectory(prefix="genesis-pack-") as tmp:
        root = Path(tmp)
        plan = _prepare(root, args.profile, args.wrapper, args.binary)
        pin = digest(encode(plan))
        if args.dry_run:
            return dict(ok=True, status="Package plan", pin=pin, plan=plan)
        require(
            args.pin == pin, "package pin mismatch. Review --dry-run before building"
        )
        with docker(args.socket) as d:
            image = _build(d, root)
            profile = plan["profile"]
            identity = broker.validate_lock(
                dict(format="genesis-client-v1", profile=profile, image=image)
            )
            proof = supervisor.probe(d, image)
            fixture = broker.qualify(d, identity)
            result = dict(
                ok=True,
                status="Packaged",
                client=profile["name"],
                image=image,
                proof=proof,
                fixture=dict(kind=fixture["kind"], proof=fixture["proof"]),
                pin=pin,
                plan=plan,
            )
            if profile["version"] == 2:
                result["tools"] = qualification.tools(d, identity)
    _publish(args.lock, identity)
    return result


def display(data):
    print("Local adapter plan · no build or model calls")
    print(json.dumps(data["plan"], indent=2))
    print("Review both content and source before building with --pin", data["pin"])
