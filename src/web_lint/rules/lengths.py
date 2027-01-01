"""Parse px and rem lengths and test them against the spacing scale."""

from __future__ import annotations

import re

SPACING_SCALE_PX: tuple[float, ...] = (0.0, 4.0, 8.0, 16.0, 24.0, 32.0, 48.0)
NUMBER = r"[+-]?(?:\d+\.?\d*|\.\d+)"
_LEN_RE = re.compile(rf"(?<![\w.])({NUMBER})(px|rem)(?![\w%])", re.IGNORECASE)
_LEN_FULL_RE = re.compile(rf"\s*({NUMBER})(px|rem)\s*", re.IGNORECASE)
_SPACING_PROPS = frozenset({"gap", "row-gap", "column-gap"})


def _px_of(number: str, unit: str) -> float:
    value = float(number)
    return value * 16.0 if unit.lower() == "rem" else value


def single_px(text: str) -> float | None:
    """Return the signed px value when *text* is exactly one px or rem length."""
    match = _LEN_FULL_RE.fullmatch(text)
    return _px_of(match.group(1), match.group(2)) if match else None


def lengths(text: str) -> list[tuple[str, float]]:
    """Return (literal, signed px) for every px or rem length in *text*."""
    return [(m.group(0), _px_of(m.group(1), m.group(2))) for m in _LEN_RE.finditer(text)]


def on_scale(px: float) -> bool:
    return any(abs(px - scale) < 1e-9 for scale in SPACING_SCALE_PX)


def is_spacing(prop: str) -> bool:
    return prop in _SPACING_PROPS or prop.startswith(("margin", "padding"))


def shorthand_bottom_px(text: str) -> float | None:
    """Return the bottom component of a margin shorthand (1 to 4 values), or None."""
    tokens = text.split()
    index = {1: 0, 2: 0, 3: 2, 4: 2}.get(len(tokens))
    if index is None:
        return None
    return single_px(tokens[index])
