"""Resolve model identity without consulting a service, then enforce it on loopback."""

from dataclasses import dataclass
import argparse
import re

import provider

from .isolation import Refused, require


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


def _completion(record):
    caps = record.get("capabilities")
    details = record.get("details")
    require(
        type(caps) is list
        and all(type(c) is str for c in caps)
        and "completion" in caps
        and type(details) is dict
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
        and type(details.get("family")) is str
        and details["family"].strip(),
        "need a local GGUF completion model",
    )
    return details["family"]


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
        self.explicit = selection.explicit
        self.model = selection.name
        self.digest = selection.digest
        self._check()

    def _check(self):
        if not self.explicit:
            return super()._check()
        items = provider._request(metadata=True).get("models")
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
            and row.get("name") == row.get("model") == self.model
            and type(row.get("size")) is int
            and row["size"] > 0
            and row.get("digest") == self.digest,
            "unsupported local manifest or digest mismatch",
        )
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
