"""Texts from the language files in `locales/` (repository root), the same ones the web app uses.

The server speaks English (`en.json`) in logs and in the `message` of what it sends; the
browser shows its own language by the accompanying `code`. `text("errors.ws.no_points")`.
A text with `{name}` placeholders takes them as keyword arguments; a plural (an object of
`one`/`other` forms) picks a form by `count` (English rules: enough for the server's own use).
"""

import json
import os
from functools import cache
from pathlib import Path

LOCALES = Path(os.environ.get("LOCALES_DIR") or Path(__file__).resolve().parents[2] / "locales")


def languages() -> list[str]:
    return sorted(p.stem for p in LOCALES.glob("*.json"))


@cache
def catalog(lang: str) -> dict:
    path = LOCALES / f"{lang}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else catalog("en")


def _find(lang: str, key: str):
    node = catalog(lang)
    for part in key.split("."):
        if not isinstance(node, dict) or part not in node:
            if lang != "en":
                return _find("en", key)
            raise KeyError(f"no text {key!r} in locales/en.json")
        node = node[part]
    return node


def text(key: str, lang: str = "en", **params) -> str:
    node = _find(lang, key)
    if isinstance(node, dict):  # a plural
        node = node.get("one" if params.get("count") == 1 else "other") or node["other"]
    if not isinstance(node, str):
        raise KeyError(f"{key!r} is a group, not a text")
    for name, value in params.items():
        node = node.replace(f"{{{name}}}", str(value))
    return node
