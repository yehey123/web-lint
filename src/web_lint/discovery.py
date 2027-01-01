"""File discovery for web-lint: marker lookup, directory walks, and git diff scoping."""

from __future__ import annotations

import fnmatch
import subprocess
from pathlib import Path

from web_lint.config import MARKER_NAME
from web_lint.css import is_supported_file

_EXCLUDE = frozenset(
    {
        ".git",
        ".claude",
        "node_modules",
        ".venv",
        "venv",
        "__pycache__",
        ".next",
        "out",
        "dist",
        "build",
        "vendor",
        ".dart_tool",
        "public",
    }
)


def is_marked(path: Path) -> bool:
    marker = _find_marker(path)
    return marker is not None and _marker_allows(path, marker)


def _collect_dir(directory: Path) -> list[Path]:
    exclude = _EXCLUDE - {"dist"} if "dist" in directory.parts else _EXCLUDE
    matched: list[Path] = []
    for p in directory.rglob("*"):
        if not p.is_file() or not is_supported_file(p):
            continue
        rel_parts = p.relative_to(directory).parts
        if set(rel_parts) & exclude:
            continue
        resolved = p.resolve()
        if is_marked(resolved):
            matched.append(resolved)
    return matched


def collect_files(targets: list[Path]) -> list[Path]:
    """Recursively gather marked HTML, Astro, and CSS files under *targets*."""
    found: set[Path] = set()
    for t in targets:
        resolved = t.resolve()
        if not resolved.exists():
            continue
        if resolved.is_file():
            if is_supported_file(resolved) and is_marked(resolved):
                found.add(resolved)
        elif resolved.is_dir():
            found.update(_collect_dir(resolved))
    return sorted(found)


def changed_files_from_git(repo_root: Path, ref: str) -> set[Path]:
    proc = subprocess.run(
        ["git", "diff", "--name-only", ref, "--diff-filter=ACMR"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or f"git diff failed for {ref}")
    changed: set[Path] = set()
    for line in proc.stdout.splitlines():
        rel = line.strip()
        if rel:
            p = (repo_root / rel).resolve()
            if is_supported_file(p):
                changed.add(p)
    return changed


def _find_marker(file_path: Path) -> Path | None:
    """Return the nearest .web-lint marker in *file_path*'s directory or an ancestor."""
    for directory in (file_path.parent, *file_path.parent.parents):
        marker = directory / MARKER_NAME
        if marker.is_file():
            return marker
    return None


def _marker_allows(file_path: Path, marker: Path) -> bool:
    """Apply marker globs to *file_path*. An empty marker allows every supported file."""
    text = marker.read_text(encoding="utf-8", errors="replace")
    patterns = [
        s for s in (line.strip() for line in text.splitlines()) if s and not s.startswith("#")
    ]
    if not patterns:
        return True
    rel = file_path.relative_to(marker.parent).as_posix()
    return any(fnmatch.fnmatch(rel, pattern) for pattern in patterns)
