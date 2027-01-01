"""Resolve CSS var() references and normalise declared values."""

from __future__ import annotations

import re

from web_lint.color_parse import parse_color
from web_lint.css_model import Decl
from web_lint.rules.lengths import single_px

_VAR_RE = re.compile(r"var\(\s*(--[\w-]+)\s*(?:,[^()]*)?\)")
_MAX_VAR_DEPTH = 5


def strip_vars(text: str) -> str:
    return _VAR_RE.sub(" ", text)


def resolve(text: str, root: dict[str, Decl], depth: int = 0) -> str:
    """Replace var(--name) with its :root value, recursively, where one exists."""
    if depth >= _MAX_VAR_DEPTH:
        return text

    def _sub(match: re.Match[str]) -> str:
        target = root.get(match.group(1))
        if target is None:
            return match.group(0)
        return resolve(target.value, root, depth + 1)

    return _VAR_RE.sub(_sub, text)


def squash(text: str) -> str:
    return re.sub(r"\s+", "", text).lower()


def color(decl: Decl, root: dict[str, Decl]) -> tuple[float, float, float] | None:
    return parse_color(resolve(decl.value, root))


def merge(decls: tuple[Decl, ...]) -> dict[str, Decl]:
    """Collapse declarations by property name; the last one wins."""
    return {d.prop: d for d in decls}


def root_length(root: dict[str, Decl], name: str) -> tuple[Decl, float] | None:
    decl = root.get(name)
    if decl is None:
        return None
    px = single_px(resolve(decl.value, root))
    return None if px is None else (decl, px)
