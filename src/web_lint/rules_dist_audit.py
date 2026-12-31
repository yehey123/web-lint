"""Dist, SEO, A11Y, Security, Slop, Proof, Link, and Asset budget rules for web-lint."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Protocol

from web_lint.config import LintConfig
from web_lint.html_scan import HtmlDoc, HtmlElement

_CV_BANS = (
    "Samsung",
    "UP Manila",
    "UP Diliman",
    "University of the Philippines",
    "50s -> 650ms",
    "91.6%",
)
_SLOP_PHRASES = (
    "passionate full-stack",
    "crafting seamless",
    "digital experiences",
    "turning coffee into code",
    "10x engineer",
)
_PLACEHOLDER_PEOPLE = ("john doe", "jane doe", "acme corp")
_PHONE_RE = re.compile(r"(?:\+63\s*9\d{2}|\b09\d{2}[-.\s]\d{3}[-.\s]\d{4}\b)")
_EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")
_TODO_RE = re.compile(r"(?:\bTODO:|\bTBD\b)")
_RASTER_EXTS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif", ".avif"})


class _Reporter(Protocol):
    def add(self, line: int, col: int, rule: str, message: str) -> None: ...


def _dist_root(path: Path) -> Path | None:
    if "dist" not in path.parts:
        return None
    return Path(*path.parts[: path.parts.index("dist") + 1])


def _check_seo_meta(html_doc: HtmlDoc, rep: _Reporter) -> None:
    metas = [el for el in html_doc.elements if el.tag == "meta"]
    links = [el for el in html_doc.elements if el.tag == "link"]
    has_desc = any(
        m.attrs.get("name", "").lower() == "description" and m.attrs.get("content", "").strip()
        for m in metas
    )
    if not has_desc:
        rep.add(1, 1, "SEO002", 'dist HTML must include <meta name="description">')
    has_canon = any(
        lk.attrs.get("rel", "").lower() == "canonical" and lk.attrs.get("href", "").strip()
        for lk in links
    )
    if not has_canon:
        rep.add(1, 1, "SEO003", 'dist HTML must include <link rel="canonical">')
    props = {m.attrs.get("property", "").lower(): m.attrs.get("content", "").strip() for m in metas}
    if not (props.get("og:title") and props.get("og:description")):
        rep.add(1, 1, "SEO004", "dist HTML must include og:title and og:description")


def _check_seo_el(el: HtmlElement, cfg: LintConfig, rep: _Reporter) -> None:
    if el.tag == "script" and el.attrs.get("type", "").lower() == "application/ld+json":
        try:
            json.loads(el.text)
        except json.JSONDecodeError:
            rep.add(
                el.line, el.col, "SEO006", "invalid JSON-LD in <script type='application/ld+json'>"
            )
    if (
        not cfg.allow_noindex
        and el.tag == "meta"
        and el.attrs.get("name", "").lower() == "robots"
        and "noindex" in el.attrs.get("content", "").lower()
    ):
        rep.add(el.line, el.col, "SEO006", "noindex meta disallowed unless allow_noindex = true")


def _check_seo(
    path: Path,
    html_doc: HtmlDoc,
    full_doc: bool,
    is_dist: bool,
    cfg: LintConfig,
    rep: _Reporter,
) -> None:
    if not full_doc:
        return
    titles = [el for el in html_doc.elements if el.tag == "title"]
    if not titles or not titles[0].text.strip():
        rep.add(1, 1, "SEO001", "full document must have a non-empty <title>")
    if not is_dist:
        return
    _check_seo_meta(html_doc, rep)
    droot = _dist_root(path)
    if droot is not None and path.name == "index.html":
        has_robots = (droot / "robots.txt").is_file()
        has_sitemap = (droot / "sitemap.xml").is_file() or (droot / "sitemap-index.xml").is_file()
        if not (has_robots and has_sitemap):
            rep.add(1, 1, "SEO005", "dist root must contain robots.txt and sitemap")
    for el in html_doc.elements:
        _check_seo_el(el, cfg, rep)


def _check_a11y_doc(html_doc: HtmlDoc, rep: _Reporter, is_astro_layout: bool = False) -> None:
    html_els = [el for el in html_doc.elements if el.tag == "html"]
    if not html_els or not html_els[0].attrs.get("lang", "").strip():
        rep.add(1, 1, "A11Y001", '<html lang="..."> is required')
    if not any(el.tag == "main" for el in html_doc.elements):
        rep.add(1, 1, "A11Y004", "<main> landmark is required")
    if not is_astro_layout and not any(el.tag == "h1" for el in html_doc.elements):
        rep.add(1, 1, "A11Y002", "<h1> is required in full document")
    prev_level = 0
    for el in html_doc.elements:
        if el.tag in ("h1", "h2", "h3", "h4", "h5", "h6") and "main" in el.parent_tags:
            lvl = int(el.tag[1])
            if prev_level and lvl > prev_level + 1:
                rep.add(el.line, el.col, "A11Y002", f"skipped heading h{prev_level} -> {el.tag}")
            prev_level = lvl


def _check_a11y(
    html_doc: HtmlDoc, full_doc: bool, rep: _Reporter, is_astro_layout: bool = False
) -> None:
    if full_doc:
        _check_a11y_doc(html_doc, rep, is_astro_layout=is_astro_layout)
    for el in html_doc.elements:
        if el.tag == "img" and "alt" not in el.attrs:
            rep.add(el.line, el.col, "A11Y003", "<img> must have an alt attribute")
        if el.tag in ("a", "button"):
            has_label = any(k in el.attrs for k in ("aria-label", "aria-labelledby", "title"))
            if not el.text.strip() and not has_label:
                rep.add(
                    el.line, el.col, "A11Y005", f"<{el.tag}> must have accessible text or label"
                )


def _check_sec_links(html_doc: HtmlDoc, rep: _Reporter) -> None:
    for el in html_doc.elements:
        if el.tag != "a":
            continue
        if el.attrs.get("href", "").lower().startswith("tel:"):
            rep.add(el.line, el.col, "SEC002", "tel: links are disallowed")
        if el.attrs.get("target") == "_blank" and "noopener" not in el.attrs.get("rel", "").split():
            rep.add(el.line, el.col, "SEC003", '<a target="_blank"> must include rel="noopener"')


_JOB_GRADE_RE = re.compile(r"\bEngineer\s+(?:I|II|III|IV|V)\b")


def _check_sec(
    path: Path,
    html_doc: HtmlDoc,
    is_dist: bool,
    cfg: LintConfig,
    rep: _Reporter,
) -> None:
    main_els = [el for el in html_doc.elements if el.tag == "main"]
    scope_text = html_doc.raw_text if is_dist else "\n".join(m.text for m in main_els)
    for phrase in (*_CV_BANS, *cfg.forbidden_phrases):
        if phrase and phrase in scope_text:
            rep.add(1, 1, "SEC001", f'forbidden CV/disclosure phrase "{phrase}"')
    if m := _JOB_GRADE_RE.search(scope_text):
        rep.add(1, 1, "SEC001", f'forbidden CV job-grade "{m.group(0)}"')
    if _PHONE_RE.search(html_doc.raw_text):
        rep.add(1, 1, "SEC002", "phone number pattern disallowed in HTML")
    _check_sec_links(html_doc, rep)
    droot = _dist_root(path)
    if is_dist and droot is not None and path.name == "index.html":
        hf = droot / "_headers"
        if hf.is_file() and "Content-Security-Policy" not in hf.read_text(
            encoding="utf-8", errors="ignore"
        ):
            rep.add(1, 1, "SEC003", "dist/_headers must include Content-Security-Policy")


def _check_slp_el(el: HtmlElement, rep: _Reporter) -> None:
    if el.tag == "progress" or el.has_class("skill-bar"):
        rep.add(el.line, el.col, "SLP102", "skill-bar / <progress> meter disallowed")
    if el.tag in ("h1", "h2", "h3", "h4", "h5", "h6") and _EMOJI_RE.search(el.text):
        rep.add(el.line, el.col, "SLP103", f"Unicode emoji disallowed in <{el.tag}>")
    skip = el.tag in ("code", "pre", "script", "style") or bool(
        {"code", "pre", "script", "style"} & set(el.parent_tags)
    )
    if not skip and ("lorem ipsum" in el.text.lower() or _TODO_RE.search(el.text)):
        rep.add(el.line, el.col, "SLP104", "Lorem ipsum / TODO: / TBD disallowed")
    if (
        (el.has_class("project-card") or "data-project-card" in el.attrs)
        and "a" not in el.children_tags
        and "data-demo" not in el.attrs
    ):
        rep.add(el.line, el.col, "PRF001", "project card must contain <a> or data-demo")


def _check_slp_prf(html_doc: HtmlDoc, rep: _Reporter) -> None:
    lower_raw = html_doc.raw_text.lower()
    for phrase in _SLOP_PHRASES:
        if phrase in lower_raw:
            rep.add(1, 1, "SLP101", f'cliche phrase "{phrase}" disallowed')
    for person in _PLACEHOLDER_PEOPLE:
        if person in lower_raw:
            rep.add(1, 1, "SLP105", f'placeholder social proof "{person}" disallowed')
    for el in html_doc.elements:
        _check_slp_el(el, rep)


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
    rep: _Reporter,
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
    rep: _Reporter,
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
    rep: _Reporter,
) -> None:
    droot = _dist_root(path)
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


def _check_lnk002(html_doc: HtmlDoc, rep: _Reporter) -> None:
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
    rep: _Reporter,
    is_astro_layout: bool = False,
) -> None:
    """Run SEO, A11Y, SEC, SLP, PRF, LNK, and AST checks."""
    _check_seo(path, html_doc, full_doc, is_dist, cfg, rep)
    _check_a11y(html_doc, full_doc, rep, is_astro_layout=is_astro_layout)
    _check_sec(path, html_doc, is_dist, cfg, rep)
    _check_slp_prf(html_doc, rep)
    _check_lnk_ast(path, html_doc, is_dist, cfg, rep)
    _check_lnk002(html_doc, rep)
