"""Colour parsing and maths for web-lint: sRGB input, WCAG 2.1 contrast, OKLab L and C."""

from __future__ import annotations

import math

from web_lint.color_parse import parse_color

__all__ = ["contrast_ratio", "oklch_lc", "oklch_lch", "parse_color", "relative_luminance"]


_LINEAR_THRESHOLD = 0.04045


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


def oklch_lch(rgb: tuple[float, float, float]) -> tuple[float, float, float]:
    """Return (L, C, H_deg) of an sRGB colour in OKLab/OKLCH (Ottosson 2020)."""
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
    hue = math.degrees(math.atan2(b_axis, a)) % 360.0
    return lightness, math.hypot(a, b_axis), hue


def oklch_lc(rgb: tuple[float, float, float]) -> tuple[float, float]:
    """Return (L, C) of an sRGB colour in OKLab (Ottosson 2020)."""
    lightness, chroma, _ = oklch_lch(rgb)
    return lightness, chroma
