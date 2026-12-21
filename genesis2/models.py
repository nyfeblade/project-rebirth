"""Resolve model identity without consulting a service, then enforce it on loopback."""

from dataclasses import dataclass
import argparse
import hashlib
import re

import provider

from .isolation import Refused, require
from .transport import encode


@dataclass(frozen=True)
class Model:
    name: str
    digest: str
    explicit: bool


# The reference is a selector, never a URL or a path. This deliberately
# excludes registry namespaces, remote suffixes and implicit tags.
_PART = r"[a-z0-9]+(?:[._-][a-z0-9]+)*"
_REFERENCE = re.compile(rf"({_PART}:{_PART})@sha256:([0-9a-f]{{64}})")


def resolve(reference: str) -> Model:
    require(type(reference) is str and len(reference) <= 160, "invalid model reference")
    if reference in provider.DIGESTS:
        return Model(reference, provider.DIGESTS[reference], False)
    match = _REFERENCE.fullmatch(reference)
    if not match:
        raise Refused(
            "use a built-in model or name:tag@sha256:<64 lowercase hex digits>"
        )
    name, digest = match.groups()
    require("cloud" not in name and "remote" not in name, "expected a local model")
    require(
        provider.DIGESTS.get(name, digest) == digest,
        "built-in model digest cannot be overridden",
    )
    return Model(name, digest, True)


def policy(value):
    return "operator" if resolve(value).explicit else "built-in"


def argument(value):
    try:
        resolve(value)
    except Refused as error:
        raise argparse.ArgumentTypeError(str(error)) from None
    return value


def _family(value):
    return (
        type(value) is str
        and re.fullmatch(_PART, value)
        and "remote" not in value
        and "cloud" not in value
    )


def _check_capabilities(caps):
    require(
        type(caps) is list
        and all(type(c) is str for c in caps)
        and "completion" in caps
        and set(caps) <= {"completion", "thinking", "tools", "vision", "insert"},
        "need local completion capability",
    )


def _check_details(details):
    require(
        type(details) is dict
        and details.keys()
        <= {
            "parent_model",
            "format",
            "family",
            "families",
            "parameter_size",
            "quantization_level",
            "context_length",
            "embedding_length",
            "runner",
        }
        and details.get("format") == "gguf"
        and _family(details.get("family")),
        "need a local GGUF completion model",
    )
    require(
        all(
            type(details.get(k, "")) is str
            for k in ("parent_model", "parameter_size", "quantization_level")
        )
        and details.get("runner", "ggml") in ("ggml", "")
        and type(details.get("context_length", 8192)) is int
        and details.get("context_length", 8192) >= 8192
        and type(details.get("embedding_length", 1)) is int
        and details.get("embedding_length", 1) > 0
        and details.get("parent_model", "") == ""
        and _strings(details.get("families", []))
        and all(_family(name) for name in details.get("families", [])),
        "unsupported model details",
    )
    return details["family"]


def _completion(record):
    _check_capabilities(record.get("capabilities"))
    return _check_details(record.get("details"))


def _strings(values):
    return type(values) is list and all(type(x) is str for x in values)


def _check_description(data):
    require(
        all(
            type(data.get(key, "")) is str
            for key in (
                "license",
                "modelfile",
                "parameters",
                "template_source",
                "modified_at",
            )
        )
        and _strings(data.get("licenses", [])),
        "unsupported model settings",
    )
    if "thinking" in data:
        opts = data["thinking"]
        require(
            type(opts) is dict
            and opts.keys() == {"default", "values"}
            and type(opts["values"]) is list
            and type(opts["default"]) in (bool, str)
            and all(type(v) is type(opts["default"]) for v in opts["values"])
            and opts["default"] in opts["values"],
            "unsupported model options",
        )
    info = data.get("model_info", {})
    require(type(info) is dict, "unsupported model information")
    for key, value in info.items():
        require(
            not any(
                word in key.lower()
                for word in ("remote", "cloud", "server", "host", "url", "endpoint")
            )
            and (
                type(value) in (str, bool, int, float)
                or type(value) is list
                and all(type(v) in (str, bool, int, float) for v in value)
            ),
            "unsupported model information",
        )
        if key == "general.architecture":
            require(_family(value), "unsupported model architecture")
        if key.endswith(".context_length"):
            require(type(value) is int and value >= 8192, "model context too small")


