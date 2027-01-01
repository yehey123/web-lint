"""Call-to-action rules CTA001, CTA002 and CTA003 for the primary button colour."""

from __future__ import annotations

import re

from web_lint.color import contrast_ratio, oklch_lc
from web_lint.css_model import Decl, Doc
from web_lint.rules.model import Model, Report, base_tokens, is_button
from web_lint.rules.values import color, squash

_CTA_BG_RE = re.compile(r"var\(\s*--cta-bg\s*\)")
_PRIMARY_CTA_RE = re.compile(r"data-cta=([\"'])primary\1", re.IGNORECASE)
_BG_PROPS = frozenset({"background", "background-color"})
_BUTTON_FORBIDDEN_VALUES = frozenset({"var(--primary)", "var(--accent)", "var(--secondary)"})


def _check_cta_surface(
    bg_decl: Decl,
    bg: tuple[float, float, float],
    lightness: float,
    surface_decl: Decl | None,
    root: dict[str, Decl],
    label: str,
    rep: Report,
) -> None:
    if surface_decl is None:
        return
    surface = color(surface_decl, root)
    if surface is None:
        return
    delta = abs(lightness - oklch_lc(surface)[0])
    if delta < 0.35:
        rep.add(
            bg_decl.line,
            bg_decl.col,
            "CTA001",
            f"{label} --cta-bg lightness differs from --surface by {delta:.3f}; minimum is 0.350",
        )
    ratio = contrast_ratio(bg, surface)
    if ratio < 3.0:
        rep.add(
            bg_decl.line,
            bg_decl.col,
            "CTA001",
            f"{label} --cta-bg contrast against --surface is {ratio:.2f}; minimum is 3.00",
        )


def _check_cta_tokens(
    tokens: dict[str, Decl],
    own: dict[str, Decl],
    root: dict[str, Decl],
    label: str,
    rep: Report,
) -> None:
    bg_decl = own["--cta-bg"]
    bg = color(bg_decl, root)
    if bg is None:
        return
    lightness, chroma = oklch_lc(bg)
    if chroma < 0.09:
        rep.add(
            bg_decl.line,
            bg_decl.col,
            "CTA001",
            f"{label} --cta-bg chroma is {chroma:.4f}; minimum is 0.09",
        )
    _check_cta_surface(bg_decl, bg, lightness, tokens.get("--surface"), root, label, rep)
    ink_decl = tokens.get("--cta-ink")
    ink = color(ink_decl, root) if ink_decl is not None else None
    if ink is not None:
        ratio = contrast_ratio(ink, bg)
        if ratio < 4.5:
            rep.add(
                bg_decl.line,
                bg_decl.col,
                "CTA001",
                f"{label} --cta-ink on --cta-bg contrast is {ratio:.2f}; minimum is 4.50",
            )


def check_cta001(model: Model, rep: Report) -> None:
    for mode, scope in model.modes.items():
        if "--cta-bg" in scope.base_own:
            _check_cta_tokens(
                base_tokens(model, mode), scope.base_own, model.root, f"{mode} base", rep
            )
    for variant in model.variants:
        if "--cta-bg" in variant.own:
            tokens = {**base_tokens(model, variant.mode), **variant.own}
            _check_cta_tokens(tokens, variant.own, model.root, f"{variant.mode} variant", rep)


def check_cta002(doc: Doc, rep: Report) -> None:
    for rule in doc.rules:
        parts = [p.strip() for p in rule.selector.split(",")]
        primary_here = bool(_PRIMARY_CTA_RE.search(rule.selector))
        targets_button = any(is_button(p) for p in parts)
        for decl in rule.decls:
            if decl.prop not in _BG_PROPS:
                continue
            if _CTA_BG_RE.search(decl.value) and not all(_PRIMARY_CTA_RE.search(p) for p in parts):
                rep.add(
                    decl.line,
                    decl.col,
                    "CTA002",
                    f"var(--cta-bg) in {decl.prop} is only allowed where every selector has "
                    f'data-cta="primary"; selector is {rule.selector}',
                )
            if (
                targets_button
                and not primary_here
                and squash(decl.value) in _BUTTON_FORBIDDEN_VALUES
            ):
                rep.add(
                    decl.line,
                    decl.col,
                    "CTA002",
                    f'button {decl.prop} is {decl.value}; only data-cta="primary" may fill '
                    "buttons with a brand colour",
                )


def check_cta003(doc: Doc, rep: Report) -> None:
    if not doc.is_html:
        return
    for line, col in doc.ctas[1:]:
        rep.add(
            line,
            col,
            "CTA003",
            f'extra data-cta="primary" element; a document may have one (found {len(doc.ctas)})',
        )
