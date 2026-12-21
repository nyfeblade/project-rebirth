"""Host-side Docker sandbox policy. Guest, profile and caller cannot add flags."""

from __future__ import annotations

import re


class Refused(ValueError):
    """A protection could not be established. Never retry with weaker settings."""


def require(condition, problem):
    if not condition:
        raise Refused(problem)


def _match(pattern, value):
    return type(value) is str and re.fullmatch(pattern, value) is not None


def image_id(value):
    require(_match(r"sha256:[0-9a-f]{64}", value), "expected immutable image ID")
    return value


def container_id(value):
    require(_match(r"[0-9a-f]{64}", value), "expected full container ID")
    return value


def token(value):
    require(_match(r"[0-9a-f]{32}", value), "invalid session marker")
    return value


ENTRY = "/usr/local/bin/python3"
HOME = "/home/genesis"
OWNER = "io.genesis.owner"
# A bare key unsets an inherited image variable. The Docker subprocess receives
# no such keys. Inspect must never show a value for any of them.
ENV = [
    f"HOME={HOME}",
    "PATH=/usr/local/bin:/usr/bin:/bin",
    "LANG=C.UTF-8",
    "GPG_KEY",
    "PYTHON_SHA256",
    "PYTHON_VERSION",
]
TMPFS = {
    "/tmp": "rw,noexec,nosuid,nodev,size=64m,mode=1777",
    HOME: "rw,noexec,nosuid,nodev,size=16m,mode=700,uid=65532,gid=65532",
}
MASKS = {"/proc/kcore", "/proc/keys", "/sys/firmware", "/proc/timer_list"}
PROTECTED = {"/proc/bus", "/proc/fs", "/proc/irq", "/proc/sys", "/proc/sysrq-trigger"}
UID = "65532:65532"


def create_args(image, owner, script):
    """The script is the installed driver source, never a command from a client."""
    require(
        type(script) is str
        and 0 < len(script.encode()) <= 96 * 1024
        and "\0" not in script,
        "invalid guest driver",
    )
    flags = [
        "create",
        "-i",
        "--pull=never",
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        f"--user={UID}",
        "--memory=768m",
        "--memory-swap=768m",
        "--pids-limit=80",
        "--cpus=1",
        "--ulimit=nofile=512:512",
        "--ulimit=core=0:0",
        "--ipc=none",
        "--cgroupns=private",
        "--no-healthcheck",
        "--log-driver=none",
        "--hostname=genesis",
        f"--workdir={HOME}",
        f"--entrypoint={ENTRY}",
        f"--label={OWNER}={token(owner)}",
        f"--name=genesis-{owner}",
    ]
    flags.extend(f"--tmpfs={k}:{v}" for k, v in TMPFS.items())
    flags.extend("--env=" + e for e in ENV)
    return flags + [image_id(image), "-I", "-u", "-c", script]


def _object(x):
    require(type(x) is dict, "malformed Docker inspect response")
    return x


def _same_value(actual, expected):
    """Do not equate JSON false, integer zero and 0.0, even in nested fields."""
    if type(actual) is not type(expected):
        return False
    if type(expected) is dict:
        return actual.keys() == expected.keys() and all(
            _same_value(actual[k], v) for k, v in expected.items()
        )
    if type(expected) is list:
        return len(actual) == len(expected) and all(
            _same_value(a, b) for a, b in zip(actual, expected)
        )
    return actual == expected


def _fields(obj, expected):
    # In particular, JSON zero cannot stand in for boolean false.
    obj = _object(obj)
    for key, value in expected.items():
        require(
            key in obj and _same_value(obj[key], value),
            "unexpected effective Docker field " + key,
        )


def _strings(values):
    require(
        type(values) is list and all(type(v) is str for v in values),
        "expected array of strings",
    )
    return values


def check_image(obj, image):
    _fields(obj, dict(Id=image_id(image), Architecture="arm64", Os="linux"))
    cfg = _object(obj.get("Config"))
    require(
        cfg.get("OnBuild") in (None, [])
        and all(
            cfg.get(k) in (None, {}) for k in ("Volumes", "Labels", "ExposedPorts")
        ),
        "image has unexpected metadata, volumes, build triggers or ports",
    )
    env = _strings(cfg.get("Env", []))
    keys = [e.partition("=")[0] for e in env]
    require(
        len(set(keys)) == len(keys) and set(keys) <= {e.partition("=")[0] for e in ENV},
        "image has unsupported environment keys",
    )


