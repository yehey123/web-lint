"""Tests for web_lint.rules and web_lint.color. Expected values come from the rule spec."""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import pytest

from web_lint.cli import main
from web_lint.color import contrast_ratio, oklch_lc, parse_color
from web_lint.models import Finding
from web_lint.rules import check_file

FIXTURES = Path(__file__).parent / "fixtures"

DARK: dict[str, str] = {
    "--bg": "#161618",
    "--surface": "#24242a",
    "--ink": "#f2f2f5",
    "--muted": "#a6a6b2",
    "--primary": "#A89CD6",
    "--primary-ink": "#161618",
    "--secondary": "#3c3c48",
    "--secondary-ink": "#f2f2f5",
    "--accent": "#8f8fa0",
    "--cta-bg": "#ff9f5a",
    "--cta-ink": "#161618",
}
LIGHT: dict[str, str] = {
    "--bg": "#fbfbfd",
    "--surface": "#f1f1f5",
    "--ink": "#1a1a1f",
    "--muted": "#5b5b66",
    "--primary": "#2b5fb8",
    "--primary-ink": "#ffffff",
    "--secondary": "#4a4a55",
    "--secondary-ink": "#ffffff",
    "--accent": "#6a5fa8",
    "--cta-bg": "#157a54",
    "--cta-ink": "#ffffff",
}
ROOT: dict[str, str] = {
    "--space-tight": "4px",
    "--space-default": "8px",
    "--space-section": "16px",
}
BODY = (
    '<main>\n<h1>Title</h1>\n<a href="#" data-cta="primary">Get started</a>\n'
    "<p>Hello</p>\n</main>\n"
)


def _rule(selector: str, decls: dict[str, str]) -> str:
    body = " ".join(f"{k}: {v};" for k, v in decls.items())
    return f"{selector} {{ {body} }}"


def _page(
    *,
    dark: dict[str, str] = DARK,
    light: dict[str, str] = LIGHT,
    root: dict[str, str] = ROOT,
    dark_scheme: str | None = "dark",
    light_scheme: str | None = "light",
    extra_css: str = "",
    body: str = BODY,
) -> str:
    dark_decls = {"color-scheme": dark_scheme, **dark} if dark_scheme else dict(dark)
    light_decls = {"color-scheme": light_scheme, **light} if light_scheme else dict(light)
    css_lines = [
        _rule(":root", root),
        _rule(':root[data-mode="dark"]', dark_decls),
        _rule(':root[data-mode="light"]', light_decls),
        _rule("body", {"margin": "0", "background": "var(--bg)", "color": "var(--ink)"}),
        _rule('[data-cta="primary"]', {"background": "var(--cta-bg)"}),
        extra_css,
    ]
    css = "\n".join(line for line in css_lines if line)
    return (
        '<!DOCTYPE html>\n<html lang="en">\n<head>\n<title>Test</title>\n<style>\n'
        f"{css}\n</style>\n</head>\n<body>\n{body}</body>\n</html>\n"
    )


def _findings(tmp_path: Path, text: str, name: str = "page.html") -> list[Finding]:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return check_file(path)


def _ids(tmp_path: Path, text: str, name: str = "page.html") -> set[str]:
    return {f.rule for f in _findings(tmp_path, text, name)}


def _css_ids(tmp_path: Path, css: str) -> set[str]:
    return _ids(tmp_path, f"<style>\n{css}\n</style>\n", "page.html")


def test_contrast_black_white_is_21() -> None:
    black = parse_color("#000")
    white = parse_color("#fff")
    assert black is not None and white is not None
    assert contrast_ratio(black, white) == pytest.approx(21.0)


def test_neutral_grey_chroma_below_threshold() -> None:
    rgb = parse_color("#808080")
    assert rgb is not None
    assert oklch_lc(rgb)[1] < 0.001


