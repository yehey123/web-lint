"""Layout and scroll-region rules (LAY001-LAY005) for web-lint."""

from __future__ import annotations

import re
from typing import Protocol

from web_lint.css_model import Doc, Rule
from web_lint.html_scan import HtmlDoc

_VH_RE = re.compile(r"([+-]?(?:\d+\.?\d*|\.\d+))\s*d?vh\b", re.IGNORECASE)
_HTML_BODY_SEL_RE = re.compile(r"(?:^|,)\s*(?:html|body)\b", re.IGNORECASE)
_PX_VAL_RE = re.compile(r"^(\d+(?:\.\d+)?)\s*px$", re.IGNORECASE)
_REM_VAL_RE = re.compile(r"^(\d+(?:\.\d+)?)\s*rem$", re.IGNORECASE)
_MOBILE_VP_RE = re.compile(r"""data-viewport\s*=\s*["']?390["']?""", re.IGNORECASE)
_RAIL_SEL_RE = re.compile(r"\.(?:nav-)?rail\b", re.IGNORECASE)


class _Reporter(Protocol):
    def add(self, line: int, col: int, rule: str, message: str) -> None: ...


def _has_scroll_props(doc: Doc) -> tuple[bool, bool]:
    has_overflow = False
    has_overscroll = False
    decls = [d for r in doc.rules if "[data-scroll-region" in r.selector for d in r.decls]
    for decl in decls:
        val = decl.value.lower()
        if (decl.prop == "overflow-y" and ("auto" in val or "scroll" in val)) or (
            decl.prop == "overflow" and "auto" in val
        ):
            has_overflow = True
        if decl.prop in ("overscroll-behavior", "overscroll-behavior-y") and "contain" in val:
            has_overscroll = True
    return has_overflow, has_overscroll


def _check_lay001(doc: Doc, html_doc: HtmlDoc, rep: _Reporter) -> None:
    primary = [el for el in html_doc.elements if el.attrs.get("data-scroll-region") == "primary"]
    if not primary:
        return
    has_overflow, has_overscroll = _has_scroll_props(doc)
    if not (has_overflow and has_overscroll):
        rep.add(
            primary[0].line,
            primary[0].col,
            "LAY001",
            "[data-scroll-region='primary'] needs overflow-y: auto/scroll "
            "and overscroll-behavior: contain",
        )


def _check_lay002(html_doc: HtmlDoc, rep: _Reporter) -> None:
    for el in html_doc.elements:
        if "data-scroll-region" not in el.attrs:
            continue
        if any("data-scroll-region" in pa for pa in el.parent_attrs):
            rep.add(
                el.line,
                el.col,
                "LAY002",
                "nested [data-scroll-region] inside another [data-scroll-region]",
            )


def _check_lay003(doc: Doc, html_doc: HtmlDoc, rep: _Reporter) -> None:
    has_primary = any(el.attrs.get("data-scroll-region") == "primary" for el in html_doc.elements)
    if not has_primary:
        return
    for rule in doc.rules:
        if not _HTML_BODY_SEL_RE.search(rule.selector):
            continue
        for decl in rule.decls:
            if decl.prop not in ("height", "min-height"):
                continue
            m = _VH_RE.search(decl.value)
            if m and float(m.group(1)) > 125.0:
                rep.add(
                    decl.line,
                    decl.col,
                    "LAY003",
                    f"{rule.selector} {decl.prop}: {decl.value} exceeds 125vh/dvh",
                )


def _check_lay004_rule(rule: Rule, rep: _Reporter) -> None:
    for decl in rule.decls:
        if decl.prop in ("width", "min-width"):
            m = _PX_VAL_RE.match(decl.value.strip())
            if m and float(m.group(1)) > 358.0:
                msg = f"{rule.selector} {decl.prop}: {decl.value} exceeds 358px in 390px mode"
                rep.add(decl.line, decl.col, "LAY004", msg)
    if _RAIL_SEL_RE.search(rule.selector):
        props = {d.prop: d.value.lower() for d in rule.decls}
        if (
            props.get("display") == "flex"
            and "row" in props.get("flex-direction", "")
            and "wrap" not in props.get("flex-wrap", "")
        ):
            msg = f"{rule.selector} single-row flex rail without flex-wrap or CSS Grid"
            rep.add(rule.line, 1, "LAY004", msg)


def _check_lay004(doc: Doc, rep: _Reporter) -> None:
    for rule in doc.rules:
        if _MOBILE_VP_RE.search(rule.selector):
            _check_lay004_rule(rule, rep)


def _is_bounded_max_width(val: str) -> bool:
    v = val.strip()
    if m := _PX_VAL_RE.match(v):
        return float(m.group(1)) <= 1680.0
    if m := _REM_VAL_RE.match(v):
        return float(m.group(1)) <= 105.0
    return False


def _check_lay005(doc: Doc, html_doc: HtmlDoc, rep: _Reporter) -> None:
    has_primary = any(el.attrs.get("data-scroll-region") == "primary" for el in html_doc.elements)
    if not has_primary:
        return
    for rule in doc.rules:
        if _MOBILE_VP_RE.search(rule.selector) or 'data-viewport="1024"' in rule.selector:
            continue
        for decl in rule.decls:
            if decl.prop == "max-width" and _is_bounded_max_width(decl.value):
                return
    rep.add(
        1,
        1,
        "LAY005",
        "[data-scroll-region='primary'] document lacks bounded max-width (<= 1680px / 105rem)",
    )


def check_layout(
    doc: Doc, html_doc: HtmlDoc, full_doc: bool, rep: _Reporter, is_astro_layout: bool = False
) -> None:
    """Run LAY001-LAY005 layout checks."""
    if full_doc:
        if not is_astro_layout:
            _check_lay001(doc, html_doc, rep)
        _check_lay003(doc, html_doc, rep)
        if not is_astro_layout:
            _check_lay005(doc, html_doc, rep)
    _check_lay002(html_doc, rep)
    _check_lay004(doc, rep)
