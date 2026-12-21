"""Explicit, pinned Linux/arm64 provisioning, separate from experiment execution."""

from __future__ import annotations

import base64
from dataclasses import dataclass
import hashlib
from http.client import HTTPSConnection
from pathlib import Path
import shutil
import sys
import ssl
import tarfile
from tempfile import TemporaryDirectory
from time import monotonic

from .isolation import check_image, image_id, require, Refused
from .transport import Docker, Channel

BASE = "python:3.13-slim@sha256:608ead88b4be5e5f73e861b3fc7cc07076c9565a907051140a252e4d7be36534"
MAX_ARCHIVE = 200 << 20
MAX_BINARY = 400 << 20


@dataclass(frozen=True)
class Package:
    name: str
    version: str
    path: str
    integrity: str
    member: str

    @property
    def filename(self):
        return self.path.split("/")[-1]


PACKAGES = {
    "claude": Package(
        "claude",
        "2.1.353",
        "/@anthropic-ai/claude-code-linux-arm64/-/claude-code-linux-arm64-2.1.353.tgz",
        "iMeS4NTdjNypoqMUR+m/trI72QFVaFtNxKO6WsOHksDU3K+YLNBc759A3dxiz5qfIAxsplElfzlqMQc+GU7qnQ==",
        "package/claude",
    ),
    "codex": Package(
        "codex",
        "0.179.0",
        "/@openai/codex/-/codex-0.179.0-linux-arm64.tgz",
        "lC8ru79BqsM45MgS5GD7oRYKucRp7KrKrSPkk9WMecOZPJ2M9HQc/RAHn7kujvevS5UDQG1d+eBAExAvL9jTzg==",
        "package/vendor/aarch64-unknown-linux-musl/bin/codex",
    ),
    "opencode": Package(
        "opencode",
        "1.19.6",
        "/opencode-linux-arm64/-/opencode-linux-arm64-1.19.6.tgz",
        "WnlZe6BgxKMeauniWrfiKNSq2tkz4FGwAdsBMeN5WPwsxURVu6Qm2eQuv1SvmJYGEmNKxyVfX3m1worvcP+c9Q==",
        "package/bin/opencode",
    ),
}


def fetch(package: Package, path: Path):
    """No npm scripts, proxy environment, credentials, redirects or arbitrary URLs."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    client = HTTPSConnection("registry.npmjs.org", timeout=30, context=context)
    end = monotonic() + 300
    try:
        client.request("GET", package.path, headers={"Accept-Encoding": "identity"})
        response = client.getresponse()
        require(response.status == 200, "package registry rejected request")
        with path.open("xb") as target:
            while chunk := response.read(1 << 18):
                require(monotonic() < end, "package download expired")
                require(
                    target.tell() + len(chunk) <= MAX_ARCHIVE,
                    "package exceeds byte limit",
                )
                target.write(chunk)
    finally:
        client.close()


def context(dest: Path, package: Package, archive: Path):
    dest.mkdir(mode=0o700)
    require(
        archive.is_file() and not archive.is_symlink(), "expected regular package file"
    )
    with archive.open("rb") as source:
        require(source.seek(0, 2) <= MAX_ARCHIVE, "archive too large")
        source.seek(0)
        digest = hashlib.file_digest(source, "sha512").digest()
        require(
            base64.b64encode(digest).decode() == package.integrity,
            "package digest mismatch",
        )
        source.seek(0)
        with tarfile.open(fileobj=source, mode="r:gz") as tgz:
            matches = [m for m in tgz if m.name == package.member]
            require(
                len(matches) == 1
                and matches[0].isfile()
                and 0 < matches[0].size <= MAX_BINARY,
                "expected exactly one regular client executable",
            )
            member = tgz.extractfile(matches[0])
            if member is None:
                raise Refused("missing regular file")
            binary = dest / "client"
            with member, binary.open("xb") as out:
                shutil.copyfileobj(member, out, length=1 << 18)
            require(
                binary.stat().st_size == matches[0].size, "truncated package member"
            )
            binary.chmod(0o755)
    (dest / "Dockerfile").write_text(
        f"FROM {BASE}\nCOPY client /usr/local/bin/{package.name}\n"
    )


def setup(d: Docker, name: str, *, cache: Path | None = None):
    require(name in PACKAGES, "unsupported client package")
    d.preflight()
    package = PACKAGES[name]
    with TemporaryDirectory(prefix="genesis-setup-") as tmp:
        scratch = Path(tmp)
        archive = scratch / "download.tgz"
        if cache is not None:
            src = cache / package.filename
            require(
                src.is_file()
                and not src.is_symlink()
                and src.stat().st_size <= MAX_ARCHIVE,
                "missing cached package " + package.filename,
            )
            # Work on a private copy; a caller cannot change the verified archive.
            with src.open("rb") as incoming, archive.open("xb") as sink:
                while buf := incoming.read(1 << 18):
                    require(
                        sink.tell() + len(buf) <= MAX_ARCHIVE,
                        "cached package too large",
                    )
                    sink.write(buf)
        else:
            download(package, archive)
        ctx = scratch / "build"
        context(ctx, package, archive)
        if cache is None:
            d.run("pull", "--platform=linux/arm64", BASE, timeout=300)
        info = d.inspect("image", BASE)
        require(
            info.get("Architecture") == "arm64"
            and info.get("Os") == "linux"
            and any(
                x.endswith("@" + BASE.split("@")[1])
                for x in info.get("RepoDigests", [])
            ),
            "missing pinned Linux arm64 base",
        )
        result = d.run(
            "build", "--pull=false", "--network=none", "--quiet", str(ctx), timeout=300
        )
        ident = image_id(result.decode("ascii").strip())
        check_image(d.inspect("image", ident), ident)
        return ident


def download(package: Package, path: Path):
    # Separate process so even blocking DNS and trickle downloads are bounded.
    command = (
        "import sys;from pathlib import Path;sys.path.insert(0,sys.argv[1]);"
        "from genesis2.provision import fetch,PACKAGES;"
        "fetch(PACKAGES[sys.argv[2]],Path(sys.argv[3]))"
    )
    argv = [
        sys.executable,
        "-I",
        "-B",
        "-c",
        command,
        str(Path(__file__).resolve().parents[1]),
        package.name,
        str(path.resolve()),
    ]
    with Channel(argv, env={}, timeout=300, limit=65536) as worker:
        worker.collect()
