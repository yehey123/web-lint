"""Mode-scoped token model built from a parsed stylesheet, and the finding collector."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from web_lint.css_model import Decl, Doc
from web_lint.models import Finding
from web_lint.rules.values import merge

_MODE_RE = re.compile(r"\[data-mode=([\"'])(dark|light)\1\]", re.IGNORECASE)
_ATTR_RE = re.compile(r"\[[^\]]*\]")
_BUTTON_TAG_RE = re.compile(r"(?<![\w.#-])button(?![\w-])", re.IGNORECASE)
_BUTTON_CLASS_RE = re.compile(r"[.#][\w-]*?(?:btn|button)", re.IGNORECASE)


@dataclass
class _ModeScope:
    """Declarations of one mode base, e.g. [data-mode="dark"]. Merged across rules."""

    base_own: dict[str, Decl] = field(default_factory=dict)
    base_line: int = 0


@dataclass(frozen=True)
class _Variant:
    """One mode variant rule (extra attribute selectors beside data-mode)."""

    mode: str
    own: dict[str, Decl]


@dataclass
class Model:
    root: dict[str, Decl]
    modes: dict[str, _ModeScope]
    variants: list[_Variant]


class Report:
    def __init__(self, file_path: str) -> None:
        self.file_path = file_path
        self.findings: list[Finding] = []

    def add(self, line: int, col: int, rule: str, message: str) -> None:
        self.findings.append(
            Finding(
                file_path=self.file_path,
                line=line,
                col=col,
                rule=rule,
                severity="error",
                message=message,
            )
        )


def _classify_part(part: str) -> tuple[str, str] | None:
    """Return ("base" or "variant", mode) for a mode selector part, else None."""
    text = part.strip()
    mode_match = _MODE_RE.search(text)
    if mode_match is None:
        return None
    if re.search(r"[\s>+~]", _ATTR_RE.sub("", text)):
        return None
    kind = "base" if len(_ATTR_RE.findall(text)) == 1 else "variant"
    return kind, mode_match.group(2).lower()


def is_button(part: str) -> bool:
    return bool(_BUTTON_TAG_RE.search(part) or _BUTTON_CLASS_RE.search(part))


def scan(doc: Doc) -> Model:
    model = Model(root={}, modes={}, variants=[])
    for rule in doc.rules:
        if rule.selector == "[inline]":
            continue
        own = merge(rule.decls)
        parts = [p.strip() for p in rule.selector.split(",")]
        if any(p == ":root" for p in parts):
            model.root.update(own)
        for part in parts:
            classified = _classify_part(part)
            if classified is None:
                continue
            kind, mode = classified
            if kind == "base":
                scope = model.modes.setdefault(mode, _ModeScope(base_line=rule.line))
                scope.base_own.update(own)
            else:
                model.variants.append(_Variant(mode, own))
    return model


def base_tokens(model: Model, mode: str) -> dict[str, Decl]:
    """Mode base tokens with :root as the fallback."""
    scope = model.modes.get(mode)
    own = scope.base_own if scope is not None else {}
    return {**model.root, **own}
