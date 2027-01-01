"""Parse inline web-lint ignore directives and report malformed ones."""

from __future__ import annotations

import re
from pathlib import Path

from web_lint.rules.model import Report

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


def parse_suppressions(path: Path, rep: Report) -> dict[int, set[str]]:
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
