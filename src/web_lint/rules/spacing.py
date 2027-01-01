"""Spacing rules SPC001 to SPC005 for the spacing scale, token steps and margins."""

from __future__ import annotations

import re

from web_lint.css_model import Decl, Doc
from web_lint.rules.lengths import (
    NUMBER,
    SPACING_SCALE_PX,
    is_spacing,
    lengths,
    on_scale,
    shorthand_bottom_px,
    single_px,
)
from web_lint.rules.model import Model, Report
from web_lint.rules.values import resolve, root_length, strip_vars

_SPACING_SCALE_TEXT = ", ".join(f"{v:g}" for v in SPACING_SCALE_PX)
_MAX_SPACING_VALUES = 3
_CLASS_OR_ID_RE = re.compile(r"[.#][A-Za-z_-][\w-]*")
_PX_LITERAL_RE = re.compile(rf"(?<![\w.])({NUMBER})px(?![\w%])", re.IGNORECASE)
_HEIGHT_PROPS = frozenset({"height", "min-height", "max-height"})


def check_spc001(doc: Doc, root: dict[str, Decl], rep: Report) -> None:
    for rule in doc.rules:
        for decl in rule.decls:
            if not is_spacing(decl.prop):
                continue
            for literal, px in lengths(strip_vars(resolve(decl.value, root))):
                if not on_scale(abs(px)):
                    rep.add(
                        decl.line,
                        decl.col,
                        "SPC001",
                        f"{decl.prop} {literal} is {abs(px):g}px, off the spacing scale; "
                        f"allowed px values are {_SPACING_SCALE_TEXT}",
                    )


def check_spc002(model: Model, rep: Report) -> None:
    tight = root_length(model.root, "--space-tight")
    default = root_length(model.root, "--space-default")
    section = root_length(model.root, "--space-section")
    if tight is not None and default is not None and default[1] < 2 * tight[1]:
        rep.add(
            default[0].line,
            default[0].col,
            "SPC002",
            f"--space-default is {default[1]:g}px; must be at least 2 x --space-tight "
            f"({2 * tight[1]:g}px)",
        )
    if default is not None and section is not None and section[1] < 2 * default[1]:
        rep.add(
            section[0].line,
            section[0].col,
            "SPC002",
            f"--space-section is {section[1]:g}px; must be at least 2 x --space-default "
            f"({2 * default[1]:g}px)",
        )


def _record_spc003_decl(
    key: str,
    decl: Decl,
    values: set[float],
    root: dict[str, Decl],
    rep: Report,
) -> None:
    for _literal, px in lengths(strip_vars(resolve(decl.value, root))):
        value = round(abs(px), 6)
        if value == 0 or value in values:
            continue
        values.add(value)
        if len(values) == _MAX_SPACING_VALUES + 1:
            rep.add(
                decl.line,
                decl.col,
                "SPC003",
                f"{key} uses {len(values)} distinct non-zero spacing values; limit is "
                f"{_MAX_SPACING_VALUES} (new value {value:g}px)",
            )


def check_spc003(doc: Doc, root: dict[str, Decl], rep: Report) -> None:
    groups: dict[str, set[float]] = {}
    for rule in doc.rules:
        if rule.selector == "[inline]":
            continue
        found = _CLASS_OR_ID_RE.search(rule.selector.split(",")[0])
        if found is None:
            continue
        key = found.group(0)
        values = groups.setdefault(key, set())
        for decl in rule.decls:
            if is_spacing(decl.prop):
                _record_spc003_decl(key, decl, values, root, rep)


def _extract_font_and_margin(
    decls: tuple[Decl, ...], root: dict[str, Decl]
) -> tuple[float | None, float | None, Decl | None]:
    font_px: float | None = None
    margin_px: float | None = None
    margin_decl: Decl | None = None
    for decl in decls:
        if decl.prop == "font-size":
            font_px = single_px(resolve(decl.value, root))
        elif decl.prop == "margin-bottom":
            margin_decl = decl
            margin_px = single_px(resolve(decl.value, root))
        elif decl.prop == "margin":
            margin_decl = decl
            margin_px = shorthand_bottom_px(resolve(decl.value, root))
    return font_px, margin_px, margin_decl


def check_spc004(doc: Doc, root: dict[str, Decl], rep: Report) -> None:
    for rule in doc.rules:
        font_px, margin_px, margin_decl = _extract_font_and_margin(rule.decls, root)
        if font_px is None or margin_px is None or margin_decl is None:
            continue
        if margin_px == 0 or font_px < 20:
            continue
        if margin_px < 0.75 * font_px:
            rep.add(
                margin_decl.line,
                margin_decl.col,
                "SPC004",
                f"margin-bottom is {margin_px:g}px with font-size {font_px:g}px; minimum is "
                f"0.75 x font-size ({0.75 * font_px:g}px)",
            )


def check_spc005(doc: Doc, root: dict[str, Decl], rep: Report) -> None:
    for rule in doc.rules:
        for decl in rule.decls:
            if decl.prop not in _HEIGHT_PROPS:
                continue
            for match in _PX_LITERAL_RE.finditer(strip_vars(resolve(decl.value, root))):
                value = float(match.group(1))
                if value >= 16 and value % 4 != 0:
                    rep.add(
                        decl.line,
                        decl.col,
                        "SPC005",
                        f"{decl.prop} {match.group(0)} is not a multiple of 4; literals of "
                        "16px and above must be",
                    )
