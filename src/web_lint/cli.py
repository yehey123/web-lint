"""CLI, file collection, reporters, and Claude/agy PostToolUse hook for web-lint."""

from __future__ import annotations

import argparse
import fnmatch
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from web_lint.config import MARKER_NAME
from web_lint.css import is_supported_file
from web_lint.models import Finding
from web_lint.rules import check_file

_MAX_HOOK_LINES = 30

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


def _is_marked(path: Path) -> bool:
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
        if _is_marked(resolved):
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
            if is_supported_file(resolved) and _is_marked(resolved):
                found.add(resolved)
        elif resolved.is_dir():
            found.update(_collect_dir(resolved))
    return sorted(found)


def _changed_files_from_git(repo_root: Path, ref: str) -> set[Path]:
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


def _rel(path_str: str, root: Path) -> str:
    p = Path(path_str)
    try:
        return p.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return p.as_posix()


def _format_findings(findings: list[Finding], root: Path, fmt: str) -> str:
    if fmt == "json":
        payload = [
            {
                "file": _rel(f.file_path, root),
                "line": f.line,
                "col": f.col,
                "rule": f.rule,
                "severity": f.severity,
                "message": f.message,
            }
            for f in findings
        ]
        return json.dumps(payload, indent=2)

    if fmt == "github":
        rows: list[str] = []
        for f in findings:
            msg = f.message.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
            rows.append(
                f"::{f.severity} file={_rel(f.file_path, root)},"
                f"line={f.line},col={f.col},title={f.rule}::{msg}"
            )
        return "\n".join(rows)

    lines = [
        f"{_rel(f.file_path, root)}:{f.line}:{f.col} "
        f"[{'ERROR' if f.severity == 'error' else 'WARN'}] {f.rule} {f.message}"
        for f in findings
    ]
    n_err = sum(1 for f in findings if f.severity == "error")
    n_warn = sum(1 for f in findings if f.severity == "warning")
    lines.append(f"web-lint: {n_err} errors, {n_warn} warnings")
    return "\n".join(lines)


def _run_check(args: argparse.Namespace) -> int:
    root = args.root.resolve()
    raw_paths = [Path(p) for p in args.paths] if args.paths else [root]
    targets = [p if p.is_absolute() else (root / p) for p in raw_paths]
    files = collect_files(targets)

    if args.diff_ref:
        try:
            changed = _changed_files_from_git(root, args.diff_ref)
        except RuntimeError as exc:
            print(f"web-lint git diff error: {exc}", file=sys.stderr)
            return 2
        files = [f for f in files if f in changed]

    findings: list[Finding] = []
    for f in files:
        findings.extend(check_file(f))

    findings.sort(key=lambda x: (x.file_path, x.line, x.col, x.rule))
    if findings or args.fmt == "json":
        out = _format_findings(findings, root, args.fmt)
        if out:
            print(out)
    return 1 if findings else 0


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


def _hook_path(payload: dict[str, Any], agy: bool) -> str:
    if agy:
        tool_call = payload.get("toolCall", {})
        tool_args = tool_call.get("args", {}) if isinstance(tool_call, dict) else {}
        if not isinstance(tool_args, dict):
            return ""
        candidates = (tool_args.get("Path"), tool_args.get("path"), tool_args.get("file_path"))
        return str(next((c for c in candidates if c), ""))
    tool_input = payload.get("tool_input", {})
    return str(tool_input.get("file_path", "")) if isinstance(tool_input, dict) else ""


def _hook_silent(agy: bool) -> int:
    if agy:
        print("{}")
    return 0


def _parse_hook_payload() -> dict[str, Any] | None:
    raw = sys.stdin.read().strip()
    if not raw:
        return {}
    try:
        data: object = json.loads(raw)
    except json.JSONDecodeError as exc:
        print(f"web-lint hook invalid JSON: {exc}", file=sys.stderr)
        return None
    return data if isinstance(data, dict) else {}


def _run_hook(args: argparse.Namespace) -> int:
    payload = _parse_hook_payload()
    if payload is None:
        return 2
    if not payload:
        return 0

    target = args.target
    if target == "auto":
        target = "agy" if "toolCall" in payload else "claude"
    agy = target == "agy"

    if agy and payload.get("error"):
        return _hook_silent(agy)

    raw_path = _hook_path(payload, agy)
    file_path = Path(raw_path) if raw_path else None
    if file_path is None or not file_path.is_file() or not is_supported_file(file_path):
        return _hook_silent(agy)

    resolved = file_path.resolve()
    if not _is_marked(resolved):
        return _hook_silent(agy)

    findings = check_file(resolved)
    if not findings:
        return _hook_silent(agy)

    lines = [
        f"{resolved.name}:{f.line}:{f.col} "
        f"[{'ERROR' if f.severity == 'error' else 'WARN'}] {f.rule} {f.message}"
        for f in findings
    ]
    if len(lines) > _MAX_HOOK_LINES:
        extra = len(lines) - _MAX_HOOK_LINES
        lines = [*lines[:_MAX_HOOK_LINES], f"... ({extra} more findings truncated)"]
    msg = "web-lint violations:\n" + "\n".join(lines)
    if agy:
        print(json.dumps({"overwriteResult": msg}))
        return 0
    print(msg, file=sys.stderr)
    return 2


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for web-lint."""
    parser = argparse.ArgumentParser(prog="web-lint", description="Zero-dependency HTML/CSS linter")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_check = sub.add_parser("check", help="Check HTML and CSS files for lint violations")
    p_check.add_argument("paths", nargs="*", help="Files or directories to check")
    p_check.add_argument("--root", type=Path, default=Path.cwd(), help="Repository root")
    p_check.add_argument("--diff", dest="diff_ref", default=None, help="Check git diff against REF")
    p_check.add_argument(
        "--format",
        dest="fmt",
        choices=("text", "json", "github"),
        default="text",
        help="Output format",
    )

    p_hook = sub.add_parser("hook", help="Run as Claude Code or Antigravity PostToolUse hook")
    p_hook.add_argument(
        "--target",
        choices=("auto", "claude", "agy"),
        default="auto",
        help="Hook target protocol",
    )

    args = parser.parse_args(argv)
    if args.cmd == "check":
        return _run_check(args)
    if args.cmd == "hook":
        return _run_hook(args)
    return 2
