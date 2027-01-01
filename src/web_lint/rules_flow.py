"""Content flow checks for web-lint: nav priority and profile links."""

from __future__ import annotations

from typing import Protocol

from web_lint.config import LintConfig
from web_lint.html_scan import HtmlDoc, HtmlElement


class Reporter(Protocol):
    def add(self, line: int, col: int, rule: str, message: str) -> None: ...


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
    rep: Reporter,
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
    rep: Reporter,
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


def check_flw(
    html_doc: HtmlDoc,
    full_doc: bool,
    cfg: LintConfig,
    rep: Reporter,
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
