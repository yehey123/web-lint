"""Colour token rules CLR005, CLR009, CLR010, CLR011 and CLR012."""

from __future__ import annotations

import re

from web_lint.color import contrast_ratio, oklch_lc
from web_lint.color_parse import parse_color
from web_lint.css_model import Decl, Doc
from web_lint.rules.model import Model, Report, base_tokens
from web_lint.rules.values import color

_CONTRAST_PAIRS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("--ink", ("--bg", "--surface")),
    ("--muted", ("--bg", "--surface")),
    ("--primary-ink", ("--primary",)),
    ("--secondary-ink", ("--secondary",)),
)
_COLOR_VALUE_RE = re.compile(r"\s*(?:#|rgba?\(|hsla?\(|oklch\()", re.IGNORECASE)


def _check_clr005_pair(
    mode: str,
    fg_name: str,
    fg_decl: Decl,
    bg_name: str,
    tokens: dict[str, Decl],
    root: dict[str, Decl],
    rep: Report,
) -> None:
    fg = color(fg_decl, root)
    bg_decl = tokens.get(bg_name)
    if fg is None or bg_decl is None:
        return
    bg = color(bg_decl, root)
    if bg is None:
        return
    ratio = contrast_ratio(fg, bg)
    if ratio < 4.5:
        rep.add(
            fg_decl.line,
            fg_decl.col,
            "CLR005",
            f"{fg_name} on {bg_name} contrast is {ratio:.2f} in {mode} base; minimum is 4.50",
        )


def check_clr005(model: Model, rep: Report) -> None:
    for mode in model.modes:
        tokens = base_tokens(model, mode)
        for fg_name, bg_names in _CONTRAST_PAIRS:
            fg_decl = tokens.get(fg_name)
            if fg_decl is None:
                continue
            for bg_name in bg_names:
                _check_clr005_pair(mode, fg_name, fg_decl, bg_name, tokens, model.root, rep)


def check_clr009(model: Model, rep: Report) -> None:
    dark = model.modes.get("dark")
    light = model.modes.get("light")
    if dark is None or light is None:
        return
    for src, other, label in (
        (dark.base_own, light.base_own, "dark"),
        (light.base_own, dark.base_own, "light"),
    ):
        for name, decl in src.items():
            if name.startswith("--") and _COLOR_VALUE_RE.match(decl.value) and name not in other:
                rep.add(
                    decl.line,
                    decl.col,
                    "CLR009",
                    f"{name} is a colour in the {label} base but is not declared in the other base",
                )
    dark_bg = dark.base_own.get("--bg")
    light_bg = light.base_own.get("--bg")
    if dark_bg is None or light_bg is None:
        return
    dark_rgb = parse_color(dark_bg.value)
    light_rgb = parse_color(light_bg.value)
    if dark_rgb is None or light_rgb is None:
        return
    dark_l = oklch_lc(dark_rgb)[0]
    light_l = oklch_lc(light_rgb)[0]
    if dark_l >= light_l:
        rep.add(
            dark_bg.line,
            dark_bg.col,
            "CLR009",
            f"dark --bg lightness is {dark_l:.3f}; must be below light --bg lightness "
            f"{light_l:.3f}",
        )


def check_clr010(model: Model, rep: Report) -> None:
    for mode in model.modes:
        tokens = base_tokens(model, mode)
        for name in ("--bg", "--surface"):
            decl = tokens.get(name)
            if decl is None:
                continue
            rgb = color(decl, model.root)
            if rgb is None:
                continue
            chroma = oklch_lc(rgb)[1]
            if chroma > 0.015:
                rep.add(
                    decl.line,
                    decl.col,
                    "CLR010",
                    f"{name} chroma is {chroma:.4f} in {mode} base; maximum is 0.015",
                )


def check_clr011(model: Model, rep: Report) -> None:
    for mode, scope in model.modes.items():
        scheme = scope.base_own.get("color-scheme")
        if scheme is None:
            rep.add(
                scope.base_line,
                1,
                "CLR011",
                f"{mode} base must declare color-scheme: {mode}",
            )
        elif scheme.value.lower() != mode:
            rep.add(
                scheme.line,
                scheme.col,
                "CLR011",
                f"{mode} base declares color-scheme: {scheme.value}; must be {mode}",
            )


def check_clr012(doc: Doc, model: Model, rep: Report) -> None:
    for rule in doc.rules:
        for decl in rule.decls:
            if "gradient(" in decl.value.lower():
                rep.add(
                    decl.line,
                    decl.col,
                    "CLR012",
                    f"gradient() is not allowed; {decl.prop} uses one",
                )
    if "dark" not in model.modes:
        return
    tokens = base_tokens(model, "dark")
    for name in ("--primary", "--accent"):
        token = tokens.get(name)
        if token is None:
            continue
        rgb = color(token, model.root)
        if rgb is None:
            continue
        chroma = oklch_lc(rgb)[1]
        if chroma > 0.10:
            rep.add(
                token.line,
                token.col,
                "CLR012",
                f"dark {name} chroma is {chroma:.4f}; maximum is 0.10",
            )
