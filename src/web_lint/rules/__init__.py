"""Lint rules for web-lint: colour tokens, CTA styling, and the spacing scale."""

from __future__ import annotations

from pathlib import Path

from web_lint.config import is_dist_path, is_full_doc, load_config
from web_lint.css import load
from web_lint.html_scan import parse_html
from web_lint.models import Finding
from web_lint.rules.contrast import (
    check_clr005,
    check_clr009,
    check_clr010,
    check_clr011,
    check_clr012,
)
from web_lint.rules.cta import check_cta001, check_cta002, check_cta003
from web_lint.rules.model import Report, scan
from web_lint.rules.spacing import (
    check_spc001,
    check_spc002,
    check_spc003,
    check_spc004,
    check_spc005,
)
from web_lint.rules.suppressions import parse_suppressions
from web_lint.rules_color_ext import check_color_ext
from web_lint.rules_dist_audit import check_dist_audit
from web_lint.rules_icons_nav import check_icons_nav
from web_lint.rules_layout import check_layout
from web_lint.rules_type_flow import check_type_flow

__all__ = ["check_file"]


def check_file(path: Path) -> list[Finding]:
    """Return lint findings for *path*, sorted by line, col, and rule."""
    doc = load(path)
    model = scan(doc)
    rep = Report(str(path))
    check_clr005(model, rep)
    check_clr009(model, rep)
    check_clr010(model, rep)
    check_clr011(model, rep)
    check_clr012(doc, model, rep)
    check_cta001(model, rep)
    check_cta002(doc, rep)
    check_cta003(doc, rep)
    check_spc001(doc, model.root, rep)
    check_spc002(model, rep)
    check_spc003(doc, model.root, rep)
    check_spc004(doc, model.root, rep)
    check_spc005(doc, model.root, rep)
    check_color_ext(doc, model, rep)
    cfg = load_config(path)
    is_dist = is_dist_path(path, cfg)
    html_doc = None
    full_doc = False
    is_astro = path.suffix.lower() == ".astro"
    is_astro_layout = False
    if doc.is_html:
        raw_text = path.read_text(encoding="utf-8", errors="ignore")
        if is_astro:
            from web_lint.css import _blank_astro_frontmatter

            raw_text = _blank_astro_frontmatter(raw_text)
            is_astro_layout = "<slot" in raw_text
        full_doc = is_full_doc(raw_text)
        html_doc = parse_html(raw_text)
        check_layout(doc, html_doc, full_doc, rep, is_astro_layout=is_astro_layout)
        check_icons_nav(doc, html_doc, full_doc, rep, is_astro=is_astro)
        check_dist_audit(
            path, html_doc, full_doc, is_dist, cfg, rep, is_astro_layout=is_astro_layout
        )
    check_type_flow(path, doc, html_doc, full_doc, is_dist, cfg, rep)
    suppressed = parse_suppressions(path, rep)
    filtered = [
        f
        for f in rep.findings
        if f.rule == "SUPP001" or f.rule.upper() not in suppressed.get(f.line, set())
    ]
    return sorted(filtered, key=lambda f: (f.line, f.col, f.rule))
