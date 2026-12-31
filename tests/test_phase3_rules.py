"""Unit tests for Phase 3 rule families and web-lint.toml config."""

from __future__ import annotations

from pathlib import Path

from web_lint.rules import check_file


def _rules(tmp_path: Path, html: str, rel: str = "index.html") -> set[str]:
    p = tmp_path / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(html, encoding="utf-8")
    return {f.rule for f in check_file(p)}


def _doc(body: str, css: str = "", head: str = "") -> str:
    return (
        f'<!DOCTYPE html>\n<html lang="en">\n<head><title>T</title>{head}'
        f"<style>{css}</style></head>\n<body><main><h1>H</h1>{body}</main></body>\n</html>\n"
    )


def test_color_ext_rules(tmp_path: Path) -> None:
    css = (
        ':root[data-mode="dark"] { color-scheme: dark; --bg: #303030; --surface: #181818; '
        "--ink: #f5f5f5; --primary: #2b5fb8; --cta-bg: #2558b0; --a: #ff0000; --b: #00ff00; "
        "--c: #0000ff; --d: #ff00ff; --e: #00ffff; --f: #ffff00; --g: #ff8800; }\n"
        ".box { color: #ff0000; }\n"
    )
    rules = _rules(tmp_path, _doc("", css=css))
    assert {"CLR001", "CLR002", "CLR003", "CLR006", "CLR007", "CLR008"} <= rules


def test_layout_rules(tmp_path: Path) -> None:
    css = "body { min-height: 140vh; }\n"
    body = '<div data-scroll-region="primary"><div data-scroll-region="inner"></div></div>'
    rules = _rules(tmp_path, _doc(body, css=css))
    assert {"LAY001", "LAY002", "LAY003"} <= rules


def test_icons_nav_rules(tmp_path: Path) -> None:
    css = '[data-cta="primary"] { height: 32px; }\n'
    body = (
        '<button id="rail-toggle">x</button>'
        '<nav><a href="#view1">🚀</a></nav>'
        '<button><svg viewBox="0 0 16 16" fill="none" stroke="red" stroke-width="2"></svg></button>'
    )
    rules = _rules(tmp_path, _doc(body, css=css))
    assert {
        "ICO001",
        "ICO002",
        "ICO003",
        "ICO004",
        "ICO006",
        "NAV001",
        "NAV002",
        "NAV003",
        "NAV004",
    } <= rules


def test_type_flow_rules(tmp_path: Path) -> None:
    css = (
        "body { font-size: 12px; line-height: 1.2; max-width: 90ch; }\n"
        "h1 { font-size: 18px; } h2 { font-size: 24px; }\n"
        '[data-mode="dark"] { font-weight: 300; }\n'
    )
    body = (
        "<h2>Bad heading.</h2>"
        '<time datetime="2026/01/01">Jan 1</time>'
        '<nav><a href="#a" data-priority="2">A</a><a href="#b" data-priority="1">B</a></nav>'
        '<div data-panel="1"></div>'
        '<a data-cta="primary" data-priority="5" href="mailto:a@b.com">Email</a>'
        '<div data-flow-next="#missing"></div>'
        '<script src="https://giscus.app/client.js"></script>'
    )
    head = '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter">'
    rules = _rules(tmp_path, _doc(body, css=css, head=head), rel="dist/index.html")
    assert {
        "TYP001",
        "TYP002",
        "TYP003",
        "TYP004",
        "TYP005",
        "TYP006",
        "FLW003",
        "FLW004",
        "FLW005",
        "FLW006",
    } <= rules


def test_dist_audit_rules_and_config(tmp_path: Path) -> None:
    (tmp_path / ".web-lint").write_text("", encoding="utf-8")
    (tmp_path / "web-lint.toml").write_text(
        'forbidden_phrases = ["SecretProject"]\n'
        "max_js_bytes = 5\nmax_css_bytes = 5\nmax_image_bytes = 5\n",
        encoding="utf-8",
    )
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "app.js").write_text("console.log('123456');", encoding="utf-8")
    (dist / "app.css").write_text("body { margin: 0; }", encoding="utf-8")
    (dist / "pic.png").write_bytes(b"1234567890")
    (dist / "_headers").write_text("X-Frame-Options: DENY\n", encoding="utf-8")
    body = (
        "<h3>Skipped</h3>"
        "<p>SecretProject passionate full-stack TODO: John Doe</p>"
        '<a href="tel:123" target="_blank">Call</a>'
        '<a href="/missing.html">Broken</a>'
        '<img src="pic.png">'
        '<div class="project-card">No link</div>'
        '<progress value="50" max="100"></progress>'
        '<script src="app.js"></script>'
        '<script type="application/ld+json">{bad json}</script>'
    )
    head = '<link rel="stylesheet" href="app.css"><meta name="robots" content="noindex">'
    rules = _rules(tmp_path, _doc(body, head=head), rel="dist/index.html")
    assert {
        "SEO002",
        "SEO003",
        "SEO004",
        "SEO005",
        "SEO006",
        "A11Y002",
        "A11Y003",
        "SEC001",
        "SEC002",
        "SEC003",
        "SLP101",
        "SLP102",
        "SLP104",
        "SLP105",
        "PRF001",
        "LNK001",
        "AST001",
        "AST002",
        "AST003",
    } <= rules


