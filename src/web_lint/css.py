"""HTML and CSS loading for web-lint: style rules, declarations, and CTA markers."""

from __future__ import annotations

import re
from bisect import bisect_right
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path

HTML_SUFFIXES = frozenset({".html", ".htm", ".astro"})
SUPPORTED_SUFFIXES = frozenset({".html", ".htm", ".astro", ".css"})
_CONTAINER_AT = frozenset({"media", "supports", "layer", "container", "document"})
_COMMENT_RE = re.compile(r"/\*.*?(?:\*/|\Z)", re.DOTALL)
_IMPORTANT_RE = re.compile(r"\s*!\s*important\s*$", re.IGNORECASE)
_AT_NAME_RE = re.compile(r"@([A-Za-z-]+)")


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


def is_supported_file(path: Path) -> bool:
    """Return True when *path* has a suffix web-lint checks."""
    return path.suffix.lower() in SUPPORTED_SUFFIXES


class _Locator:
    """Maps absolute character offsets within one file to 1-based (line, col)."""

    def __init__(self, text: str) -> None:
        self._starts = [0, *(i + 1 for i, ch in enumerate(text) if ch == "\n")]

    def offset(self, line: int, col0: int) -> int:
        """Return the absolute offset of 1-based *line* and 0-based *col0*."""
        return self._starts[line - 1] + col0

    def locate(self, offset: int) -> tuple[int, int]:
        """Return the 1-based (line, col) of absolute *offset*."""
        idx = bisect_right(self._starts, offset) - 1
        return idx + 1, offset - self._starts[idx] + 1


def _blank_comments(text: str) -> str:
    """Replace /* */ comments with spaces, keeping length and newlines."""
    return _COMMENT_RE.sub(lambda m: "".join(c if c == "\n" else " " for c in m.group(0)), text)


@dataclass(slots=True)
class _Frame:
    """One open block while scanning CSS. Only rule frames collect declarations."""

    kind: str
    selector: str
    sel_offset: int
    chunks: list[tuple[int, str]] = field(default_factory=list)

    def add(self, offset: int, text: str) -> None:
        if self.kind == "rule":
            self.chunks.append((offset, text))


def _parse_decl(chunk: str) -> tuple[str, str, int] | None:
    """Parse one declaration chunk into (prop, value, index of prop start), or None."""
    stripped = chunk.lstrip()
    start = len(chunk) - len(stripped)
    colon = stripped.find(":")
    if colon < 0:
        return None
    prop = stripped[:colon].strip()
    if not prop:
        return None
    if not prop.startswith("--"):
        prop = prop.lower()
    value = _IMPORTANT_RE.sub("", stripped[colon + 1 :]).strip()
    return prop, value, start


def _build_rule(frame: _Frame, loc: _Locator) -> Rule:
    decls: list[Decl] = []
    for offset, chunk in frame.chunks:
        parsed = _parse_decl(chunk)
        if parsed is None:
            continue
        prop, value, start = parsed
        line, col = loc.locate(offset + start)
        decls.append(Decl(prop=prop, value=value, line=line, col=col))
    line, _ = loc.locate(frame.sel_offset)
    return Rule(selector=frame.selector, decls=tuple(decls), line=line)


def _classify_frame(prelude: str, parent_kind: str) -> tuple[str, str, int]:
    """Return (kind, trimmed_selector, leading_whitespace_len) for a CSS block prelude."""
    stripped = prelude.lstrip()
    leading = len(prelude) - len(stripped)
    if parent_kind == "skip":
        kind = "skip"
    elif stripped.startswith("@"):
        match = _AT_NAME_RE.match(stripped)
        name = match.group(1).lower() if match else ""
        kind = "container" if name in _CONTAINER_AT else "skip"
    else:
        kind = "rule"
    return kind, prelude.strip(), leading


def _close_frame(
    stack: list[_Frame],
    rules: list[Rule],
    offset: int,
    chunk: str,
    loc: _Locator,
) -> None:
    """Pop one frame from *stack*, append *chunk*, and emit a Rule if it is a rule frame."""
    if not stack:
        return
    frame = stack.pop()
    frame.add(offset, chunk)
    if frame.kind == "rule":
        rules.append(_build_rule(frame, loc))


def _open_frame(stack: list[_Frame], prelude: str, offset: int) -> None:
    parent_kind = stack[-1].kind if stack else "root"
    kind, selector, leading = _classify_frame(prelude, parent_kind)
    stack.append(_Frame(kind, selector, offset + leading))


