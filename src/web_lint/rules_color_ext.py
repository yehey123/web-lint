"""Extended colour rules (CLR001-CLR004, CLR006-CLR008) for web-lint."""

from __future__ import annotations

import re
from typing import Any, Protocol

from web_lint.color import oklch_lch
from web_lint.color_parse import parse_color
from web_lint.css_model import Decl, Doc
from web_lint.rules_color_mode import (
    VAR_RE,
    Reporter,
    check_clr006,
    check_clr007,
    check_mode_tokens,
)

_CLR008_PROPS = frozenset({"color", "background", "background-color"})

_CLR008_EXEMPT_RE = re.compile(
    r"(?:^:root\b|^html\b|\[data-mode|\[data-theme|\[data-cta|^\[inline\])",
    re.IGNORECASE,
)

_COLOR_LIT_RE = re.compile(
    r"(?:#[0-9a-fA-F]{3,6}\b|(?:rgba?|hsla?|oklch)\([^)]+\))",
    re.IGNORECASE,
)


class _Model(Protocol):
    root: dict[str, Decl]
    modes: dict[str, Any]


def _check_decl_clr008(decl: Decl, rep: Reporter) -> None:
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


def _check_clr008(doc: Doc, model: _Model, rep: Reporter) -> None:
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


def _check_clr013_decl(decl: Decl, rep: Reporter) -> None:
    if decl.prop not in _CLR013_BG_PROPS:
        return
    for var_m in VAR_RE.finditer(decl.value):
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


def _check_clr013(doc: Doc, rep: Reporter) -> None:
    for rule in doc.rules:
        if not _CLR013_SEL_RE.search(rule.selector):
            continue
        for decl in rule.decls:
            _check_clr013_decl(decl, rep)


def check_color_ext(doc: Doc, model: _Model, rep: Reporter) -> None:
    """Run CLR001-CLR004, CLR006-CLR008, and CLR013 checks."""
    for mode, scope in model.modes.items():
        check_mode_tokens(mode, scope, model.root, rep)
        check_clr006(mode, scope, model.root, rep)
        check_clr007(mode, scope, model.root, rep)
    _check_clr008(doc, model, rep)
    _check_clr013(doc, rep)
