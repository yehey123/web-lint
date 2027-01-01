"""HTML and CSS loading for web-lint: style rules, declarations, and CTA markers."""

from __future__ import annotations

from pathlib import Path

from web_lint.css_model import HTML_SUFFIXES, SUPPORTED_SUFFIXES, Decl, Doc, Rule
from web_lint.css_parse import HtmlScanner, Locator, blank_comments, inline_rule, parse_block

__all__ = ["Decl", "Doc", "Rule", "blank_astro_frontmatter", "is_supported_file", "load"]


def is_supported_file(path: Path) -> bool:
    """Return True when *path* has a suffix web-lint checks."""
    return path.suffix.lower() in SUPPORTED_SUFFIXES


def _sorted(rules: list[Rule]) -> tuple[Rule, ...]:
    return tuple(sorted(rules, key=lambda r: r.line))


def blank_astro_frontmatter(source: str) -> str:
    """Replace leading Astro --- ... --- frontmatter with spaces, preserving newlines."""
    lines = source.splitlines(keepends=True)
    if not lines or lines[0].rstrip("\r\n") != "---":
        return source
    for idx in range(1, len(lines)):
        if lines[idx].rstrip("\r\n") == "---":
            blanked = [
                "".join("\n" if ch == "\n" else " " for ch in line) for line in lines[: idx + 1]
            ]
            return "".join(blanked) + "".join(lines[idx + 1 :])
    return source


def load(path: Path) -> Doc:
    """Load *path* and return its style rules and CTA markers."""
    source = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix.lower() == ".astro":
        source = blank_astro_frontmatter(source)
    loc = Locator(source)
    if path.suffix.lower() not in HTML_SUFFIXES:
        css_rules = parse_block(blank_comments(source), 0, loc)
        return Doc(rules=_sorted(css_rules), ctas=(), is_html=False)

    scanner = HtmlScanner(loc)
    scanner.feed(source)
    scanner.close()
    if scanner.open_start is not None:
        scanner.blocks.append((scanner.open_start, len(source)))

    rules: list[Rule] = []
    for start, end in scanner.blocks:
        rules.extend(parse_block(blank_comments(source[start:end]), start, loc))
    rules.extend(inline_rule(style, line, col) for line, col, style in scanner.inline)
    return Doc(rules=_sorted(rules), ctas=tuple(scanner.ctas), is_html=True)
