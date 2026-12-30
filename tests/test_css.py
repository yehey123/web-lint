"""Tests for web_lint.css. Expected values are derived from the spec by hand."""

from __future__ import annotations

from pathlib import Path

from web_lint.css import Decl, Doc, Rule, load


def _write(tmp_path: Path, name: str, text: str) -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def test_style_decl_exact_line_and_col(tmp_path: Path) -> None:
    html = (
        "<!DOCTYPE html>\n<html>\n<head>\n<style>\n  body { color: red; }\n</style>\n</head>\n"
    )
    doc = load(_write(tmp_path, "page.html", html))
    assert doc.is_html is True
    assert doc.rules == (
        Rule(selector="body", decls=(Decl(prop="color", value="red", line=5, col=10),), line=5),
    )


def test_comment_contents_ignored(tmp_path: Path) -> None:
    css = "/* a { color: blue; } */\np { color: red; }\n"
    doc = load(_write(tmp_path, "site.css", css))
    assert doc.is_html is False
    assert doc.ctas == ()
    assert doc.rules == (Rule(selector="p", decls=(Decl("color", "red", 2, 5),), line=2),)


def test_media_nesting_emits_innermost_rules_only(tmp_path: Path) -> None:
    css = "@media (min-width: 600px) {\n  .a { margin: 0; }\n}\n"
    doc = load(_write(tmp_path, "media.css", css))
    assert doc.rules == (Rule(selector=".a", decls=(Decl("margin", "0", 2, 8),), line=2),)


def test_keyframes_skipped(tmp_path: Path) -> None:
    css = (
        "@keyframes spin { from { transform: rotate(0); } to { transform: rotate(1turn); } }\n"
        ".b { color: red; }\n"
    )
    doc = load(_write(tmp_path, "anim.css", css))
    assert [r.selector for r in doc.rules] == [".b"]


def test_data_url_not_split(tmp_path: Path) -> None:
    css = ".c { background: url(data:image/png;base64,AAAA) no-repeat; }\n"
    doc = load(_write(tmp_path, "bg.css", css))
    assert len(doc.rules) == 1
    decls = doc.rules[0].decls
    assert [d.prop for d in decls] == ["background"]
    assert decls[0].value == "url(data:image/png;base64,AAAA) no-repeat"


def test_markup_inside_script_ignored(tmp_path: Path) -> None:
    html = (
        "<p>\n"
        "<script>\n"
        "var s = \"<style>p { color: red; }</style>\";\n"
        "document.write('<a data-cta=\"primary\" style=\"color: red\">')\n"
        "</script>\n"
        "</p>\n"
    )
    doc = load(_write(tmp_path, "script.html", html))
    assert doc.rules == ()
    assert doc.ctas == ()


def test_inline_style_captured_with_tag_position(tmp_path: Path) -> None:
    html = '<div style="color: red; margin: 0 !important">x</div>\n'
    doc = load(_write(tmp_path, "inline.html", html))
    assert doc.rules == (
        Rule(
            selector="[inline]",
            decls=(Decl("color", "red", 1, 1), Decl("margin", "0", 1, 1)),
            line=1,
        ),
    )


def test_cta_counting(tmp_path: Path) -> None:
    html = (
        '<a data-cta="primary" href="#">a</a>\n'
        '<button data-cta="secondary">b</button>\n'
        '  <span data-cta="primary">c</span>\n'
    )
    doc = load(_write(tmp_path, "cta.html", html))
    assert doc.ctas == ((1, 1), (3, 3))


def test_important_stripped_and_property_lowercased(tmp_path: Path) -> None:
    css = "A { COLOR: Red !important; --MyVar: 1 }\n"
    doc = load(_write(tmp_path, "case.css", css))
    decls = doc.rules[0].decls
    assert decls[0] == Decl("color", "Red", 1, 5)
    assert decls[1].prop == "--MyVar"


def test_malformed_css_does_not_raise(tmp_path: Path) -> None:
    css = '}}}\n.ok { color: red; }\n.open { color: "unclosed\n.tail { margin: 0\n'
    doc = load(_write(tmp_path, "bad.css", css))
    assert isinstance(doc, Doc)
    selectors = [r.selector for r in doc.rules]
    assert ".ok" in selectors


def test_malformed_html_style_does_not_raise(tmp_path: Path) -> None:
    html = "<style>.a { color: red\n<div style=\"}{;\">"
    doc = load(_write(tmp_path, "bad.html", html))
    assert isinstance(doc, Doc)