def _fingerprint(row, show):
    def stable(record):
        return {k: v for k, v in record.items() if k != "modified_at"}

    return hashlib.sha256(encode(dict(tag=stable(row), show=stable(show)))).digest()


_TAG_FIELDS = {
    "name",
    "model",
    "size",
    "digest",
    "details",
    "capabilities",
    "modified_at",
}
_SHOW_FIELDS = {
    "thinking",
    "license",
    "licenses",
    "modelfile",
    "parameters",
    "template",
    "template_source",
    "details",
    "model_info",
    "capabilities",
    "modified_at",
    "system",
    "messages",
}


class Provider(provider.Provider):
    """The existing request policy with optional operator-approved local weights."""

    def __init__(self, reference: str):
        selection = resolve(reference)
        self.fingerprint = None
        self.explicit = selection.explicit
        self.model = selection.name
        self.digest = selection.digest
        self._check()

    def _check(self):
        envelope = provider._request(metadata=True)
        require(envelope.keys() == {"models"}, "unexpected local model list")
        items = envelope["models"]
        require(type(items) is list, "expected local model list")
        matches = [
            m
            for m in items
            if type(m) is dict and self.model in (m.get("name"), m.get("model"))
        ]
        require(len(matches) == 1, "local weight selection missing or ambiguous")
        row = matches[0]
        require(
            row.keys() <= _TAG_FIELDS
            and type(row.get("modified_at", "")) is str
            and row.get("name") == self.model
            and ("model" not in row or row["model"] == self.model)
            and ("size" not in row or (type(row["size"]) is int and row["size"] > 0))
            and row.get("digest") == self.digest,
            "unsupported local manifest or digest mismatch",
        )
        if not self.explicit:
            # Built-in manifests are pinned in the source. Older local servers
            # can omit optional metadata but must not contradict the pin.
            if "capabilities" in row:
                _check_capabilities(row["capabilities"])
            if "details" in row:
                _check_details(row["details"])
            return
        require("model" in row and "size" in row, "incomplete local manifest")
        family = _completion(row)
        show = provider._request(metadata=True, describe=self.model)
        require(
            show.keys() <= _SHOW_FIELDS
            and show.get("system") in (None, "")
            and show.get("messages") in (None, [])
            and type(show.get("template")) is str
            and show["template"].strip()
            and _completion(show) == family,
            "unsupported local model description or preset conversation",
        )

        _check_description(show)
        current = _fingerprint(row, show)
        require(
            self.fingerprint is None or current == self.fingerprint,
            "local model changed during session",
        )
        self.fingerprint = current

    def _check_response(self, data):
        message = data.get("message")
        require(
            data.keys()
            <= {
                "model",
                "created_at",
                "message",
                "done",
                "done_reason",
                "total_duration",
                "load_duration",
                "prompt_eval_count",
                "prompt_eval_cached_count",
                "prompt_eval_duration",
                "eval_count",
                "eval_duration",
                "digest",
            }
            and data.get("digest", self.digest) == self.digest
            and type(message) is dict
            and message.keys()
            <= {"role", "content", "thinking", "tool_calls", "images"}
            and (
                message.get("role") == "assistant"
                or (not self.explicit and "role" not in message)
            )
            and all(
                type(data.get(key, "")) is str for key in ("created_at", "done_reason")
            )
            and all(
                type(data.get(key, 0)) is int and data.get(key, 0) >= 0
                for key in (
                    "total_duration",
                    "load_duration",
                    "prompt_eval_duration",
                    "eval_duration",
                )
            )
            and type(data.get("prompt_eval_cached_count", 0)) is int
            and 0 <= data.get("prompt_eval_cached_count", 0) <= 8192
            and type(message.get("thinking", "")) is str
            and message.get("images") in (None, [])
            and message.get("tool_calls") in (None, []),
            "unsupported pinned completion",
        )
