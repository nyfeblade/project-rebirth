"""Build two local demonstration adapter images and qualify their public profiles."""

import argparse
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from genesis2.cancellation import managed_stops
from genesis2.provision import BASE, PACKAGES, context
from genesis2.supervisor import Docker
from genesis2.isolation import image_id
from genesis2.evidence import read_object
from genesis2.cli import main as cli
from qa.tools import check

EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "adapters"


def build(docker, kind, cache, *, wrapper=None):
    docker.preflight()
    docker.inspect("image", BASE)
    with TemporaryDirectory() as directory:
        root = Path(directory) / "build"
        if kind == "messages":
            pkg = PACKAGES["claude"]
            context(root, pkg, cache / pkg.filename)
        elif kind == "stdio":
            root.mkdir()
            (root / "Dockerfile").write_text("FROM " + BASE + "\n")
        else:
            raise ValueError("unsupported example")
        target = root / "adapter"
        if wrapper is None:
            shutil.copyfile(EXAMPLES / kind / "client.py", target)
        else:
            target.write_text(wrapper)
        target.chmod(0o755)
        with (root / "Dockerfile").open("a") as f:
            f.write("COPY adapter /opt/client\n")
        return image_id(
            docker.run(
                "build",
                "--network=none",
                "--pull=false",
                "--quiet",
                str(root),
                timeout=300,
            )
            .decode()
            .strip()
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=["stdio", "messages"])
    parser.add_argument("lock", type=Path)
    parser.add_argument(
        "--cache", type=Path, help="archive directory for messages example"
    )
    args = parser.parse_args()
    if args.kind == "messages" and not args.cache:
        parser.error("messages requires --cache")
    with managed_stops(), Docker() as d:
        image = build(d, args.kind, args.cache)
        cli(
            [
                "register",
                str(EXAMPLES / args.kind / "profile.json"),
                image,
                str(args.lock),
            ]
        )
        check(d, read_object(args.lock))


if __name__ == "__main__":
    main()