def test_parse_color_accepts_supported_forms() -> None:
    assert parse_color("#f00") == (1.0, 0.0, 0.0)
    assert parse_color("#ff0000") == (1.0, 0.0, 0.0)
    assert parse_color("rgb(255, 0, 0)") == (1.0, 0.0, 0.0)
    assert parse_color("rgb(255 0 0)") == (1.0, 0.0, 0.0)
    assert parse_color("rgba(255, 0, 0, 1)") == (1.0, 0.0, 0.0)


def test_parse_color_unknown_when_translucent_or_unsupported() -> None:
    assert parse_color("rgba(255, 0, 0, 0.5)") is None
    assert parse_color("rgb(255 0 0 / 0.5)") is None
    assert parse_color("lab(50% 0 0)") is None
    assert parse_color("var(--x)") is None


def test_clr005_low_contrast_ink_fails(tmp_path: Path) -> None:
    dark = {**DARK, "--ink": "#4a4a4a"}
    assert _ids(tmp_path, _page(dark=dark)) == {"CLR005"}


def test_clr005_default_palette_passes(tmp_path: Path) -> None:
    assert "CLR005" not in _ids(tmp_path, _page())


def test_clr009_token_missing_from_other_base_fails(tmp_path: Path) -> None:
    light = {k: v for k, v in LIGHT.items() if k != "--accent"}
    assert _ids(tmp_path, _page(light=light)) == {"CLR009"}


def test_clr009_matching_tokens_pass(tmp_path: Path) -> None:
    assert "CLR009" not in _ids(tmp_path, _page())


def test_clr009_dark_bg_must_be_darker_than_light_bg(tmp_path: Path) -> None:
    dark = {**DARK, "--bg": "#fbfbfd"}
    assert "CLR009" in _ids(tmp_path, _page(dark=dark))


def test_clr010_saturated_bg_fails(tmp_path: Path) -> None:
    dark = {**DARK, "--bg": "#3a1d5e"}
    assert {"CLR010"} <= _ids(tmp_path, _page(dark=dark))


def test_clr010_near_neutral_bg_passes(tmp_path: Path) -> None:
    assert "CLR010" not in _ids(tmp_path, _page(dark={**DARK, "--bg": "#161618"}))


def test_clr011_dark_base_wrong_scheme_fails(tmp_path: Path) -> None:
    assert _ids(tmp_path, _page(dark_scheme="light")) == {"CLR011"}


def test_clr011_dark_base_missing_scheme_fails(tmp_path: Path) -> None:
    assert _ids(tmp_path, _page(dark_scheme=None)) == {"CLR011"}


def test_clr011_correct_schemes_pass(tmp_path: Path) -> None:
    assert "CLR011" not in _ids(tmp_path, _page())


def test_clr012_gradient_in_css_fails(tmp_path: Path) -> None:
    css = ".hero { background: linear-gradient(#fff, #000); }"
    assert _ids(tmp_path, _page(extra_css=css)) == {"CLR012"}


def test_clr012_gradient_inline_fails(tmp_path: Path) -> None:
    body = '<main><h1>T</h1><div style="background: linear-gradient(red, blue)">x</div></main>\n'
    assert _ids(tmp_path, _page(body=body)) == {"CLR012"}


def test_clr012_dark_primary_chroma_fails(tmp_path: Path) -> None:
    assert _ids(tmp_path, _page(dark={**DARK, "--primary": "#B594FF"})) == {"CLR012"}


def test_clr012_dark_primary_chroma_passes(tmp_path: Path) -> None:
    assert "CLR012" not in _ids(tmp_path, _page(dark={**DARK, "--primary": "#A89CD6"}))


def test_clr012_dark_accent_chroma_fails(tmp_path: Path) -> None:
    assert _ids(tmp_path, _page(dark={**DARK, "--accent": "#B594FF"})) == {"CLR012"}


def test_cta001_low_chroma_cta_bg_fails(tmp_path: Path) -> None:
    assert _ids(tmp_path, _page(dark={**DARK, "--cta-bg": "#7a6f8f"})) == {"CTA001"}


