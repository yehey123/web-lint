"""Colour parsing and maths for web-lint: sRGB input, WCAG 2.1 contrast, OKLab L and C."""

from __future__ import annotations

import math
import re

_HEX_RE = re.compile(r"#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})")
_FUNC_RE = re.compile(r"(rgba?|hsla?|oklch)\((.*)\)", re.IGNORECASE | re.DOTALL)
_SEPARATORS_RE = re.compile(r"[\s,/]+")
_LINEAR_THRESHOLD = 0.04045
_LINEAR_SRGB_THRESHOLD = 0.0031308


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


def _angle_deg(token: str) -> float | None:
    """Return an angle in degrees from deg/unitless, rad, grad, or turn."""
    lower = token.lower()
    try:
        if lower.endswith("deg"):
            return float(lower[:-3])
        if lower.endswith("rad"):
            return math.degrees(float(lower[:-3]))
        if lower.endswith("grad"):
            return float(lower[:-4]) * 0.9
        if lower.endswith("turn"):
            return float(lower[:-4]) * 360.0
        return float(lower)
    except ValueError:
        return None


def _percent(token: str) -> float | None:
    """Return a 0..1 value from a percentage token, clamped to [0, 1]."""
    if not token.endswith("%"):
        return None
    try:
        return min(max(float(token[:-1]) / 100.0, 0.0), 1.0)
    except ValueError:
        return None


def _gamma_srgb(channel: float) -> float:
    clamped = min(max(channel, 0.0), 1.0)
    if clamped <= _LINEAR_SRGB_THRESHOLD:
        return clamped * 12.92
    return 1.055 * math.pow(clamped, 1.0 / 2.4) - 0.055


def _parse_rgb_func(parts: list[str]) -> tuple[float, float, float] | None:
    channels = [_channel(p) for p in parts[:3]]
    if any(c is None for c in channels):
        return None
    r, g, b = channels
    assert r is not None and g is not None and b is not None
    return r, g, b


def _parse_hsl_func(parts: list[str]) -> tuple[float, float, float] | None:
    hue_deg = _angle_deg(parts[0])
    sat = _percent(parts[1])
    light = _percent(parts[2])
    if hue_deg is None or sat is None or light is None:
        return None
    hue = (hue_deg % 360.0) / 360.0
    if sat == 0.0:
        return light, light, light
    q = light * (1.0 + sat) if light < 0.5 else light + sat - light * sat
    p = 2.0 * light - q

    def _hue_to_rgb(t: float) -> float:
        t_mod = t % 1.0
        if t_mod < 1.0 / 6.0:
            return p + (q - p) * 6.0 * t_mod
        if t_mod < 0.5:
            return q
        if t_mod < 2.0 / 3.0:
            return p + (q - p) * (2.0 / 3.0 - t_mod) * 6.0
        return p

    return _hue_to_rgb(hue + 1.0 / 3.0), _hue_to_rgb(hue), _hue_to_rgb(hue - 1.0 / 3.0)


def _oklab_to_srgb(lightness: float, a: float, b_axis: float) -> tuple[float, float, float]:
    l_ = lightness + 0.3963377774 * a + 0.2158037573 * b_axis
    m_ = lightness - 0.1055613458 * a - 0.0638541728 * b_axis
    s_ = lightness - 0.0894841775 * a - 1.2914855480 * b_axis
    long_l, medium_m, short_s = l_ * l_ * l_, m_ * m_ * m_, s_ * s_ * s_
    r = +4.0767416621 * long_l - 3.3077115913 * medium_m + 0.2309699292 * short_s
    g = -1.2684380046 * long_l + 2.6097574011 * medium_m - 0.3413193965 * short_s
    b = -0.0041960863 * long_l - 0.7034186147 * medium_m + 1.7076147010 * short_s
    return _gamma_srgb(r), _gamma_srgb(g), _gamma_srgb(b)


def _parse_oklch_func(parts: list[str]) -> tuple[float, float, float] | None:
    try:
        l_raw = float(parts[0][:-1]) / 100.0 if parts[0].endswith("%") else float(parts[0])
        c_raw = float(parts[1][:-1]) * 0.004 if parts[1].endswith("%") else float(parts[1])
    except ValueError:
        return None
    hue_deg = _angle_deg(parts[2])
    if hue_deg is None:
        return None
    chroma = max(c_raw, 0.0)
    hue_rad = math.radians(hue_deg)
    return _oklab_to_srgb(
        min(max(l_raw, 0.0), 1.0),
        chroma * math.cos(hue_rad),
        chroma * math.sin(hue_rad),
    )


def parse_color(value: str) -> tuple[float, float, float] | None:
    """Parse #rgb, #rrggbb, rgb(), rgba(), hsl(), hsla(), or oklch() into sRGB 0..1.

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
    name = func_match.group(1).lower()
    parts = [p for p in _SEPARATORS_RE.split(func_match.group(2).strip()) if p]
    if len(parts) not in (3, 4):
        return None
    if len(parts) == 4:
        alpha = _alpha(parts[3])
        if alpha is None or alpha < 1.0:
            return None
    if name in ("rgb", "rgba"):
        return _parse_rgb_func(parts)
    if name in ("hsl", "hsla"):
        return _parse_hsl_func(parts)
    return _parse_oklch_func(parts)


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
