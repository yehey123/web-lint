"""CLI, file collection, reporters, and Claude/agy PostToolUse hook for web-lint."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from web_lint.css import is_supported_file
from web_lint.discovery import changed_files_from_git, collect_files, is_marked
from web_lint.models import Finding
from web_lint.rules import check_file

_MAX_HOOK_LINES = 30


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
            changed = changed_files_from_git(root, args.diff_ref)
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
    if not is_marked(resolved):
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