def test_cta001_default_palette_passes(tmp_path: Path) -> None:
    assert "CTA001" not in _ids(tmp_path, _page())


def test_cta001_violation_only_in_variant_reported_at_variant_token(tmp_path: Path) -> None:
    variant = ':root[data-mode="dark"][data-density="compact"] {\n  --cta-bg: #7a6f8f;\n}'
    text = _page(extra_css=variant)
    findings = [f for f in _findings(tmp_path, text) if f.rule == "CTA001"]
    assert findings
    expected_line = text.splitlines().index("  --cta-bg: #7a6f8f;") + 1
    assert {f.line for f in findings} == {expected_line}
    assert {f.rule for f in _findings(tmp_path, text)} == {"CTA001"}


def test_cta002_background_var_outside_primary_fails(tmp_path: Path) -> None:
    css = '.promo, [data-cta="primary"] { background: var(--cta-bg); }'
    assert _ids(tmp_path, _page(extra_css=css)) == {"CTA002"}


def test_cta002_background_var_on_primary_only_passes(tmp_path: Path) -> None:
    assert "CTA002" not in _ids(tmp_path, _page())


def test_cta002_button_with_brand_fill_fails(tmp_path: Path) -> None:
    css = "button.buy { background: var(--primary); }"
    assert _ids(tmp_path, _page(extra_css=css)) == {"CTA002"}


def test_cta002_button_with_neutral_fill_passes(tmp_path: Path) -> None:
    css = "button.buy { background: var(--surface); }"
    assert "CTA002" not in _ids(tmp_path, _page(extra_css=css))


def test_cta003_second_primary_cta_fails(tmp_path: Path) -> None:
    body = (
        '<main><h1>T</h1><a href="#" data-cta="primary">A</a>\n'
        '<a href="#" data-cta="primary">B</a>\n</main>\n'
    )
    text = _page(body=body)
    findings = _findings(tmp_path, text)
    assert {f.rule for f in findings} == {"CTA003"}
    second_line = text.splitlines().index('<a href="#" data-cta="primary">B</a>') + 1
    assert [f.line for f in findings] == [second_line]


def test_cta003_single_primary_cta_passes(tmp_path: Path) -> None:
    assert "CTA003" not in _ids(tmp_path, _page())


def test_spc001_off_scale_margin_fails(tmp_path: Path) -> None:
    assert _css_ids(tmp_path, ".x { margin: 6px; }") == {"SPC001"}


def test_spc001_on_scale_margin_passes(tmp_path: Path) -> None:
    assert "SPC001" not in _css_ids(tmp_path, ".x { margin: 8px; }")


def test_spc001_negative_value_uses_absolute_value(tmp_path: Path) -> None:
    assert "SPC001" not in _css_ids(tmp_path, ".x { margin-top: -8px; }")


def test_spc001_half_rem_is_eight_px(tmp_path: Path) -> None:
    assert "SPC001" not in _css_ids(tmp_path, ".x { padding: 0.5rem; }")


def test_spc001_1_25_rem_is_twenty_px_and_fails(tmp_path: Path) -> None:
    assert _css_ids(tmp_path, ".x { padding: 1.25rem; }") == {"SPC001"}


def test_spc001_calc_literal_checked(tmp_path: Path) -> None:
    assert _css_ids(tmp_path, ".x { margin: calc(100% - 13px); }") == {"SPC001"}


def test_spc001_var_contents_skipped(tmp_path: Path) -> None:
    assert "SPC001" not in _css_ids(tmp_path, ".x { margin: var(--space-default); }")


def test_spc001_inline_gives_one_finding_per_bad_length(tmp_path: Path) -> None:
    text = '<div style="margin:6px 0 10px;">x</div>\n'
    findings = [f for f in _findings(tmp_path, text) if f.rule == "SPC001"]
    assert len(findings) == 2
    assert "6px" in findings[0].message
    assert "10px" in findings[1].message


