"""Lightweight HTML element tree scanner for web-lint rules."""

from __future__ import annotations

from dataclasses import dataclass, field
from html.parser import HTMLParser

_VOID_TAGS = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)


@dataclass
class HtmlElement:
    """One parsed HTML element with position, attributes, and collected text."""

    tag: str
    attrs: dict[str, str]
    line: int
    col: int
    parent_tags: tuple[str, ...]
    parent_attrs: tuple[dict[str, str], ...]
    text_parts: list[str] = field(default_factory=list)
    children_tags: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        """Return concatenated inner text of this element and its descendants."""
        return "".join(self.text_parts)

    def has_class(self, name: str) -> bool:
        """Return True if *name* is in the element's class list."""
        return name in self.attrs.get("class", "").split()


@dataclass(frozen=True)
class HtmlDoc:
    """Parsed HTML document structure."""

    elements: tuple[HtmlElement, ...]
    ids: frozenset[str]
    raw_text: str


class _TreeParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.elements: list[HtmlElement] = []
        self.ids: set[str] = set()
        self._stack: list[HtmlElement] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        lower = tag.lower()
        attr_map = {k.lower(): (v if v is not None else "") for k, v in attrs}
        if "id" in attr_map and attr_map["id"]:
            self.ids.add(attr_map["id"])
        line, col0 = self.getpos()
        parent_tags = tuple(el.tag for el in self._stack)
        parent_attrs = tuple(el.attrs for el in self._stack)
        el = HtmlElement(
            tag=lower,
            attrs=attr_map,
            line=line,
            col=col0 + 1,
            parent_tags=parent_tags,
            parent_attrs=parent_attrs,
        )
        if self._stack:
            self._stack[-1].children_tags.append(lower)
        self.elements.append(el)
        if lower not in _VOID_TAGS:
            self._stack.append(el)

    def handle_endtag(self, tag: str) -> None:
        lower = tag.lower()
        for idx in range(len(self._stack) - 1, -1, -1):
            if self._stack[idx].tag == lower:
                del self._stack[idx:]
                break

    def handle_data(self, data: str) -> None:
        for el in self._stack:
            if el.tag not in ("script", "style") or el is self._stack[-1]:
                el.text_parts.append(data)


def parse_html(text: str) -> HtmlDoc:
    """Parse HTML *text* into an HtmlDoc."""
    parser = _TreeParser()
    parser.feed(text)
    parser.close()
    return HtmlDoc(
        elements=tuple(parser.elements),
        ids=frozenset(parser.ids),
        raw_text=text,
    )
