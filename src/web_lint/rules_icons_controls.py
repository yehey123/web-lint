"""SVG stroke and icon-control checks for web-lint."""

from __future__ import annotations

import re
from typing import Protocol

from web_lint.html_scan import HtmlDoc, HtmlElement

_EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")


class Reporter(Protocol):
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


def _check_stroke_svg(el: HtmlElement, rep: Reporter) -> None:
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


def check_svgs(html_doc: HtmlDoc, rep: Reporter) -> None:
    for el in html_doc.elements:
        if el.tag != "svg":
            continue
        if _is_ui_svg(el) and el.attrs.get("viewbox", "").strip() != "0 0 24 24":
            rep.add(el.line, el.col, "ICO001", 'UI <svg> must use viewBox="0 0 24 24"')
        _check_stroke_svg(el, rep)


def _check_button_or_link(el: HtmlElement, rep: Reporter) -> None:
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


def check_controls(html_doc: HtmlDoc, rep: Reporter) -> None:
    for el in html_doc.elements:
        if el.tag in ("button", "a"):
            _check_button_or_link(el, rep)
        if (el.tag in ("nav", "button") or (el.tag == "a" and "data-cta" in el.attrs)) and (
            _EMOJI_RE.search(el.text)
        ):
            rep.add(el.line, el.col, "ICO006", f"Unicode emoji disallowed inside <{el.tag}>")
