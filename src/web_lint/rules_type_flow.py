"""Typography and user-flow rules (TYP001-TYP006, FLW001-FLW006) for web-lint."""

from __future__ import annotations

import re
from pathlib import Path

from web_lint.config import LintConfig
from web_lint.css_model import Decl, Doc
from web_lint.html_scan import HtmlDoc, HtmlElement
from web_lint.rules_flow import Reporter, check_flw

_CH_RE = re.compile(r"^([+-]?(?:\d+\.?\d*|\.\d+))ch$", re.IGNORECASE)

_PX_RE = re.compile(r"^([+-]?(?:\d+\.?\d*|\.\d+))px$", re.IGNORECASE)

_NUM_RE = re.compile(r"^[+-]?(?:\d+\.?\d*|\.\d+)$")

_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}(?:T.*)?$")

_PROSE_SEL_RE = re.compile(r"(?:\.prose\b|\barticle\b|\bbody\b)", re.IGNORECASE)

_DARK_SEL_RE = re.compile(r"\[data-(?:mode|theme)=([\"'])dark\1\]", re.IGNORECASE)

_HEADING_SEL_RE = re.compile(r"^(h[1-3])$", re.IGNORECASE)


def _check_typ_body_size(sel: str, sel_lower: str, decl: Decl, rep: Reporter) -> None:
    if sel_lower == "body" or ".prose" in sel_lower or sel_lower == "article":
        m = _PX_RE.match(decl.value.strip())
        min_px = 16.0 if (".prose" in sel_lower or sel_lower == "article") else 14.0
        if m and float(m.group(1)) < min_px:
            rep.add(decl.line, decl.col, "TYP002", f"{sel} font-size {decl.value} < {min_px:g}px")


def _check_typ_prose(sel: str, sel_lower: str, decl: Decl, rep: Reporter) -> None:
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
    rep: Reporter,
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


def _check_typ_css(doc: Doc, rep: Reporter) -> None:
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


def _check_typ_el(el: HtmlElement, rep: Reporter) -> None:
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
    rep: Reporter,
) -> None:
    if is_dist or path.suffix.lower() == ".astro":
        lower = html_doc.raw_text.lower()
        if "fonts.googleapis.com" in lower or "fonts.gstatic.com" in lower:
            rep.add(1, 1, "TYP006", "external Google Fonts disallowed in dist/.astro")
    for el in html_doc.elements:
        _check_typ_el(el, rep)


def check_type_flow(
    path: Path,
    doc: Doc,
    html_doc: HtmlDoc | None,
    full_doc: bool,
    is_dist: bool,
    cfg: LintConfig,
    rep: Reporter,
) -> None:
    """Run TYP001-TYP006 and FLW001-FLW006 checks."""
    _check_typ_css(doc, rep)
    if html_doc is not None:
        _check_typ_html(path, html_doc, is_dist, rep)
        is_astro_layout = path.suffix.lower() == ".astro" and any(
            el.tag == "slot" for el in html_doc.elements
        )
        check_flw(html_doc, full_doc, cfg, rep, is_astro_layout=is_astro_layout)
