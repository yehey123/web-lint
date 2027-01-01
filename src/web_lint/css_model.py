"""Declaration, rule, and document types for web-lint CSS parsing."""

from __future__ import annotations

from dataclasses import dataclass

HTML_SUFFIXES = frozenset({".html", ".htm", ".astro"})

SUPPORTED_SUFFIXES = frozenset({".html", ".htm", ".astro", ".css"})


@dataclass(frozen=True, slots=True)
class Decl:
    """One CSS declaration. Line and col are 1-based positions in the original file."""

    prop: str
    value: str
    line: int
    col: int


@dataclass(frozen=True, slots=True)
class Rule:
    """One style rule (or an inline style attribute, with selector "[inline]")."""

    selector: str
    decls: tuple[Decl, ...]
    line: int


@dataclass(frozen=True, slots=True)
class Doc:
    """Parsed style content of one file."""

    rules: tuple[Rule, ...]
    ctas: tuple[tuple[int, int], ...]
    is_html: bool
