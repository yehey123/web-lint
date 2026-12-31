"""Typography and user-flow rules (TYP001-TYP006, FLW001-FLW006) for web-lint."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Protocol

from web_lint.config import LintConfig
from web_lint.css import Decl, Doc
from web_lint.html_scan import HtmlDoc, HtmlElement

_CH_RE = re.compile(r"^([+-]?(?:\d+\.?\d*|\.\d+))ch$", re.IGNORECASE)
_PX_RE = re.compile(r"^([+-]?(?:\d+\.?\d*|\.\d+))px$", re.IGNORECASE)
_NUM_RE = re.compile(r"^[+-]?(?:\d+\.?\d*|\.\d+)$")
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}(?:T.*)?$")
_PROSE_SEL_RE = re.compile(r"(?:\.prose\b|\barticle\b|\bbody\b)", re.IGNORECASE)
_DARK_SEL_RE = re.compile(r"\[data-(?:mode|theme)=([\"'])dark\1\]", re.IGNORECASE)
_HEADING_SEL_RE = re.compile(r"^(h[1-3])$", re.IGNORECASE)


class _Reporter(Protocol):
    def add(self, line: int, col: int, rule: str, message: str) -> None: ...


def _check_typ_body_size(sel: str, sel_lower: str, decl: Decl, rep: _Reporter) -> None:
    if sel_lower == "body" or ".prose" in sel_lower or sel_lower == "article":
        m = _PX_RE.match(decl.value.strip())
        min_px = 16.0 if (".prose" in sel_lower or sel_lower == "article") else 14.0
        if m and float(m.group(1)) < min_px:
            rep.add(decl.line, decl.col, "TYP002", f"{sel} font-size {decl.value} < {min_px:g}px")


def _check_typ_prose(sel: str, sel_lower: str, decl: Decl, rep: _Reporter) -> None:
    if decl.prop == "max-width" and _PROSE_SEL_RE.search(sel_lower):
        m = _CH_RE.match(decl.value.strip())
        if m and not (45.0 <= float(m.group(1)) <= 75.0):
            rep.add(
                decl.line, decl.col, "TYP001", f"prose max-width {decl.value} must be 45ch..75ch"
            )
    if decl.prop == "font-size":
        _check_typ_body_size(sel, sel_lower, decl, rep)
    if decl.prop == "line-height" and sel_lower == "body" and _NUM_RE.match(decl.value.strip()):
        lh = float(decl.value.strip())
        if not (1.4 <= lh <= 1.85):
            rep.add(decl.line, decl.col, "TYP002", f"body line-height {lh} must be 1.4..1.85")


def _check_typ_decl(
    sel: str,
    sel_lower: str,
    decl: Decl,
    headings: dict[str, tuple[float, int, int]],
    rep: _Reporter,
) -> None:
    _check_typ_prose(sel, sel_lower, decl, rep)
    h_match = _HEADING_SEL_RE.fullmatch(sel_lower)
    if decl.prop == "font-size" and h_match:
        m = _PX_RE.match(decl.value.strip())
        if m:
            headings[h_match.group(1)] = (float(m.group(1)), decl.line, decl.col)
    if (
        decl.prop == "font-weight"
        and _DARK_SEL_RE.search(sel)
        and _NUM_RE.match(decl.value.strip())
        and float(decl.value.strip()) < 400.0
    ):
        rep.add(decl.line, decl.col, "TYP005", f"dark-mode font-weight {decl.value} must be >= 400")


def _check_typ_css(doc: Doc, rep: _Reporter) -> None:
    headings: dict[str, tuple[float, int, int]] = {}
    for rule in doc.rules:
        sel = rule.selector.strip()
        sel_lower = sel.lower()
        for decl in rule.decls:
            _check_typ_decl(sel, sel_lower, decl, headings, rep)
    h1, h2, h3 = headings.get("h1"), headings.get("h2"), headings.get("h3")
    if h1 and h2 and h1[0] < h2[0]:
        rep.add(h2[1], h2[2], "TYP003", f"h2 ({h2[0]:g}px) must not exceed h1 ({h1[0]:g}px)")
    if h2 and h3 and h2[0] < h3[0]:
        rep.add(h3[1], h3[2], "TYP003", f"h3 ({h3[0]:g}px) must not exceed h2 ({h2[0]:g}px)")


def _check_typ_el(el: HtmlElement, rep: _Reporter) -> None:
    if el.tag in ("h1", "h2", "h3") or el.attrs.get("data-cta") == "primary":
        txt = el.text.strip()
        if txt.endswith(".") and not txt.endswith("..."):
            rep.add(el.line, el.col, "TYP004", f"<{el.tag}> text must not end with a period")
    if el.tag == "time":
        val = (el.attrs.get("datetime") or el.text).strip()
        if not _ISO_DATE_RE.match(val):
            rep.add(el.line, el.col, "TYP004", "<time> must use ISO YYYY-MM-DD")


def _check_typ_html(
    path: Path,
    html_doc: HtmlDoc,
    is_dist: bool,
    rep: _Reporter,
) -> None:
    if is_dist or path.suffix.lower() == ".astro":
        lower = html_doc.raw_text.lower()
        if "fonts.googleapis.com" in lower or "fonts.gstatic.com" in lower:
            rep.add(1, 1, "TYP006", "external Google Fonts disallowed in dist/.astro")
    for el in html_doc.elements:
        _check_typ_el(el, rep)


def _item_priority(el: HtmlElement, cfg: LintConfig) -> int | None:
    raw = el.attrs.get("data-priority")
    if raw is not None:
        try:
            return int(raw)
        except ValueError:
            return None
    label = el.text.strip() or el.attrs.get("aria-label", "").strip()
    return cfg.nav_priority.get(label)


def _check_flw_el(
    el: HtmlElement,
    has_cta: bool,
    ids: frozenset[str],
    rep: _Reporter,
) -> None:
    is_panel = (
        "data-panel" in el.attrs or "data-view" in el.attrs or el.attrs.get("role") == "tabpanel"
    )
    if (
        is_panel
        and not has_cta
        and "a" not in el.children_tags
        and "button" not in el.children_tags
    ):
        rep.add(el.line, el.col, "FLW002", "panel/view needs shell CTA or local action control")
    nxt = el.attrs.get("data-flow-next", "")
    if nxt.startswith("#") and nxt[1:] not in ids:
        rep.add(el.line, el.col, "FLW003", f'data-flow-next="{nxt}" target id not found')
    if el.tag == "a" and el.attrs.get("data-cta") == "primary":
        href = el.attrs.get("href", "")
        if href.lower().startswith("mailto:") and "subject=" not in href.lower():
            rep.add(el.line, el.col, "FLW004", "primary mailto CTA must include subject=")
    if (
        el.tag == "script"
        and "giscus.app/client.js" in el.attrs.get("src", "")
        and "async" not in el.attrs
        and el.attrs.get("data-loading") != "lazy"
        and el.attrs.get("loading") != "lazy"
    ):
        rep.add(el.line, el.col, "FLW005", "giscus script must use async or lazy loading")


def _check_nav_priority(
    html_doc: HtmlDoc,
    primary_nav: HtmlElement,
    ctas: list[HtmlElement],
    cfg: LintConfig,
    rep: _Reporter,
) -> None:
    nav_items = [
        el
        for el in html_doc.elements
        if el.tag in ("a", "button") and any(pa is primary_nav.attrs for pa in el.parent_attrs)
    ]
    prev_prio: int | None = None
    min_nav_prio: int | None = None
    for it in nav_items:
        p = _item_priority(it, cfg)
        if p is None:
            continue
        if min_nav_prio is None or p < min_nav_prio:
            min_nav_prio = p
        if prev_prio is not None and p < prev_prio:
            rep.add(it.line, it.col, "FLW006", "nav item data-priority is out of order")
        prev_prio = p
    if ctas and min_nav_prio is not None:
        cta_prio = _item_priority(ctas[0], cfg)
        if cta_prio is not None and cta_prio > min_nav_prio:
            rep.add(
                ctas[0].line,
                ctas[0].col,
                "FLW006",
                "[data-cta='primary'] priority must not be lower than nav tabs",
            )


def _has_profile_links(html_doc: HtmlDoc) -> bool:
    return any(
        el.tag == "a"
        and any(
            tok in el.attrs.get("href", "").lower()
            for tok in ("github.com", "linkedin.com", "mailto:")
        )
        for el in html_doc.elements
    )


def _check_flw(
    html_doc: HtmlDoc,
    full_doc: bool,
    cfg: LintConfig,
    rep: _Reporter,
    is_astro_layout: bool = False,
) -> None:
    has_main = any(el.tag == "main" for el in html_doc.elements)
    navs = [el for el in html_doc.elements if el.tag == "nav"]
    ctas = [el for el in html_doc.elements if el.attrs.get("data-cta") == "primary"]
    has_cta = bool(ctas)
    has_profile = _has_profile_links(html_doc)
    if (
        full_doc
        and not is_astro_layout
        and has_main
        and navs
        and not has_cta
        and (cfg.require_primary_cta or not has_profile)
    ):
        rep.add(
            navs[0].line,
            navs[0].col,
            "FLW001",
            'doc with <main> and <nav> needs [data-cta="primary"]',
        )
    has_shell_action = has_cta or (bool(navs) and has_profile)
    for el in html_doc.elements:
        _check_flw_el(el, has_shell_action, html_doc.ids, rep)
    if navs:
        _check_nav_priority(html_doc, navs[0], ctas, cfg, rep)


def check_type_flow(
    path: Path,
    doc: Doc,
    html_doc: HtmlDoc | None,
    full_doc: bool,
    is_dist: bool,
    cfg: LintConfig,
    rep: _Reporter,
) -> None:
    """Run TYP001-TYP006 and FLW001-FLW006 checks."""
    _check_typ_css(doc, rep)
    if html_doc is not None:
        _check_typ_html(path, html_doc, is_dist, rep)
        is_astro_layout = path.suffix.lower() == ".astro" and any(
            el.tag == "slot" for el in html_doc.elements
        )
        _check_flw(html_doc, full_doc, cfg, rep, is_astro_layout=is_astro_layout)
