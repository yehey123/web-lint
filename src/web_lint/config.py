"""Optional web-lint.toml configuration loading."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

CONFIG_NAME = "web-lint.toml"
MARKER_NAME = ".web-lint"


@dataclass(frozen=True, slots=True)
class LintConfig:
    """Configuration loaded from web-lint.toml (or defaults)."""

    mode: str = "auto"
    nav_priority: dict[str, int] = field(default_factory=dict)
    forbidden_phrases: tuple[str, ...] = ()
    max_js_bytes: int = 16384
    max_css_bytes: int = 65536
    max_image_bytes: int = 256000
    allow_noindex: bool = False
    require_primary_cta: bool = False


def _find_config_file(path: Path) -> Path | None:
    cur = path.parent if path.is_file() or not path.exists() else path
    for parent in (cur, *cur.parents):
        candidate = parent / CONFIG_NAME
        if candidate.is_file():
            return candidate
        if (parent / MARKER_NAME).exists():
            break
    return None


def load_config(path: Path) -> LintConfig:
    """Load web-lint.toml walking up from *path* to the .web-lint marker."""
    cfg_path = _find_config_file(path)
    if cfg_path is None:
        return LintConfig()
    try:
        data = tomllib.loads(cfg_path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return LintConfig()
    raw_nav = data.get("nav_priority", {})
    nav_priority = {str(k): int(v) for k, v in raw_nav.items()} if isinstance(raw_nav, dict) else {}
    raw_phrases = data.get("forbidden_phrases", [])
    phrases = tuple(str(x) for x in raw_phrases) if isinstance(raw_phrases, list) else ()
    return LintConfig(
        mode=str(data.get("mode", "auto")),
        nav_priority=nav_priority,
        forbidden_phrases=phrases,
        max_js_bytes=int(data.get("max_js_bytes", 16384)),
        max_css_bytes=int(data.get("max_css_bytes", 65536)),
        max_image_bytes=int(data.get("max_image_bytes", 256000)),
        allow_noindex=bool(data.get("allow_noindex", False)),
        require_primary_cta=bool(data.get("require_primary_cta", False)),
    )


def is_dist_path(path: Path, config: LintConfig) -> bool:
    """Return True when *path* is inside a dist/ directory or config mode is dist."""
    return config.mode == "dist" or "dist" in path.parts


def is_full_doc(text: str) -> bool:
    """Return True when HTML *text* represents a full document."""
    lower = text.lower()
    return "<!doctype" in lower or "<html" in lower
