"""Icon and navigation rules (ICO001-ICO006, NAV001-NAV004) for web-lint."""

from __future__ import annotations

import re
from typing import Protocol

from web_lint.css import Doc
from web_lint.html_scan import HtmlDoc, HtmlElement

_EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")
_PX_RE = re.compile(r"^([+-]?(?:\d+\.?\d*|\.\d+))px$", re.IGNORECASE)
_BRAND_CLASSES = frozenset({"brand-mark", "rail-monogram", "monogram"})


class _Reporter(Protocol):
    def add(self, line: int, col: int, rule: str, message: str) -> None: ...


def _svg_dim(val: str) -> float | None:
    raw = val.strip().lower().removesuffix("px")
    try:
        return float(raw)
    except ValueError:
        return None


def _is_ui_svg(el: HtmlElement) -> bool:
    if "data-graphic" in el.attrs:
        return False
    if any(t in ("nav", "button", "a") for t in el.parent_tags):
        return True
    w = _svg_dim(el.attrs.get("width", ""))
    h = _svg_dim(el.attrs.get("height", ""))
    return (w is not None and w <= 32.0) or (h is not None and h <= 32.0)


def _check_stroke_svg(el: HtmlElement, rep: _Reporter) -> None:
    if el.attrs.get("fill", "").strip().lower() != "none":
        return
    sw = el.attrs.get("stroke-width")
    if sw is not None and sw.strip() != "1.75":
        rep.add(
            el.line, el.col, "ICO002", f'stroke <svg> must use stroke-width="1.75" (got "{sw}")'
        )
    stroke = el.attrs.get("stroke")
    if stroke is not None and stroke.strip() != "currentColor":
        rep.add(
            el.line,
            el.col,
            "ICO003",
            f'stroke <svg> must use stroke="currentColor" (got "{stroke}")',
        )


def _check_svgs(html_doc: HtmlDoc, rep: _Reporter) -> None:
    for el in html_doc.elements:
        if el.tag != "svg":
            continue
        if _is_ui_svg(el) and el.attrs.get("viewbox", "").strip() != "0 0 24 24":
            rep.add(el.line, el.col, "ICO001", 'UI <svg> must use viewBox="0 0 24 24"')
        _check_stroke_svg(el, rep)


def _is_rail_toggle(el: HtmlElement) -> bool:
    return (
        el.attrs.get("id") == "rail-toggle"
        or "data-rail-toggle" in el.attrs
        or el.has_class("rail-toggle")
    )


def _is_brand_mark(el: HtmlElement) -> bool:
    if "data-brand-mark" in el.attrs:
        return True
    classes = set(el.attrs.get("class", "").split())
    return bool(classes & _BRAND_CLASSES)


def _check_button_or_link(el: HtmlElement, rep: _Reporter) -> None:
    has_label = any(k in el.attrs for k in ("aria-label", "aria-labelledby", "title"))
    if "svg" in el.children_tags and not el.text.strip() and not has_label:
        rep.add(
            el.line,
            el.col,
            "ICO004",
            f"icon-only <{el.tag}> must have aria-label, aria-labelledby, or title",
        )
    in_rail = any("rail-nav" in pa.get("class", "").split() for pa in el.parent_attrs)
    if (in_rail or "data-nav-item" in el.attrs) and not any(
        k in el.attrs for k in ("data-tooltip", "title", "aria-label")
    ):
        rep.add(
            el.line,
            el.col,
            "ICO005",
            "rail nav item must provide data-tooltip, title, or aria-label",
        )


def _check_controls(html_doc: HtmlDoc, rep: _Reporter) -> None:
    for el in html_doc.elements:
        if el.tag in ("button", "a"):
            _check_button_or_link(el, rep)
        if (el.tag in ("nav", "button") or (el.tag == "a" and "data-cta" in el.attrs)) and (
            _EMOJI_RE.search(el.text)
        ):
            rep.add(el.line, el.col, "ICO006", f"Unicode emoji disallowed inside <{el.tag}>")


