"""Two views of Loom. The comparison arm gets an operator-owned Git object store."""

import os
import re
import subprocess
import tempfile

from . import loom
from .evidence import digest
from .isolation import require

FILES = """You also have a private directory for up to 16 scripts. One action can be
@save NAME followed by a newline then source to save and run atomically,
@run NAME to execute it, @commit to snapshot all files in Git,
@restore N to recover a snapshot or @read NAME to inspect one file as ASCII codes.
Use lowercase names of 1-24 letters. Git tracks scripts only."""


def payload(program):
    import json

    require(
        type(program) is str
        and 1 <= len(program) <= 4096
        and program.isascii()
        and all(c.isprintable() or c in "\n\t" for c in program),
        "invalid program bytes",
    )
    # Escape newlines for the original MCP transport. Large escaped strings travel
    # by digest, resolved only against the broker's one outstanding action.
    wire = json.dumps(program)
    return wire if len(wire) <= 4096 else "sha256:" + digest(program.encode())


def snapshot(memory):
    blocks = [256 - memory[n : n + 256].count(0) for n in range(0, len(memory), 256)]
    return dict(occupied=sum(blocks), blocks=blocks, memory_sha256=digest(memory))


class Workspace:
    def __init__(self, arm):
        require(arm in ("A", "B", "C"), "unknown arm")
        self.arm = arm
        self.memory = bytes(loom.SIZE)
        self.files = {}
        self.history = []
        self.repo = None

    def __enter__(self):
        if self.arm == "A":
            self.repo = tempfile.TemporaryDirectory(prefix="genesis-git-")
            try:
                self.git("init", "--bare", "--quiet", "--template=", ".")
            except BaseException:
                self.repo.cleanup()
                raise
        return self

    def __exit__(self, *args):
        if self.repo:
            self.repo.cleanup()

    def begin(self):
        if self.arm == "C":
            self.memory = bytes(loom.SIZE)

    def git(self, *argv, data=b""):
        require(self.repo is not None, "missing archive")
        assert self.repo is not None
        env = dict(
            PATH="/usr/bin:/bin",
            HOME=self.repo.name,
            GIT_CONFIG_NOSYSTEM="1",
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_TERMINAL_PROMPT="0",
            GIT_AUTHOR_NAME="Lab",
            GIT_AUTHOR_EMAIL="lab@localhost",
            GIT_COMMITTER_NAME="Lab",
            GIT_COMMITTER_EMAIL="lab@localhost",
            GIT_AUTHOR_DATE="2001-01-01T00:00:00Z",
            GIT_COMMITTER_DATE="2001-01-01T00:00:00Z",
        )
        res = subprocess.run(
            ["/usr/bin/git", "-c", "core.hooksPath=/dev/null", *argv],
            env=env,
            cwd=self.repo.name,
            capture_output=True,
            check=False,
            input=data,
            timeout=10,
        )
        require(res.returncode == 0, "private Git operation failed")
        return res.stdout

    def archive(self):
        require(len(self.history) < 1024, "too many snapshots")
        tree = b""
        for name, value in sorted(self.files.items()):
            obj = self.git("hash-object", "-w", "--stdin", data=value.encode()).strip()
            tree += b"100644 blob " + obj + b"\t" + name.encode() + b"\n"
        root = self.git("mktree", data=tree).decode().strip()
        parent = ["-p", self.history[-1][0]] if self.history else []
        oid = (
            self.git("commit-tree", root, *parent, data=b"Snapshot\n").decode().strip()
        )
        self.history.append((oid, sorted(self.files)))
        return [len(self.history)]

    def view(self):
        parts = []
        for match in re.finditer(b"[^\x00]+", self.memory):
            a, b = match.span()
            parts.append(f"{a}..{b - 1} {self.memory[a : min(a + 380, b)]!r}")
            if len(parts) == 10:
                break
        head = "Nonzero bytes (partial): " + ("; ".join(parts)[:1500] or "none")
        if self.arm == "A":
            head += f"\nFiles: {sorted(self.files)}. Snapshots: {len(self.history)}."
        return head

    def action(self, program, inputs, memory=None, probe=False):
        payload(program)
        start = self.memory if memory is None else memory
        output = []
        save = None
        result = dict(ok=True, error="", output=output, memory=start, fuel=0, calls=[])
        if program == "!invalid-response":
            return dict(
                result, ok=False, error="Invalid model response. No code executed."
            )
        if program.startswith("@"):
            if self.arm != "A":
                return dict(result, ok=False, error="No file commands")
            header, sep, body = program.partition("\n")
            op, _, name = header.partition(" ")
            if header == "@commit" and not sep and not probe:
                return dict(result, output=self.archive())
            if (
                op == "@restore"
                and not sep
                and not probe
                and re.fullmatch("[1-9][0-9]{0,3}", name)
                and int(name) <= len(self.history)
            ):
                oid, names = self.history[int(name) - 1]
                self.files = {
                    n: self.git("cat-file", "blob", oid + ":" + n).decode()
                    for n in names
                }
                return result
            if not re.fullmatch("[a-z]{1,24}", name):
                return dict(result, ok=False, error="Bad filename or snapshot")
            if (
                op == "@save"
                and sep
                and body
                and (len(self.files) < 16 or name in self.files)
            ):
                save = name
                program = body
            elif name in self.files and not sep and op in ("@read", "@run"):
                program = self.files[name]
                if op == "@read":
                    return dict(result, output=list(program.encode()))
            else:
                return dict(result, ok=False, error="Unknown file or operation")
        result = loom.execute(program, inputs, start)
        if save and result["ok"] and not probe:
            self.files[save] = program
        return result

    def apply(self, program, inputs):
        r = self.action(program, inputs)
        self.memory = r["memory"]
        return r