def check_created(obj, cid, image, owner, script, *, stopped_status="created"):
    """Only stopped containers qualify for explicit operator recovery."""
    require(stopped_status in ("created", "exited"), "need a stopped container")
    _fields(
        _object(obj).get("State"), dict(Status=stopped_status, Running=False, Pid=0)
    )
    _policy(obj, cid, image, owner, script, started=stopped_status == "exited")


def check_session(obj, cid, image, owner, script, *, running):
    """Require a matching, healthy runtime both before authorization and at exit."""
    _policy(obj, cid, image, owner, script, started=True)
    _fields(obj, dict(Name="/genesis-" + owner, RestartCount=0))
    state = _object(obj.get("State"))
    _fields(
        state,
        dict(
            Status="running" if running else "exited",
            Running=running,
            Paused=False,
            Restarting=False,
            OOMKilled=False,
            Dead=False,
            ExitCode=0,
            Error="",
        ),
    )
    pid = state.get("Pid")
    require(
        type(pid) is int and (pid > 0 if running else pid == 0),
        "unexpected guest process state",
    )
    _fields(obj["NetworkSettings"], dict(Ports={}))


def _policy(obj, cid, image, owner, script, *, started):
    args = create_args(image, owner, script)[-4:]
    _fields(
        obj,
        dict(
            Id=container_id(cid),
            Image=image,
            Platform="linux",
            Mounts=[],
            Path=ENTRY,
            Args=args,
        ),
    )
    nets = _object(_object(obj.get("NetworkSettings")).get("Networks"))
    require(set(nets) == {"none"}, "expected null network only")
    _fields(
        nets["none"],
        dict(
            Gateway="",
            IPv6Gateway="",
            IPAddress="",
            GlobalIPv6Address="",
            MacAddress="",
            Links=None,
            IPAMConfig=None,
            DriverOpts=None,
        ),
    )
    cfg = _object(obj.get("Config"))
    _fields(
        cfg,
        dict(
            Hostname="genesis",
            Domainname="",
            User=UID,
            AttachStdin=True,
            AttachStdout=True,
            AttachStderr=True,
            Tty=False,
            OpenStdin=True,
            StdinOnce=True,
            Cmd=args,
            Healthcheck={"Test": ["NONE"]},
            Image=image,
            Volumes=None,
            WorkingDir=HOME,
            Entrypoint=[ENTRY],
            Labels={OWNER: owner},
        ),
    )
    require(
        sorted(_strings(cfg.get("Env"))) == sorted(ENV),
        "unexpected effective environment",
    )
    h = _object(obj.get("HostConfig"))
    _fields(
        h,
        dict(
            Binds=None,
            ContainerIDFile="",
            LogConfig={"Type": "none", "Config": {}},
            NetworkMode="none",
            PortBindings={},
            RestartPolicy={"Name": "no", "MaximumRetryCount": 0},
            AutoRemove=False,
            VolumesFrom=None,
            CapAdd=None,
            CapDrop=["ALL"],
            CgroupnsMode="private",
            Dns=None,
            DnsOptions=[],
            DnsSearch=[],
            ExtraHosts=None,
            GroupAdd=None,
            IpcMode="none",
            Links=None,
            PidMode="",
            Privileged=False,
            PublishAllPorts=False,
            ReadonlyRootfs=True,
            SecurityOpt=["no-new-privileges"],
            Tmpfs=TMPFS,
            UTSMode="",
            UsernsMode="",
            Runtime="runc",
            Memory=768 << 20,
            MemorySwap=768 << 20,
            NanoCpus=10**9,
            Devices=[],
            DeviceCgroupRules=None,
            DeviceRequests=None,
            # Docker can clear this field on start. Never relax creation checks.
            OomKillDisable=None
            if started and h.get("OomKillDisable") is None
            else False,
            PidsLimit=80,
        ),
    )
    require(
        h.get("Mounts") in (None, [])
        and h.get("Sysctls") in (None, {})
        and h.get("StorageOpt") in (None, {}),
        "unexpected host overrides",
    )
    require(
        MASKS <= set(_strings(h.get("MaskedPaths")))
        and PROTECTED <= set(_strings(h.get("ReadonlyPaths"))),
        "missing masked or protected paths",
    )
    limits = h.get("Ulimits")
    require(type(limits) is list and len(limits) == 2, "unexpected resource limits")
    expected = {"core": 0, "nofile": 512}
    for limit in limits:
        key = _object(limit).get("Name")
        require(type(key) is str and key in expected, "unexpected resource name")
        val = expected.pop(key)
        _fields(limit, dict(Hard=val, Soft=val))
