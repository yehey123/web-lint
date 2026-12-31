"""Tests for web_lint.cli. Expected values are derived from the spec by hand."""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import pytest

import web_lint.cli
from web_lint.cli import main
from web_lint.models import Finding


def _finding(path: Path) -> Finding:
    return Finding(
        file_path=str(path),
        line=3,
        col=5,
        rule="WEB001",
        severity="error",
        message="test finding",
    )


def _hook(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    payload: str,
    target: str,
) -> tuple[int, str, str]:
    monkeypatch.setattr(sys, "stdin", io.StringIO(payload))
    code = main(["hook", "--target", target])
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def _claude_payload(path: Path) -> str:
    return json.dumps({"tool_input": {"file_path": str(path)}})


def _agy_payload(path: Path) -> str:
    return json.dumps({"toolCall": {"args": {"Path": str(path)}}})


def test_check_clean_exits_zero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "a.css").write_text("p { color: red; }\n", encoding="utf-8")
    monkeypatch.setattr(web_lint.cli, "check_file", lambda path: [])
    assert main(["check", str(tmp_path), "--root", str(tmp_path)]) == 0


def test_check_findings_exit_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / ".web-lint").write_text("", encoding="utf-8")
    target = tmp_path / "a.html"
    target.write_text("<p>hi</p>\n", encoding="utf-8")
    monkeypatch.setattr(web_lint.cli, "check_file", lambda path: [_finding(path)])
    assert main(["check", str(target), "--root", str(tmp_path)]) == 1
    assert "WEB001" in capsys.readouterr().out


def test_hook_finding_exits_two_with_rule_on_stderr(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / ".web-lint").write_text("", encoding="utf-8")
    target = tmp_path / "a.css"
    target.write_text("p { color: red; }\n", encoding="utf-8")
    monkeypatch.setattr(web_lint.cli, "check_file", lambda path: [_finding(path)])
    code, out, err = _hook(monkeypatch, capsys, _claude_payload(target), "claude")
    assert code == 2
    assert "WEB001" in err
    assert out == ""


def test_hook_clean_exits_zero_silently(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / ".web-lint").write_text("", encoding="utf-8")
    target = tmp_path / "a.css"
    target.write_text("p { color: red; }\n", encoding="utf-8")
    monkeypatch.setattr(web_lint.cli, "check_file", lambda path: [])
    code, out, err = _hook(monkeypatch, capsys, _claude_payload(target), "claude")
    assert (code, out, err) == (0, "", "")


def test_hook_no_marker_is_silent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "a.css"
    target.write_text("p { color: red; }\n", encoding="utf-8")
    monkeypatch.setattr(web_lint.cli, "check_file", lambda path: [_finding(path)])
    code, out, err = _hook(monkeypatch, capsys, _claude_payload(target), "claude")
    assert (code, out, err) == (0, "", "")


def test_hook_glob_match_lints(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / ".web-lint").write_text("# only css\n*.css\n", encoding="utf-8")
    target = tmp_path / "a.css"
    target.write_text("p { color: red; }\n", encoding="utf-8")
    monkeypatch.setattr(web_lint.cli, "check_file", lambda path: [_finding(path)])
    code, _out, err = _hook(monkeypatch, capsys, _claude_payload(target), "claude")
    assert code == 2
    assert "WEB001" in err


def test_hook_glob_non_match_is_silent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / ".web-lint").write_text("*.html\n", encoding="utf-8")
    target = tmp_path / "a.css"
    target.write_text("p { color: red; }\n", encoding="utf-8")
    monkeypatch.setattr(web_lint.cli, "check_file", lambda path: [_finding(path)])
    code, out, err = _hook(monkeypatch, capsys, _claude_payload(target), "claude")
    assert (code, out, err) == (0, "", "")


def test_hook_nearest_marker_wins(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    sub = tmp_path / "sub"
    sub.mkdir()
    (tmp_path / ".web-lint").write_text("", encoding="utf-8")
    (sub / ".web-lint").write_text("*.html\n", encoding="utf-8")
    target = sub / "a.css"
    target.write_text("p { color: red; }\n", encoding="utf-8")
    monkeypatch.setattr(web_lint.cli, "check_file", lambda path: [_finding(path)])
    code, out, err = _hook(monkeypatch, capsys, _claude_payload(target), "claude")
    assert (code, out, err) == (0, "", "")


def test_agy_finding_emits_overwrite_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / ".web-lint").write_text("", encoding="utf-8")
    (tmp_path / ".web-lint").write_text("", encoding="utf-8")
    target = tmp_path / "a.html"
    target.write_text("<p>hi</p>\n", encoding="utf-8")
    monkeypatch.setattr(web_lint.cli, "check_file", lambda path: [_finding(path)])
    code, out, _err = _hook(monkeypatch, capsys, _agy_payload(target), "agy")
    assert code == 0
    assert "WEB001" in json.loads(out)["overwriteResult"]


def test_agy_clean_emits_empty_object(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / ".web-lint").write_text("", encoding="utf-8")
    (tmp_path / ".web-lint").write_text("", encoding="utf-8")
    target = tmp_path / "a.html"
    target.write_text("<p>hi</p>\n", encoding="utf-8")
    monkeypatch.setattr(web_lint.cli, "check_file", lambda path: [])
    code, out, _err = _hook(monkeypatch, capsys, _agy_payload(target), "agy")
    assert (code, out.strip()) == (0, "{}")


def test_hook_invalid_json_exits_two(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    code, _out, err = _hook(monkeypatch, capsys, "{not json", "claude")
    assert code == 2
    assert "invalid JSON" in err


def test_hook_unsupported_suffix_is_silent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / ".web-lint").write_text("", encoding="utf-8")
    target = tmp_path / "notes.txt"
    target.write_text("plain text\n", encoding="utf-8")
    monkeypatch.setattr(web_lint.cli, "check_file", lambda path: [_finding(path)])
    code, out, err = _hook(monkeypatch, capsys, _claude_payload(target), "claude")
    assert (code, out, err) == (0, "", "")


def test_check_skips_unmarked_files_and_lints_marked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    unmarked = tmp_path / "a.html"
    unmarked.write_text("<p>hi</p>\n", encoding="utf-8")
    monkeypatch.setattr(web_lint.cli, "check_file", lambda path: [_finding(path)])
    assert main(["check", str(unmarked), "--root", str(tmp_path)]) == 0
    (tmp_path / ".web-lint").write_text("", encoding="utf-8")
    assert main(["check", str(unmarked), "--root", str(tmp_path)]) == 1


def test_check_excludes_dist_in_parent_scan_but_allows_explicit_dist(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / ".web-lint").write_text("", encoding="utf-8")
    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()
    dist_file = dist_dir / "index.html"
    dist_file.write_text("<p>hi</p>\n", encoding="utf-8")
    monkeypatch.setattr(web_lint.cli, "check_file", lambda path: [_finding(path)])
    assert main(["check", str(tmp_path), "--root", str(tmp_path)]) == 0
    assert main(["check", str(dist_dir), "--root", str(tmp_path)]) == 1