def _has_active_nav_item(el: HtmlElement, is_astro: bool) -> bool:
    cur = el.attrs.get("aria-current")
    sel = el.attrs.get("aria-selected")
    if cur == "page" or sel == "true":
        return True
    if is_astro:
        return (cur is not None and cur.startswith("{")) or (
            sel is not None and sel.startswith("{")
        )
    return False


def _check_nav(html_doc: HtmlDoc, full_doc: bool, rep: _Reporter, is_astro: bool = False) -> None:
    toggles = [el for el in html_doc.elements if _is_rail_toggle(el)]
    for t in toggles:
        aria_exp = t.attrs.get("aria-expanded")
        if is_astro and aria_exp is not None and aria_exp.startswith("{"):
            continue
        if aria_exp not in ("true", "false"):
            rep.add(t.line, t.col, "NAV002", 'rail toggle must declare aria-expanded="true|false"')
    if full_doc and toggles and not any(_is_brand_mark(el) for el in html_doc.elements):
        rep.add(
            toggles[0].line,
            toggles[0].col,
            "NAV001",
            "rail toggle requires a brand mark ([data-brand-mark]/.brand-mark/.monogram)",
        )
    navs = [el for el in html_doc.elements if el.tag == "nav"]
    if navs:
        primary_nav = navs[0]
        nav_items = [
            el
            for el in html_doc.elements
            if el.tag in ("a", "button") and any(pa is primary_nav.attrs for pa in el.parent_attrs)
        ]
        if nav_items and not any(_has_active_nav_item(it, is_astro) for it in nav_items):
            rep.add(
                primary_nav.line,
                primary_nav.col,
                "NAV003",
                'primary <nav> needs aria-current="page" or aria-selected="true" item',
            )


def _check_nav004(doc: Doc, rep: _Reporter) -> None:
    for rule in doc.rules:
        if '[data-cta="primary"]' not in rule.selector.replace("'", '"'):
            continue
        for decl in rule.decls:
            if decl.prop not in ("height", "min-height"):
                continue
            m = _PX_RE.match(decl.value.strip())
            if m and float(m.group(1)) < 40.0:
                rep.add(
                    decl.line,
                    decl.col,
                    "NAV004",
                    f'[data-cta="primary"] {decl.prop} {decl.value} must be >= 40px',
                )


def _nav_active_labels(html_doc: HtmlDoc) -> set[str]:
    labels: set[str] = set()
    for el in html_doc.elements:
        is_active = (
            el.attrs.get("aria-current") == "page" or el.attrs.get("aria-selected") == "true"
        )
        if is_active:
            txt = " ".join(el.text.split()).lower()
            if txt:
                labels.add(txt)
    return labels


def _check_nav005(html_doc: HtmlDoc, rep: _Reporter) -> None:
    nav_active = _nav_active_labels(html_doc)
    for el in html_doc.elements:
        el_id = el.attrs.get("id", "")
        if el_id == "stage-view-label" or "data-view-label" in el.attrs:
            rep.add(el.line, 1, "NAV005", "Redundant view-label echo inside <main>")
            continue
        if "stage-title" in el.attrs.get("class", "").split():
            txt = " ".join(el.text.split()).lower()
            if txt and txt in nav_active:
                rep.add(el.line, 1, "NAV005", "Topbar title echoes active <nav> label")


def check_icons_nav(
    doc: Doc, html_doc: HtmlDoc, full_doc: bool, rep: _Reporter, is_astro: bool = False
) -> None:
    """Run ICO001-ICO006 and NAV001-NAV005 checks."""
    _check_svgs(html_doc, rep)
    _check_controls(html_doc, rep)
    _check_nav(html_doc, full_doc, rep, is_astro=is_astro)
    _check_nav004(doc, rep)
    _check_nav005(html_doc, rep)