def test_spc002_default_too_small_for_tight_fails(tmp_path: Path) -> None:
    root = {**ROOT, "--space-tight": "6px"}
    assert _ids(tmp_path, _page(root=root)) == {"SPC002"}


def test_spc002_section_too_small_for_default_fails(tmp_path: Path) -> None:
    root = {**ROOT, "--space-section": "12px"}
    assert _ids(tmp_path, _page(root=root)) == {"SPC002"}


def test_spc002_scale_ratios_pass(tmp_path: Path) -> None:
    assert "SPC002" not in _ids(tmp_path, _page())


def test_spc003_fourth_distinct_value_fails_once(tmp_path: Path) -> None:
    css = (
        ".card { margin: 4px; padding: 8px; }\n"
        ".card .t { margin-top: 16px; }\n"
        ".card .u { gap: 24px; }"
    )
    text = _page(extra_css=css)
    findings = [f for f in _findings(tmp_path, text) if f.rule == "SPC003"]
    assert len(findings) == 1
    assert {f.rule for f in _findings(tmp_path, text)} == {"SPC003"}
    assert findings[0].line == text.splitlines().index(".card .u { gap: 24px; }") + 1


def test_spc003_three_distinct_values_pass(tmp_path: Path) -> None:
    css = ".card { margin: 4px; padding: 8px; }\n.card .t { margin-top: 12px; }"
    assert "SPC003" not in _ids(tmp_path, _page(extra_css=css))


def test_spc003_var_resolved_through_root(tmp_path: Path) -> None:
    css = (
        ".card { margin: 4px; padding: 8px; gap: 12px; }\n"
        ".card .u { row-gap: var(--space-section); }"
    )
    text = _page(extra_css=css)
    findings = [f for f in _findings(tmp_path, text) if f.rule == "SPC003"]
    assert len(findings) == 1
    assert findings[0].message.count("16px") == 1


def test_spc004_small_margin_under_large_font_fails(tmp_path: Path) -> None:
    assert _css_ids(tmp_path, ".x { font-size: 20px; margin-bottom: 8px; }") == {"SPC004"}


def test_spc004_zero_margin_passes(tmp_path: Path) -> None:
    assert "SPC004" not in _css_ids(tmp_path, ".x { font-size: 20px; margin-bottom: 0; }")


def test_spc004_shorthand_bottom_component_checked(tmp_path: Path) -> None:
    assert _css_ids(tmp_path, ".x { font-size: 24px; margin: 0 0 16px; }") == {"SPC004"}


def test_spc004_last_margin_bottom_wins(tmp_path: Path) -> None:
    assert "SPC004" not in _css_ids(
        tmp_path, ".x { font-size: 20px; margin-bottom: 8px; margin-bottom: 0; }"
    )


def test_spc004_spec_example_fourteen_px_fails_and_fifteen_passes(tmp_path: Path) -> None:
    assert "SPC004" not in _css_ids(tmp_path, ".x { font-size: 20px; margin-bottom: 15px; }")
    assert "SPC004" in _css_ids(tmp_path, ".x { font-size: 20px; margin-bottom: 14px; }")


def test_spc005_eighteen_px_height_fails(tmp_path: Path) -> None:
    assert _css_ids(tmp_path, ".box { height: 18px; }") == {"SPC005"}


def test_spc005_twenty_px_height_passes(tmp_path: Path) -> None:
    assert "SPC005" not in _css_ids(tmp_path, ".box { height: 20px; }")


def test_spc005_below_sixteen_not_checked(tmp_path: Path) -> None:
    assert "SPC005" not in _css_ids(tmp_path, ".box { min-height: 15px; }")


def test_line_and_col_of_known_declaration(tmp_path: Path) -> None:
    text = "<!DOCTYPE html>\n<style>\n.a { margin: 6px; }\n</style>\n"
    findings = _findings(tmp_path, text)
    assert (3, 6, "SPC001") in [(f.line, f.col, f.rule) for f in findings]


