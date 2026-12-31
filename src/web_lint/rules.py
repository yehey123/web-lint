"""Lint rules for web-lint: colour tokens, CTA styling, and the spacing scale."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from web_lint.color import contrast_ratio, oklch_lc, parse_color
from web_lint.config import is_dist_path, is_full_doc, load_config
from web_lint.css import Decl, Doc, load
from web_lint.html_scan import parse_html
from web_lint.models import Finding
from web_lint.rules_color_ext import check_color_ext
from web_lint.rules_dist_audit import check_dist_audit
from web_lint.rules_icons_nav import check_icons_nav
from web_lint.rules_layout import check_layout
from web_lint.rules_type_flow import check_type_flow

SPACING_SCALE_PX: tuple[float, ...] = (0.0, 4.0, 8.0, 16.0, 24.0, 32.0, 48.0)
_SPACING_SCALE_TEXT = ", ".join(f"{v:g}" for v in SPACING_SCALE_PX)
_MAX_SPACING_VALUES = 3
_MAX_VAR_DEPTH = 5

_NUMBER = r"[+-]?(?:\d+\.?\d*|\.\d+)"
_LEN_RE = re.compile(rf"(?<![\w.])({_NUMBER})(px|rem)(?![\w%])", re.IGNORECASE)
_LEN_FULL_RE = re.compile(rf"\s*({_NUMBER})(px|rem)\s*", re.IGNORECASE)
_PX_LITERAL_RE = re.compile(rf"(?<![\w.])({_NUMBER})px(?![\w%])", re.IGNORECASE)
_VAR_RE = re.compile(r"var\(\s*(--[\w-]+)\s*(?:,[^()]*)?\)")
_CTA_BG_RE = re.compile(r"var\(\s*--cta-bg\s*\)")
_MODE_RE = re.compile(r"\[data-mode=([\"'])(dark|light)\1\]", re.IGNORECASE)
_ATTR_RE = re.compile(r"\[[^\]]*\]")
_PRIMARY_CTA_RE = re.compile(r"data-cta=([\"'])primary\1", re.IGNORECASE)
_BUTTON_TAG_RE = re.compile(r"(?<![\w.#-])button(?![\w-])", re.IGNORECASE)
_BUTTON_CLASS_RE = re.compile(r"[.#][\w-]*?(?:btn|button)", re.IGNORECASE)
_CLASS_OR_ID_RE = re.compile(r"[.#][A-Za-z_-][\w-]*")
_COLOR_VALUE_RE = re.compile(r"\s*(?:#|rgba?\(|hsla?\(|oklch\()", re.IGNORECASE)
_BG_PROPS = frozenset({"background", "background-color"})
_BUTTON_FORBIDDEN_VALUES = frozenset({"var(--primary)", "var(--accent)", "var(--secondary)"})
_SPACING_PROPS = frozenset({"gap", "row-gap", "column-gap"})
_HEIGHT_PROPS = frozenset({"height", "min-height", "max-height"})
_CONTRAST_PAIRS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("--ink", ("--bg", "--surface")),
    ("--muted", ("--bg", "--surface")),
    ("--primary-ink", ("--primary",)),
    ("--secondary-ink", ("--secondary",)),
)


def _px_of(number: str, unit: str) -> float:
    value = float(number)
    return value * 16.0 if unit.lower() == "rem" else value


def _single_px(text: str) -> float | None:
    """Return the signed px value when *text* is exactly one px or rem length."""
    match = _LEN_FULL_RE.fullmatch(text)
    return _px_of(match.group(1), match.group(2)) if match else None


def _lengths(text: str) -> list[tuple[str, float]]:
    """Return (literal, signed px) for every px or rem length in *text*."""
    return [(m.group(0), _px_of(m.group(1), m.group(2))) for m in _LEN_RE.finditer(text)]


def _on_scale(px: float) -> bool:
    return any(abs(px - scale) < 1e-9 for scale in SPACING_SCALE_PX)


def _is_spacing(prop: str) -> bool:
    return prop in _SPACING_PROPS or prop.startswith(("margin", "padding"))


def _strip_vars(text: str) -> str:
    return _VAR_RE.sub(" ", text)


def _resolve(text: str, root: dict[str, Decl], depth: int = 0) -> str:
    """Replace var(--name) with its :root value, recursively, where one exists."""
    if depth >= _MAX_VAR_DEPTH:
        return text

    def _sub(match: re.Match[str]) -> str:
        target = root.get(match.group(1))
        if target is None:
            return match.group(0)
        return _resolve(target.value, root, depth + 1)

    return _VAR_RE.sub(_sub, text)


def _squash(text: str) -> str:
    return re.sub(r"\s+", "", text).lower()


def _is_button(part: str) -> bool:
    return bool(_BUTTON_TAG_RE.search(part) or _BUTTON_CLASS_RE.search(part))


def _shorthand_bottom_px(text: str) -> float | None:
    """Return the bottom component of a margin shorthand (1 to 4 values), or None."""
    tokens = text.split()
    index = {1: 0, 2: 0, 3: 2, 4: 2}.get(len(tokens))
    if index is None:
        return None
    return _single_px(tokens[index])


def _color(decl: Decl, root: dict[str, Decl]) -> tuple[float, float, float] | None:
    return parse_color(_resolve(decl.value, root))


def _merge(decls: tuple[Decl, ...]) -> dict[str, Decl]:
    """Collapse declarations by property name; the last one wins."""
    return {d.prop: d for d in decls}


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
class _Model:
    root: dict[str, Decl]
    modes: dict[str, _ModeScope]
    variants: list[_Variant]


class _Report:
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


def _scan(doc: Doc) -> _Model:
    model = _Model(root={}, modes={}, variants=[])
    for rule in doc.rules:
        if rule.selector == "[inline]":
            continue
        own = _merge(rule.decls)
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


def _base_tokens(model: _Model, mode: str) -> dict[str, Decl]:
    """Mode base tokens with :root as the fallback."""
    scope = model.modes.get(mode)
    own = scope.base_own if scope is not None else {}
    return {**model.root, **own}


def _check_clr005_pair(
    mode: str,
    fg_name: str,
    fg_decl: Decl,
    bg_name: str,
    tokens: dict[str, Decl],
    root: dict[str, Decl],
    rep: _Report,
) -> None:
    fg = _color(fg_decl, root)
    bg_decl = tokens.get(bg_name)
    if fg is None or bg_decl is None:
        return
    bg = _color(bg_decl, root)
    if bg is None:
        return
    ratio = contrast_ratio(fg, bg)
    if ratio < 4.5:
        rep.add(
            fg_decl.line,
            fg_decl.col,
            "CLR005",
            f"{fg_name} on {bg_name} contrast is {ratio:.2f} in {mode} base; minimum is 4.50",
        )


def _check_clr005(model: _Model, rep: _Report) -> None:
    for mode in model.modes:
        tokens = _base_tokens(model, mode)
        for fg_name, bg_names in _CONTRAST_PAIRS:
            fg_decl = tokens.get(fg_name)
            if fg_decl is None:
                continue
            for bg_name in bg_names:
                _check_clr005_pair(mode, fg_name, fg_decl, bg_name, tokens, model.root, rep)


def _check_clr009(model: _Model, rep: _Report) -> None:
    dark = model.modes.get("dark")
    light = model.modes.get("light")
    if dark is None or light is None:
        return
    for src, other, label in (
        (dark.base_own, light.base_own, "dark"),
        (light.base_own, dark.base_own, "light"),
    ):
        for name, decl in src.items():
            if name.startswith("--") and _COLOR_VALUE_RE.match(decl.value) and name not in other:
                rep.add(
                    decl.line,
                    decl.col,
                    "CLR009",
                    f"{name} is a colour in the {label} base but is not declared in the other base",
                )
    dark_bg = dark.base_own.get("--bg")
    light_bg = light.base_own.get("--bg")
    if dark_bg is None or light_bg is None:
        return
    dark_rgb = parse_color(dark_bg.value)
    light_rgb = parse_color(light_bg.value)
    if dark_rgb is None or light_rgb is None:
        return
    dark_l = oklch_lc(dark_rgb)[0]
    light_l = oklch_lc(light_rgb)[0]
    if dark_l >= light_l:
        rep.add(
            dark_bg.line,
            dark_bg.col,
            "CLR009",
            f"dark --bg lightness is {dark_l:.3f}; must be below light --bg lightness "
            f"{light_l:.3f}",
        )


def _check_clr010(model: _Model, rep: _Report) -> None:
    for mode in model.modes:
        tokens = _base_tokens(model, mode)
        for name in ("--bg", "--surface"):
            decl = tokens.get(name)
            if decl is None:
                continue
            rgb = _color(decl, model.root)
            if rgb is None:
                continue
            chroma = oklch_lc(rgb)[1]
            if chroma > 0.015:
                rep.add(
                    decl.line,
                    decl.col,
                    "CLR010",
                    f"{name} chroma is {chroma:.4f} in {mode} base; maximum is 0.015",
                )


def _check_clr011(model: _Model, rep: _Report) -> None:
    for mode, scope in model.modes.items():
        scheme = scope.base_own.get("color-scheme")
        if scheme is None:
            rep.add(
                scope.base_line,
                1,
                "CLR011",
                f"{mode} base must declare color-scheme: {mode}",
            )
        elif scheme.value.lower() != mode:
            rep.add(
                scheme.line,
                scheme.col,
                "CLR011",
                f"{mode} base declares color-scheme: {scheme.value}; must be {mode}",
            )


def _check_clr012(doc: Doc, model: _Model, rep: _Report) -> None:
    for rule in doc.rules:
        for decl in rule.decls:
            if "gradient(" in decl.value.lower():
                rep.add(
                    decl.line,
                    decl.col,
                    "CLR012",
                    f"gradient() is not allowed; {decl.prop} uses one",
                )
    if "dark" not in model.modes:
        return
    tokens = _base_tokens(model, "dark")
    for name in ("--primary", "--accent"):
        token = tokens.get(name)
        if token is None:
            continue
        rgb = _color(token, model.root)
        if rgb is None:
            continue
        chroma = oklch_lc(rgb)[1]
        if chroma > 0.10:
            rep.add(
                token.line,
                token.col,
                "CLR012",
                f"dark {name} chroma is {chroma:.4f}; maximum is 0.10",
            )


def _check_cta_surface(
    bg_decl: Decl,
    bg: tuple[float, float, float],
    lightness: float,
    surface_decl: Decl | None,
    root: dict[str, Decl],
    label: str,
    rep: _Report,
) -> None:
    if surface_decl is None:
        return
    surface = _color(surface_decl, root)
    if surface is None:
        return
    delta = abs(lightness - oklch_lc(surface)[0])
    if delta < 0.35:
        rep.add(
            bg_decl.line,
            bg_decl.col,
            "CTA001",
            f"{label} --cta-bg lightness differs from --surface by {delta:.3f}; minimum is 0.350",
        )
    ratio = contrast_ratio(bg, surface)
    if ratio < 3.0:
        rep.add(
            bg_decl.line,
            bg_decl.col,
            "CTA001",
            f"{label} --cta-bg contrast against --surface is {ratio:.2f}; minimum is 3.00",
        )


def _check_cta_tokens(
    tokens: dict[str, Decl],
    own: dict[str, Decl],
    root: dict[str, Decl],
    label: str,
    rep: _Report,
) -> None:
    bg_decl = own["--cta-bg"]
    bg = _color(bg_decl, root)
    if bg is None:
        return
    lightness, chroma = oklch_lc(bg)
    if chroma < 0.09:
        rep.add(
            bg_decl.line,
            bg_decl.col,
            "CTA001",
            f"{label} --cta-bg chroma is {chroma:.4f}; minimum is 0.09",
        )
    _check_cta_surface(bg_decl, bg, lightness, tokens.get("--surface"), root, label, rep)
    ink_decl = tokens.get("--cta-ink")
    ink = _color(ink_decl, root) if ink_decl is not None else None
    if ink is not None:
        ratio = contrast_ratio(ink, bg)
        if ratio < 4.5:
            rep.add(
                bg_decl.line,
                bg_decl.col,
                "CTA001",
                f"{label} --cta-ink on --cta-bg contrast is {ratio:.2f}; minimum is 4.50",
            )


def _check_cta001(model: _Model, rep: _Report) -> None:
    for mode, scope in model.modes.items():
        if "--cta-bg" in scope.base_own:
            _check_cta_tokens(
                _base_tokens(model, mode), scope.base_own, model.root, f"{mode} base", rep
            )
    for variant in model.variants:
        if "--cta-bg" in variant.own:
            tokens = {**_base_tokens(model, variant.mode), **variant.own}
            _check_cta_tokens(tokens, variant.own, model.root, f"{variant.mode} variant", rep)


def _check_cta002(doc: Doc, rep: _Report) -> None:
    for rule in doc.rules:
        parts = [p.strip() for p in rule.selector.split(",")]
        primary_here = bool(_PRIMARY_CTA_RE.search(rule.selector))
        targets_button = any(_is_button(p) for p in parts)
        for decl in rule.decls:
            if decl.prop not in _BG_PROPS:
                continue
            if _CTA_BG_RE.search(decl.value) and not all(_PRIMARY_CTA_RE.search(p) for p in parts):
                rep.add(
                    decl.line,
                    decl.col,
                    "CTA002",
                    f"var(--cta-bg) in {decl.prop} is only allowed where every selector has "
                    f'data-cta="primary"; selector is {rule.selector}',
                )
            if (
                targets_button
                and not primary_here
                and _squash(decl.value) in _BUTTON_FORBIDDEN_VALUES
            ):
                rep.add(
                    decl.line,
                    decl.col,
                    "CTA002",
                    f'button {decl.prop} is {decl.value}; only data-cta="primary" may fill '
                    "buttons with a brand colour",
                )


def _check_cta003(doc: Doc, rep: _Report) -> None:
    if not doc.is_html:
        return
    for line, col in doc.ctas[1:]:
        rep.add(
            line,
            col,
            "CTA003",
            f'extra data-cta="primary" element; a document may have one (found {len(doc.ctas)})',
        )


def _check_spc001(doc: Doc, root: dict[str, Decl], rep: _Report) -> None:
    for rule in doc.rules:
        for decl in rule.decls:
            if not _is_spacing(decl.prop):
                continue
            for literal, px in _lengths(_strip_vars(_resolve(decl.value, root))):
                if not _on_scale(abs(px)):
                    rep.add(
                        decl.line,
                        decl.col,
                        "SPC001",
                        f"{decl.prop} {literal} is {abs(px):g}px, off the spacing scale; "
                        f"allowed px values are {_SPACING_SCALE_TEXT}",
                    )


def _root_length(root: dict[str, Decl], name: str) -> tuple[Decl, float] | None:
    decl = root.get(name)
    if decl is None:
        return None
    px = _single_px(_resolve(decl.value, root))
    return None if px is None else (decl, px)


def _check_spc002(model: _Model, rep: _Report) -> None:
    tight = _root_length(model.root, "--space-tight")
    default = _root_length(model.root, "--space-default")
    section = _root_length(model.root, "--space-section")
    if tight is not None and default is not None and default[1] < 2 * tight[1]:
        rep.add(
            default[0].line,
            default[0].col,
            "SPC002",
            f"--space-default is {default[1]:g}px; must be at least 2 x --space-tight "
            f"({2 * tight[1]:g}px)",
        )
    if default is not None and section is not None and section[1] < 2 * default[1]:
        rep.add(
            section[0].line,
            section[0].col,
            "SPC002",
            f"--space-section is {section[1]:g}px; must be at least 2 x --space-default "
            f"({2 * default[1]:g}px)",
        )


def _record_spc003_decl(
    key: str,
    decl: Decl,
    values: set[float],
    root: dict[str, Decl],
    rep: _Report,
) -> None:
    for _literal, px in _lengths(_strip_vars(_resolve(decl.value, root))):
        value = round(abs(px), 6)
        if value == 0 or value in values:
            continue
        values.add(value)
        if len(values) == _MAX_SPACING_VALUES + 1:
            rep.add(
                decl.line,
                decl.col,
                "SPC003",
                f"{key} uses {len(values)} distinct non-zero spacing values; limit is "
                f"{_MAX_SPACING_VALUES} (new value {value:g}px)",
            )


def _check_spc003(doc: Doc, root: dict[str, Decl], rep: _Report) -> None:
    groups: dict[str, set[float]] = {}
    for rule in doc.rules:
        if rule.selector == "[inline]":
            continue
        found = _CLASS_OR_ID_RE.search(rule.selector.split(",")[0])
        if found is None:
            continue
        key = found.group(0)
        values = groups.setdefault(key, set())
        for decl in rule.decls:
            if _is_spacing(decl.prop):
                _record_spc003_decl(key, decl, values, root, rep)


def _extract_font_and_margin(
    decls: tuple[Decl, ...], root: dict[str, Decl]
) -> tuple[float | None, float | None, Decl | None]:
    font_px: float | None = None
    margin_px: float | None = None
    margin_decl: Decl | None = None
    for decl in decls:
        if decl.prop == "font-size":
            font_px = _single_px(_resolve(decl.value, root))
        elif decl.prop == "margin-bottom":
            margin_decl = decl
            margin_px = _single_px(_resolve(decl.value, root))
        elif decl.prop == "margin":
            margin_decl = decl
            margin_px = _shorthand_bottom_px(_resolve(decl.value, root))
    return font_px, margin_px, margin_decl


def _check_spc004(doc: Doc, root: dict[str, Decl], rep: _Report) -> None:
    for rule in doc.rules:
        font_px, margin_px, margin_decl = _extract_font_and_margin(rule.decls, root)
        if font_px is None or margin_px is None or margin_decl is None:
            continue
        if margin_px == 0 or font_px < 20:
            continue
        if margin_px < 0.75 * font_px:
            rep.add(
                margin_decl.line,
                margin_decl.col,
                "SPC004",
                f"margin-bottom is {margin_px:g}px with font-size {font_px:g}px; minimum is "
                f"0.75 x font-size ({0.75 * font_px:g}px)",
            )


def _check_spc005(doc: Doc, root: dict[str, Decl], rep: _Report) -> None:
    for rule in doc.rules:
        for decl in rule.decls:
            if decl.prop not in _HEIGHT_PROPS:
                continue
            for match in _PX_LITERAL_RE.finditer(_strip_vars(_resolve(decl.value, root))):
                value = float(match.group(1))
                if value >= 16 and value % 4 != 0:
                    rep.add(
                        decl.line,
                        decl.col,
                        "SPC005",
                        f"{decl.prop} {match.group(0)} is not a multiple of 4; literals of "
                        "16px and above must be",
                    )


_COMMENT_DIRECTIVE_RE = re.compile(r"<!--(.*?)-->|/\*(.*?)\*/", re.DOTALL)
_IGNORE_PREFIX_RE = re.compile(r"web-lint\s*:\s*ignore\b", re.IGNORECASE)
_IGNORE_VALID_RE = re.compile(
    r"^\s*web-lint\s*:\s*ignore\s*\[([^\]]+)\]\s*--\s*(.+?)\s*$",
    re.IGNORECASE | re.DOTALL,
)


def _next_non_blank_line(lines: list[str], start_line: int) -> int:
    for idx in range(start_line, len(lines)):
        if lines[idx].strip():
            return idx + 1
    return start_line


def _parse_suppressions(path: Path, rep: _Report) -> dict[int, set[str]]:
    """Parse inline web-lint: ignore[RULE1,RULE2] -- reason comments."""
    source = path.read_text(encoding="utf-8", errors="replace")
    lines = source.splitlines()
    suppressed: dict[int, set[str]] = {}
    for match in _COMMENT_DIRECTIVE_RE.finditer(source):
        body = match.group(1) if match.group(1) is not None else match.group(2)
        if not _IGNORE_PREFIX_RE.search(body):
            continue
        start_offset = match.start()
        line = source.count("\n", 0, start_offset) + 1
        col = start_offset - source.rfind("\n", 0, start_offset)
        valid = _IGNORE_VALID_RE.match(body)
        if valid is None:
            rep.add(
                line,
                col,
                "SUPP001",
                "malformed ignore directive; expected web-lint: ignore[RULE,...] -- reason",
            )
            continue
        rules = {r.strip().upper() for r in valid.group(1).split(",") if r.strip()}
        reason = valid.group(2).strip()
        if not rules or not reason:
            rep.add(
                line,
                col,
                "SUPP001",
                "malformed ignore directive; expected non-empty rule list and reason",
            )
            continue
        suppressed.setdefault(line, set()).update(rules)
        target_line = _next_non_blank_line(lines, line)
        suppressed.setdefault(target_line, set()).update(rules)
    return suppressed


def check_file(path: Path) -> list[Finding]:
    """Return lint findings for *path*, sorted by line, col, and rule."""
    doc = load(path)
    model = _scan(doc)
    rep = _Report(str(path))
    _check_clr005(model, rep)
    _check_clr009(model, rep)
    _check_clr010(model, rep)
    _check_clr011(model, rep)
    _check_clr012(doc, model, rep)
    _check_cta001(model, rep)
    _check_cta002(doc, rep)
    _check_cta003(doc, rep)
    _check_spc001(doc, model.root, rep)
    _check_spc002(model, rep)
    _check_spc003(doc, model.root, rep)
    _check_spc004(doc, model.root, rep)
    _check_spc005(doc, model.root, rep)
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
    suppressed = _parse_suppressions(path, rep)
    filtered = [
        f
        for f in rep.findings
        if f.rule == "SUPP001" or f.rule.upper() not in suppressed.get(f.line, set())
    ]
    return sorted(filtered, key=lambda f: (f.line, f.col, f.rule))
