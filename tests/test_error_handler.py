"""Parameter-layer error contract for ``--json`` (ORF#156).

Click rejects bad arguments before the command body runs, so without a
group-level boundary ``--json`` produced rc=2 with zero bytes on stdout. The
tests pin the envelope and the rc semantics from
``docs/rules/conversion-contract.md`` R3: 2 = usage/parameter error,
1 = runtime error.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from orf.cli import main


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()


def test_json_usage_error_missing_input(runner: CliRunner, tmp_path: Path) -> None:
    missing = tmp_path / "nope.md"

    result = runner.invoke(
        main,
        ["apply-md", str(missing), "-t", "docx", "--json"],
    )

    assert result.exit_code == 2, result.output
    payload = json.loads(result.stdout)
    assert payload["success"] is False
    error = payload["errors"][0]
    assert error["code"] == "USAGE_ERROR"
    assert "does not exist" in error["message"]
    assert "检查路径是否存在" in error["hint"]


def test_json_usage_error_bad_choice(runner: CliRunner, tmp_path: Path) -> None:
    md = tmp_path / "in.md"
    md.write_text("# Hello\n", encoding="utf-8")

    result = runner.invoke(main, ["apply-md", str(md), "-t", "zzz", "--json"])

    assert result.exit_code == 2, result.output
    payload = json.loads(result.stdout)
    assert payload["success"] is False
    error = payload["errors"][0]
    assert error["code"] == "USAGE_ERROR"
    assert "zzz" in error["message"]
    # The hint is derived from click's Choice, not a second hard-coded list.
    assert "docx" in error["hint"]
    assert "auto" in error["hint"]


def test_json_usage_error_keeps_stderr_message(
    runner: CliRunner, tmp_path: Path
) -> None:
    """``--json`` keeps click's original wording on stderr (ORF#156)."""
    md = tmp_path / "in.md"
    md.write_text("# Hello\n", encoding="utf-8")

    result = runner.invoke(main, ["apply-md", str(md), "-t", "zzz", "--json"])

    assert result.exit_code == 2, result.output
    assert "Invalid value for" in result.stderr
    assert "USAGE_ERROR" in result.stdout


def test_usage_error_without_json_keeps_click_output(
    runner: CliRunner, tmp_path: Path
) -> None:
    """Non-``--json`` invocations must keep click's default output."""
    missing = tmp_path / "nope.md"

    result = runner.invoke(main, ["apply-md", str(missing), "-t", "docx"])

    assert result.exit_code == 2
    assert "does not exist" in result.output
    assert "USAGE_ERROR" not in result.output


def test_unknown_subcommand_plain_mode_emits_fix_hint(runner: CliRunner) -> None:
    result = runner.invoke(main, ["no-such-subcommand"])

    assert result.exit_code == 2, result.output
    assert "No such command" in result.output
    assert "提示:" in result.stderr
    assert "orf --help" in result.stderr


def test_unknown_subcommand_json_mode_unchanged(runner: CliRunner) -> None:
    result = runner.invoke(main, ["no-such-subcommand", "--json"])

    assert result.exit_code == 2, result.output
    payload = json.loads(result.stdout)
    assert payload["success"] is False
    error = payload["errors"][0]
    assert error["code"] == "USAGE_ERROR"
    assert error["hint"] == "命令不存在；运行 orf --help 查看可用命令"
    assert error["fix_hint"]