def test_findings_sorted_by_line_col_rule(tmp_path: Path) -> None:
    css = ".b { margin: 6px; }\n.a { margin: 10px; padding: 7px; }"
    findings = _findings(tmp_path, _page(extra_css=css))
    keys = [(f.line, f.col, f.rule) for f in findings]
    assert keys == sorted(keys)


def test_bad_fixture_reports_spc001_and_clr012() -> None:
    assert {"SPC001", "CLR012"} <= {f.rule for f in check_file(FIXTURES / "bad.html")}


def test_clean_fixture_has_no_findings() -> None:
    assert check_file(FIXTURES / "clean.html") == []


def _hook(monkeypatch: pytest.MonkeyPatch, file_path: Path) -> int:
    payload = json.dumps({"tool_input": {"file_path": str(file_path)}})
    monkeypatch.setattr(sys, "stdin", io.StringIO(payload))
    return main(["hook", "--target", "claude"])


def test_hook_end_to_end_bad_exits_two_clean_exits_zero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    (project / ".web-lint").write_text("", encoding="utf-8")
    bad = project / "bad.html"
    clean = project / "clean.html"
    bad.write_text((FIXTURES / "bad.html").read_text(encoding="utf-8"), encoding="utf-8")
    clean.write_text((FIXTURES / "clean.html").read_text(encoding="utf-8"), encoding="utf-8")

    assert _hook(monkeypatch, bad) == 2
    assert "SPC001" in capsys.readouterr().err

    assert _hook(monkeypatch, clean) == 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""


def test_parse_color_hsl_and_hsla() -> None:
    red = parse_color("hsl(0, 100%, 50%)")
    assert red is not None
    assert abs(red[0] - 1.0) < 1e-6 and abs(red[1]) < 1e-6 and abs(red[2]) < 1e-6
    green = parse_color("hsl(120deg 100% 50% / 1)")
    assert green is not None
    assert abs(green[1] - 1.0) < 1e-6
    assert parse_color("hsla(0, 100%, 50%, 0.5)") is None
    assert parse_color("hsl(0, 100%, 50% / 0.2)") is None


def test_parse_color_oklch() -> None:
    white = parse_color("oklch(1 0 0)")
    assert white is not None
    assert all(abs(c - 1.0) < 1e-4 for c in white)
    black = parse_color("oklch(0% 0 0deg)")
    assert black is not None
    assert all(abs(c) < 1e-4 for c in black)
    assert parse_color("oklch(0.7 0.2 140 / 0.5)") is None
    assert parse_color("oklch(bad 0.1 0)") is None


def test_spc001_and_spc005_resolve_root_vars(tmp_path: Path) -> None:
    css = tmp_path / "tokens.css"
    css.write_text(
        ":root { --pad-bad: 13px; --h-bad: 17px; }\n"
        ".card { padding: var(--pad-bad); min-height: var(--h-bad); }\n",
        encoding="utf-8",
    )
    rules = [f.rule for f in check_file(css)]
    assert "SPC001" in rules
    assert "SPC005" in rules


def test_astro_frontmatter_preserves_line_numbers(tmp_path: Path) -> None:
    astro = tmp_path / "Page.astro"
    astro.write_text(
        "---\nconst title = 'hi';\n---\n<style>\n.box { padding: 13px; }\n</style>\n",
        encoding="utf-8",
    )
    findings = check_file(astro)
    assert any(f.rule == "SPC001" and f.line == 5 for f in findings)


def test_supp001_valid_and_malformed_directives(tmp_path: Path) -> None:
    html = tmp_path / "page.html"
    html.write_text(
        "<style>\n"
        "/* web-lint: ignore[SPC001] -- intentional optical padding */\n"
        ".ok { padding: 13px; }\n"
        "/* web-lint: ignore[SPC001] */\n"
        ".bad { padding: 13px; }\n"
        "</style>\n",
        encoding="utf-8",
    )
    findings = check_file(html)
    assert [f.rule for f in findings] == ["SUPP001", "SPC001"]
    assert findings[0].line == 4
    assert findings[1].line == 5