def test_sec001_job_grade_and_lay004_lay005(tmp_path: Path) -> None:
    """Verify SEC001 job-grade ladder, LAY004 mobile overflow, and LAY005 max-width."""
    html = (
        "<!doctype html><html><head><style>\n"
        "[data-scroll-region='primary'] { overflow-y: auto; overscroll-behavior: contain; }\n"
        'html[data-viewport="390"] .rail { display: flex; flex-direction: row; width: 380px; }\n'
        "</style></head><body>\n"
        "<main data-scroll-region='primary'><p>Engineer II</p></main>\n"
        "</body></html>\n"
    )
    p = tmp_path / "index.html"
    p.write_text(html, encoding="utf-8")
    rules = {d.rule for d in check_file(p)}
    assert {"SEC001", "LAY004", "LAY005"} <= rules


def test_nav005_clr013_lnk002(tmp_path: Path) -> None:
    rules = _rules(
        tmp_path,
        "<style>"
        ".rule-badge.pass { background: var(--ok); color: #10B981; }"
        "</style>"
        "<nav><a aria-current='page'>Overview</a></nav>"
        "<main>"
        "<span id='stage-view-label'>Overview</span>"
        "<p>See github.com/yehey123/lint-index for details</p>"
        "<a class='url-link' href='https://github.com/yehey123/lint-index' style='color: #ffffff'>"
        "github.com/yehey123/lint-index</a>"
        "</main>",
    )
    assert {"NAV005", "CLR013", "LNK002"} <= rules


def test_flw001_require_primary_cta(tmp_path: Path) -> None:
    """Verify FLW001 allows zero-CTA profile links by default and enforces CTA when configured."""
    (tmp_path / ".web-lint").write_text("", encoding="utf-8")
    body = (
        '<nav><a href="#overview">Overview</a></nav>'
        '<a href="https://github.com/yehey123">GitHub</a>'
        '<a href="https://linkedin.com/in/yehey">LinkedIn</a>'
        '<div data-panel="1"></div>'
    )
    html = _doc(body)
    assert "FLW001" not in _rules(tmp_path, html)
    assert "FLW002" not in _rules(tmp_path, html)
    (tmp_path / "web-lint.toml").write_text("require_primary_cta = true\n", encoding="utf-8")
    assert "FLW001" in _rules(tmp_path, html)


def test_lnk002_ignores_head_and_json_ld(tmp_path: Path) -> None:
    """Verify LNK002 ignores URLs inside <head> and <script> JSON-LD blocks."""
    html = (
        '<!doctype html><html lang="en"><head>'
        '<meta property="og:url" content="https://example.com">'
        '<script type="application/ld+json">{"@context":"https://schema.org"}</script>'
        "</head><body><main><h1>Hi</h1></main></body></html>"
    )
    assert "LNK002" not in _rules(tmp_path, html)


def test_astro_dynamic_nav_and_slot_layout(tmp_path: Path) -> None:
    """Verify .astro dynamic aria-current and <slot /> layout exemptions keep .html strict."""
    astro_nav = tmp_path / "Sidebar.astro"
    astro_nav.write_text(
        '<nav><a href="/" aria-current={activeTab === "overview" ? "page" : undefined}>'
        "Home</a></nav>",
        encoding="utf-8",
    )
    assert "NAV003" not in {f.rule for f in check_file(astro_nav)}

    html_nav = tmp_path / "nav.html"
    html_nav.write_text('<nav><a href="/">Home</a></nav>', encoding="utf-8")
    assert "NAV003" in {f.rule for f in check_file(html_nav)}

    layout_body = (
        '<!doctype html><html lang="en"><head><title>Layout</title></head>'
        '<body><nav><a href="/" aria-current="page">Home</a></nav>'
        '<main data-scroll-region="primary"><slot /></main></body></html>'
    )
    astro_layout = tmp_path / "BaseLayout.astro"
    astro_layout.write_text(layout_body, encoding="utf-8")
    astro_rules = {f.rule for f in check_file(astro_layout)}
    assert not ({"A11Y002", "LAY001", "LAY005", "FLW001"} & astro_rules)

    html_layout = tmp_path / "page.html"
    html_layout.write_text(layout_body, encoding="utf-8")
    html_rules = {f.rule for f in check_file(html_layout)}
    assert {"A11Y002", "LAY001", "LAY005"} <= html_rules
