"""Dist, SEO, A11Y, Security, Slop, Proof, Link, and Asset budget rules for web-lint."""

from __future__ import annotations

import re
from pathlib import Path

from web_lint.config import LintConfig
from web_lint.html_scan import HtmlDoc, HtmlElement
from web_lint.rules_dist_page import (
    Reporter,
    check_a11y,
    check_sec,
    check_seo,
    check_slp_prf,
    dist_root,
)

_RASTER_EXTS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif", ".avif"})


def _resolve_local(path: Path, droot: Path | None, ref: str) -> Path | None:
    clean = ref.split("?", 1)[0].split("#", 1)[0]
    if not clean or clean.startswith(("http://", "https://", "mailto:", "data:", "//")):
        return None
    if clean.startswith("/"):
        return (droot / clean.lstrip("/")) if droot is not None else None
    return path.parent / clean


def _check_link_el(
    el: HtmlElement,
    html_doc: HtmlDoc,
    is_dist: bool,
    droot: Path | None,
    rep: Reporter,
) -> None:
    href = el.attrs.get("href", "")
    if href.startswith("#") and len(href) > 1 and href[1:] not in html_doc.ids:
        rep.add(el.line, el.col, "LNK001", f'in-page link "{href}" target id not found')
    elif is_dist and href.startswith("/") and droot is not None:
        target = droot / href.lstrip("/").split("?", 1)[0].split("#", 1)[0]
        if not target.exists() and not (target / "index.html").is_file():
            rep.add(el.line, el.col, "LNK001", f'dist link "{href}" does not resolve')


def _check_asset_budget(
    path: Path,
    droot: Path | None,
    el: HtmlElement,
    cfg: LintConfig,
    rep: Reporter,
) -> None:
    if el.tag == "script" and "src" in el.attrs:
        target = _resolve_local(path, droot, el.attrs["src"])
        if target and target.is_file() and target.stat().st_size > cfg.max_js_bytes:
            rep.add(
                el.line,
                el.col,
                "AST001",
                f"JS asset {target.name} exceeds {cfg.max_js_bytes} bytes",
            )
    elif (
        el.tag == "link" and el.attrs.get("rel", "").lower() == "stylesheet" and "href" in el.attrs
    ):
        target = _resolve_local(path, droot, el.attrs["href"])
        if target and target.is_file() and target.stat().st_size > cfg.max_css_bytes:
            rep.add(
                el.line,
                el.col,
                "AST002",
                f"CSS asset {target.name} exceeds {cfg.max_css_bytes} bytes",
            )
    elif el.tag == "img" and "src" in el.attrs:
        target = _resolve_local(path, droot, el.attrs["src"])
        if (
            target
            and target.is_file()
            and target.suffix.lower() in _RASTER_EXTS
            and target.stat().st_size > cfg.max_image_bytes
        ):
            rep.add(
                el.line,
                el.col,
                "AST003",
                f"image {target.name} exceeds {cfg.max_image_bytes} bytes",
            )


def _check_lnk_ast(
    path: Path,
    html_doc: HtmlDoc,
    is_dist: bool,
    cfg: LintConfig,
    rep: Reporter,
) -> None:
    droot = dist_root(path)
    for el in html_doc.elements:
        if el.tag == "a":
            _check_link_el(el, html_doc, is_dist, droot, rep)
        if is_dist:
            _check_asset_budget(path, droot, el, cfg, rep)


_BARE_URL_RE = re.compile(r"(?:https?://[^\s<>]+|github\.com/[\w.-]+(?:/[\w.-]+)*)")

_URL_OVERRIDE_RE = re.compile(
    r"color\s*:\s*(?:var\(--ink\)|#fff(?:fff)?|white|rgb\(\s*255\s*,\s*255\s*,\s*255\s*\))",
    re.IGNORECASE,
)


def _check_lnk002(html_doc: HtmlDoc, rep: Reporter) -> None:
    skip_tags = frozenset({"a", "code", "pre", "script", "style", "head", "html"})
    for el in html_doc.elements:
        if el.tag == "a":
            cls = el.attrs.get("class", "").split()
            is_url_link = "url-link" in cls or bool(_BARE_URL_RE.search(el.text))
            if is_url_link and _URL_OVERRIDE_RE.search(el.attrs.get("style", "")):
                rep.add(el.line, 1, "LNK002", "URL link overrides color to neutral --ink/white")
            continue
        if el.tag in skip_tags or any(pt in skip_tags for pt in el.parent_tags):
            continue
        if el.text and _BARE_URL_RE.search(el.text):
            rep.add(
                el.line,
                1,
                "LNK002",
                "Bare unlinked URL in visible text; wrap in <a class='url-link'>",
            )


def check_dist_audit(
    path: Path,
    html_doc: HtmlDoc,
    full_doc: bool,
    is_dist: bool,
    cfg: LintConfig,
    rep: Reporter,
    is_astro_layout: bool = False,
) -> None:
    """Run SEO, A11Y, SEC, SLP, PRF, LNK, and AST checks."""
    check_seo(path, html_doc, full_doc, is_dist, cfg, rep)
    check_a11y(html_doc, full_doc, rep, is_astro_layout=is_astro_layout)
    check_sec(path, html_doc, is_dist, cfg, rep)
    check_slp_prf(html_doc, rep)
    _check_lnk_ast(path, html_doc, is_dist, cfg, rep)
    _check_lnk002(html_doc, rep)
