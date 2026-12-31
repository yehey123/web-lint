"""Extended colour rules (CLR001-CLR004, CLR006-CLR008) for web-lint."""

from __future__ import annotations

import re
from typing import Any, Protocol

from web_lint.color import oklch_lch, parse_color
from web_lint.css import Decl, Doc

_STATUS_PREFIXES = ("--ok", "--warn", "--err")
_CLR008_PROPS = frozenset({"color", "background", "background-color"})
_CLR008_EXEMPT_RE = re.compile(
    r"(?:^:root\b|^html\b|\[data-mode|\[data-theme|\[data-cta|^\[inline\])",
    re.IGNORECASE,
)
_COLOR_LIT_RE = re.compile(
    r"(?:#[0-9a-fA-F]{3,6}\b|(?:rgba?|hsla?|oklch)\([^)]+\))",
    re.IGNORECASE,
)
_VAR_RE = re.compile(r"var\(\s*(--[\w-]+)\s*(?:,[^()]*)?\)")


class _Reporter(Protocol):
    def add(self, line: int, col: int, rule: str, message: str) -> None: ...


class _ModeScope(Protocol):
    base_own: dict[str, Decl]
    base_line: int


class _Model(Protocol):
    root: dict[str, Decl]
    modes: dict[str, Any]


def _resolve_lch(
    decl: Decl,
    root: dict[str, Decl],
    mode_own: dict[str, Decl],
    depth: int = 0,
) -> tuple[float, float, float] | None:
    val = decl.value.strip()
    if depth < 5:
        m = _VAR_RE.fullmatch(val)
        if m:
            target = mode_own.get(m.group(1)) or root.get(m.group(1))
            if target is not None:
                return _resolve_lch(target, root, mode_own, depth + 1)
    rgb = parse_color(val)
    return oklch_lch(rgb) if rgb is not None else None


def _hue_clusters(hues: list[float], span: float = 40.0) -> int:
    if not hues:
        return 0
    ordered = sorted(hues)
    clusters = 1
    anchor = ordered[0]
    for h in ordered[1:]:
        if h - anchor > span:
            clusters += 1
            anchor = h
    if clusters > 1 and (ordered[0] + 360.0 - anchor) <= span:
        clusters -= 1
    return clusters


def _min_hue_arc(hues: list[float]) -> float:
    if len(hues) <= 1:
        return 0.0
    ordered = sorted(hues)
    gaps = [ordered[i + 1] - ordered[i] for i in range(len(ordered) - 1)]
    gaps.append(ordered[0] + 360.0 - ordered[-1])
    return 360.0 - max(gaps)


def _hue_diff(h1: float, h2: float) -> float:
    d = abs(h1 - h2) % 360.0
    return min(d, 360.0 - d)


def _check_mode_tokens(
    mode: str,
    scope: _ModeScope,
    root: dict[str, Decl],
    rep: _Reporter,
) -> None:
    harmony_hues: list[float] = []
    neutral_hues: list[float] = []
    chromatic_count = 0
    for name, decl in scope.base_own.items():
        if not name.startswith("--"):
            continue
        lch = _resolve_lch(decl, root, scope.base_own)
        if lch is None:
            continue
        _, chroma, hue = lch
        if chroma > 0.28:
            rep.add(decl.line, decl.col, "CLR003", f"{name} chroma {chroma:.3f} exceeds 0.28")
        if chroma > 0.03 and not name.startswith("--cta-"):
            chromatic_count += 1
            if not name.startswith(_STATUS_PREFIXES):
                harmony_hues.append(hue)
        if 0.003 < chroma <= 0.015:
            neutral_hues.append(hue)
    _report_mode_counts(mode, scope.base_line, harmony_hues, neutral_hues, chromatic_count, rep)


def _report_mode_counts(
    mode: str,
    line: int,
    harmony_hues: list[float],
    neutral_hues: list[float],
    chromatic_count: int,
    rep: _Reporter,
) -> None:
    if _hue_clusters(harmony_hues) > 3:
        rep.add(line, 1, "CLR001", f"{mode} mode uses > 3 chromatic hue clusters")
    if chromatic_count > 6:
        rep.add(
            line, 1, "CLR002", f"{mode} mode defines {chromatic_count} chromatic tokens (max 6)"
        )
    if _min_hue_arc(neutral_hues) > 90.0:
        rep.add(line, 1, "CLR004", f"{mode} mode tinted neutrals span > 90 degrees")


def _check_clr006_dark(scope: _ModeScope, root: dict[str, Decl], rep: _Reporter) -> None:
    bg = scope.base_own.get("--bg")
    bg_lch = _resolve_lch(bg, root, scope.base_own) if bg else None
    if bg is None or bg_lch is None:
        return
    if bg_lch[0] > 0.22:
        rep.add(bg.line, bg.col, "CLR006", f"dark --bg L={bg_lch[0]:.2f} must be <= 0.22")
    surf = scope.base_own.get("--surface")
    surf_lch = _resolve_lch(surf, root, scope.base_own) if surf else None
    if surf_lch is not None and bg_lch[0] > surf_lch[0] + 0.02:
        rep.add(bg.line, bg.col, "CLR006", "dark --bg L must be <= --surface L + 0.02")


