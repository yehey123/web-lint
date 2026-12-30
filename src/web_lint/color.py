"""Colour parsing and maths for web-lint: sRGB input, WCAG 2.1 contrast, OKLab L and C."""

from __future__ import annotations

import math
import re

_HEX_RE = re.compile(r"#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})")
_FUNC_RE = re.compile(r"rgba?\((.*)\)", re.IGNORECASE | re.DOTALL)
_SEPARATORS_RE = re.compile(r"[\s,/]+")
_LINEAR_THRESHOLD = 0.04045


def _channel(token: str) -> float | None:
    """Return a 0..1 channel from a number (0-255) or percentage token."""
    try:
        value = float(token[:-1]) / 100.0 if token.endswith("%") else float(token) / 255.0
    except ValueError:
        return None
    return min(max(value, 0.0), 1.0)


def _alpha(token: str) -> float | None:
    """Return an alpha value: a 0..1 number or a percentage."""
    try:
        if token.endswith("%"):
            return float(token[:-1]) / 100.0
        return float(token)
    except ValueError:
        return None


def parse_color(value: str) -> tuple[float, float, float] | None:
    """Parse #rgb, #rrggbb, rgb() or rgba() into sRGB 0..1 channels.

    Returns None for anything else, and for any colour with alpha below 1 (unknown).
    """
    text = value.strip()
    hex_match = _HEX_RE.fullmatch(text)
    if hex_match:
        digits = hex_match.group(1)
        if len(digits) == 3:
            digits = "".join(ch * 2 for ch in digits)
        return (
            int(digits[0:2], 16) / 255.0,
            int(digits[2:4], 16) / 255.0,
            int(digits[4:6], 16) / 255.0,
        )
    func_match = _FUNC_RE.fullmatch(text)
    if not func_match:
        return None
    parts = [p for p in _SEPARATORS_RE.split(func_match.group(1).strip()) if p]
    if len(parts) not in (3, 4):
        return None
    channels = [_channel(p) for p in parts[:3]]
    if any(c is None for c in channels):
        return None
    if len(parts) == 4:
        alpha = _alpha(parts[3])
        if alpha is None or alpha < 1.0:
            return None
    r, g, b = channels
    assert r is not None and g is not None and b is not None
    return r, g, b


def _linear(channel: float) -> float:
    if channel <= _LINEAR_THRESHOLD:
        return channel / 12.92
    return math.pow((channel + 0.055) / 1.055, 2.4)


def relative_luminance(rgb: tuple[float, float, float]) -> float:
    """WCAG 2.1 relative luminance of an sRGB colour."""
    r, g, b = (_linear(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    """WCAG 2.1 contrast ratio between two sRGB colours, from 1 to 21."""
    la = relative_luminance(a)
    lb = relative_luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def oklch_lc(rgb: tuple[float, float, float]) -> tuple[float, float]:
    """Return (L, C) of an sRGB colour in OKLab (Ottosson 2020)."""
    r, g, b = (_linear(c) for c in rgb)
    long_l = 0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b
    medium_m = 0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b
    short_s = 0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b
    l_ = long_l ** (1.0 / 3.0)
    m_ = medium_m ** (1.0 / 3.0)
    s_ = short_s ** (1.0 / 3.0)
    lightness = 0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_
    a = 1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_
    b_axis = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_
    return lightness, math.hypot(a, b_axis)
