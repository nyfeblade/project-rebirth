"""Compose self-contained viewer documents. Keep local and live styles identical."""

from pathlib import Path

UI = Path(__file__).with_name("ui")


def template(name):
    layout = name if name in ("chat", "tide", "overview") else "experiments"
    css = "\n".join((UI / (kind + ".css")).read_text() for kind in ("base", layout))
    return Path(__file__).with_name(name + ".html").read_text().replace("/*UI*/", css)