def _check_clr006_light(scope: _ModeScope, root: dict[str, Decl], rep: _Reporter) -> None:
    bg = scope.base_own.get("--bg")
    bg_lch = _resolve_lch(bg, root, scope.base_own) if bg else None
    if bg is not None and bg_lch is not None and bg_lch[0] < 0.92:
        rep.add(bg.line, bg.col, "CLR006", f"light --bg L={bg_lch[0]:.2f} must be >= 0.92")
    ink = scope.base_own.get("--ink")
    ink_lch = _resolve_lch(ink, root, scope.base_own) if ink else None
    if ink is not None and ink_lch is not None and ink_lch[0] > 0.25:
        rep.add(ink.line, ink.col, "CLR006", f"light --ink L={ink_lch[0]:.2f} must be <= 0.25")


def _check_clr006(mode: str, scope: _ModeScope, root: dict[str, Decl], rep: _Reporter) -> None:
    if mode == "dark":
        _check_clr006_dark(scope, root, rep)
    elif mode == "light":
        _check_clr006_light(scope, root, rep)


def _check_clr007(mode: str, scope: _ModeScope, root: dict[str, Decl], rep: _Reporter) -> None:
    cta = scope.base_own.get("--cta-bg")
    if cta is None:
        return
    cta_lch = _resolve_lch(cta, root, scope.base_own)
    if cta_lch is None or cta_lch[1] < 0.05:
        return
    for key in ("--primary", "--accent"):
        acc = scope.base_own.get(key)
        if acc is None:
            continue
        acc_lch = _resolve_lch(acc, root, scope.base_own)
        if acc_lch is None or acc_lch[1] < 0.05:
            continue
        if _hue_diff(cta_lch[2], acc_lch[2]) < 25.0 and abs(cta_lch[0] - acc_lch[0]) < 0.15:
            rep.add(
                cta.line,
                cta.col,
                "CLR007",
                f"{mode} --cta-bg and {key} lack >= 25deg hue or >= 0.15 L distinction",
            )


def _check_decl_clr008(decl: Decl, rep: _Reporter) -> None:
    if decl.prop not in _CLR008_PROPS:
        return
    for m in _COLOR_LIT_RE.finditer(decl.value):
        rgb = parse_color(m.group(0))
        if rgb is not None and oklch_lch(rgb)[1] > 0.08:
            rep.add(
                decl.line,
                decl.col,
                "CLR008",
                f"raw chromatic literal {m.group(0)} on {decl.prop}; use a CSS token",
            )


def _check_clr008(doc: Doc, model: _Model, rep: _Reporter) -> None:
    if not model.root and not model.modes:
        return
    for rule in doc.rules:
        if _CLR008_EXEMPT_RE.search(rule.selector):
            continue
        for decl in rule.decls:
            _check_decl_clr008(decl, rep)


_CLR013_SEL_RE = re.compile(
    r"(?:\.(?:pass|fail|is-pass|is-fail|status-pass|status-fail|badge-pass|badge-fail)\b"
    r"|\[data-status\s*=\s*['\"](?:pass|fail)['\"]\])",
    re.IGNORECASE,
)
_CLR013_TOKENS = frozenset(
    {"--ok", "--err", "--success", "--error", "--cta-bg", "--pass-bg", "--fail-bg"}
)
_CLR013_BG_PROPS = frozenset({"background", "background-color"})


def _check_clr013_decl(decl: Decl, rep: _Reporter) -> None:
    if decl.prop not in _CLR013_BG_PROPS:
        return
    for var_m in _VAR_RE.finditer(decl.value):
        if var_m.group(1) in _CLR013_TOKENS:
            rep.add(
                decl.line,
                decl.col,
                "CLR013",
                f"Status row/badge styled with chromatic background token {var_m.group(1)}",
            )
            return
    for lit_m in _COLOR_LIT_RE.finditer(decl.value):
        parsed = parse_color(lit_m.group(0))
        if parsed is not None:
            _, c, _ = oklch_lch(parsed)
            if c > 0.04:
                rep.add(
                    decl.line,
                    decl.col,
                    "CLR013",
                    f"Status row/badge styled with chromatic background (C={c:.3f} > 0.04)",
                )
                return


def _check_clr013(doc: Doc, rep: _Reporter) -> None:
    for rule in doc.rules:
        if not _CLR013_SEL_RE.search(rule.selector):
            continue
        for decl in rule.decls:
            _check_clr013_decl(decl, rep)


def check_color_ext(doc: Doc, model: _Model, rep: _Reporter) -> None:
    """Run CLR001-CLR004, CLR006-CLR008, and CLR013 checks."""
    for mode, scope in model.modes.items():
        _check_mode_tokens(mode, scope, model.root, rep)
        _check_clr006(mode, scope, model.root, rep)
        _check_clr007(mode, scope, model.root, rep)
    _check_clr008(doc, model, rep)
    _check_clr013(doc, rep)
