"""Optional external expectations for ordinary offline journal verification."""

from pathlib import Path
import re

from . import broker
from .evidence import digest, read_object
from .isolation import Refused, require
from .transport import encode


def options(parser):
    for key, metavar, help_text in (
        (
            "client",
            "LOCK",
            "match the entire approved client lock including executable and image",
        ),
        ("driver", "current|HEX", "match this guest driver or a trusted driver digest"),
        ("model", "HEX", "match the pinned model manifest digest"),
        ("journal", "HEX", "match the terminal digest of the journal chain"),
    ):
        parser.add_argument(
            "--expect-" + key, action="append", metavar=metavar, help=help_text
        )


def _client(path):
    try:
        identity = broker.validate_lock(read_object(Path(path)))
        return digest(encode(identity))
    except (ValueError, OSError, TypeError, RecursionError, OverflowError) as exc:
        raise Refused("cannot load expected client lock") from exc


def expectations(args):
    """Resolve operator pins before consulting any journal contents."""
    result = {}
    for name in ("client", "driver", "model", "journal"):
        supplied = getattr(args, "expect_" + name)
        if supplied is None:
            continue
        require(len(supplied) == 1, f"duplicate {name} expectation")
        item = supplied[0]
        if name == "client":
            item = _client(item)
        elif name == "driver" and item == "current":
            item = broker.driver_id()
        require(
            re.fullmatch("[0-9a-f]{64}", item), f"expected full lowercase {name} digest"
        )
        result[name] = item
    return result


def checked(result, expected):
    """Only use identities from the very replay that produced this summary."""
    keys = dict(
        client="client_digest", driver="driver", model="model_digest", journal="digest"
    )
    for name, value in expected.items():
        require(
            result[keys[name]] == value, f"recorded {name} differs from expectation"
        )
    if expected:
        return result | dict(matched=list(expected))
    return result