@dataclass(slots=True)
class _BlockState:
    text: str
    base: int
    loc: _Locator
    stack: list[_Frame] = field(default_factory=list)
    rules: list[Rule] = field(default_factory=list)
    seg_start: int = 0
    paren_depth: int = 0


def _step_block_char(ch: str, i: int, state: _BlockState) -> None:
    if ch in "()":
        state.paren_depth = state.paren_depth + 1 if ch == "(" else max(state.paren_depth - 1, 0)
        return
    if ch == ";" and state.paren_depth == 0:
        if state.stack:
            state.stack[-1].add(state.base + state.seg_start, state.text[state.seg_start : i])
        state.seg_start = i + 1
        return
    if ch == "{":
        _open_frame(state.stack, state.text[state.seg_start : i], state.base + state.seg_start)
        state.seg_start = i + 1
        state.paren_depth = 0
        return
    if ch == "}":
        _close_frame(
            state.stack,
            state.rules,
            state.base + state.seg_start,
            state.text[state.seg_start : i],
            state.loc,
        )
        state.seg_start = i + 1
        state.paren_depth = 0


def _parse_block(text: str, base: int, loc: _Locator) -> list[Rule]:
    """Scan CSS *text* whose first character sits at absolute offset *base*.

    Emits only innermost style rules. Malformed input never raises: stray closing braces
    are ignored and unclosed blocks are closed at end of input.
    """
    state = _BlockState(text=text, base=base, loc=loc)
    quote = ""
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if quote:
            quote = "" if ch in (quote, "\n") else quote
        elif ch in "\"'":
            quote = ch
        else:
            _step_block_char(ch, i, state)
        i += 1
    while state.stack:
        _close_frame(state.stack, state.rules, base + state.seg_start, text[state.seg_start :], loc)
        state.seg_start = n
    return state.rules


def _inline_rule(style: str, line: int, col: int) -> Rule:
    """Parse a style="" attribute; every declaration takes the start tag's position."""
    wrapped = "{" + _blank_comments(style) + "}"
    parsed = _parse_block(wrapped, 0, _Locator(wrapped))
    decls = tuple(
        Decl(prop=d.prop, value=d.value, line=line, col=col) for r in parsed for d in r.decls
    )
    return Rule(selector="[inline]", decls=decls, line=line)


class _HtmlScanner(HTMLParser):
    """Collects style blocks, inline style attributes, and data-cta="primary" tags."""

    def __init__(self, loc: _Locator) -> None:
        super().__init__(convert_charrefs=False)
        self._loc = loc
        self.blocks: list[tuple[int, int]] = []
        self.inline: list[tuple[int, int, str]] = []
        self.ctas: list[tuple[int, int]] = []
        self.open_start: int | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        line, col0 = self.getpos()
        values = dict(attrs)
        if values.get("data-cta") == "primary":
            self.ctas.append((line, col0 + 1))
        style = values.get("style")
        if style:
            self.inline.append((line, col0 + 1, style))
        if tag == "style":
            tag_text = self.get_starttag_text() or ""
            self.open_start = self._loc.offset(line, col0) + len(tag_text)

    def handle_endtag(self, tag: str) -> None:
        if tag == "style" and self.open_start is not None:
            line, col0 = self.getpos()
            self.blocks.append((self.open_start, self._loc.offset(line, col0)))
            self.open_start = None


def _sorted(rules: list[Rule]) -> tuple[Rule, ...]:
    return tuple(sorted(rules, key=lambda r: r.line))


def _blank_astro_frontmatter(source: str) -> str:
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
        source = _blank_astro_frontmatter(source)
    loc = _Locator(source)
    if path.suffix.lower() not in HTML_SUFFIXES:
        css_rules = _parse_block(_blank_comments(source), 0, loc)
        return Doc(rules=_sorted(css_rules), ctas=(), is_html=False)

    scanner = _HtmlScanner(loc)
    scanner.feed(source)
    scanner.close()
    if scanner.open_start is not None:
        scanner.blocks.append((scanner.open_start, len(source)))

    rules: list[Rule] = []
    for start, end in scanner.blocks:
        rules.extend(_parse_block(_blank_comments(source[start:end]), start, loc))
    rules.extend(_inline_rule(style, line, col) for line, col, style in scanner.inline)
    return Doc(rules=_sorted(rules), ctas=tuple(scanner.ctas), is_html=True)
