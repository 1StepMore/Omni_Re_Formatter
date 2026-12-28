"""§1.6 error contract: fix_hint / retryable on every ORF error object."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from orf.cli import main
from orf.cli_support import _error_item_to_dict
from orf.converters.base import ErrorDetail
from orf.errors_contract import FIX_HINTS, RETRYABLE, fix_hint_for


@pytest.mark.parametrize("code", sorted(FIX_HINTS))
def test_every_table_code_has_nonempty_hint_and_bool_retryable(code: str) -> None:
    hint, retryable = fix_hint_for(code)

    assert isinstance(hint, str) and hint.strip()
    assert isinstance(retryable, bool)


def test_tables_cover_the_same_codes() -> None:
    assert set(FIX_HINTS) == set(RETRYABLE)


def test_known_code_returns_table_values() -> None:
    hint, retryable = fix_hint_for("CONVERSION_ERROR")

    assert hint == FIX_HINTS["CONVERSION_ERROR"]
    assert retryable is RETRYABLE["CONVERSION_ERROR"]


def test_unknown_code_gets_nonempty_fallback() -> None:
    hint, retryable = fix_hint_for("SOME_UNKNOWN_CODE")

    assert isinstance(hint, str) and hint.strip()
    assert isinstance(retryable, bool)


def test_error_item_to_dict_adds_contract_fields() -> None:
    item = _error_item_to_dict(
        ErrorDetail(code="CONVERSION_ERROR", message="synthetic failure")
    )

    assert item["code"] == "CONVERSION_ERROR"
    assert item["message"] == "synthetic failure"
    assert item["recovery_strategy"] is None
    assert item["fix_hint"] == FIX_HINTS["CONVERSION_ERROR"]
    assert item["retryable"] is RETRYABLE["CONVERSION_ERROR"]


def test_error_item_to_dict_str_fallback_has_contract_fields() -> None:
    item = _error_item_to_dict("plain failure")

    assert item["code"] == "UNKNOWN"
    assert item["fix_hint"] == FIX_HINTS["UNKNOWN"]
    assert isinstance(item["retryable"], bool)


def test_cli_require_output_dir_json_has_fix_hint(tmp_path: Path) -> None:
    md = tmp_path / "in.md"
    md.write_text("# Hello\n", encoding="utf-8")
    out = tmp_path / "missing_dir" / "out.html"

    runner = CliRunner()
    result = runner.invoke(
        main,
        [
            "apply-md",
            str(md),
            "--target-format",
            "html",
            "-o",
            str(out),
            "--json",
        ],
        catch_exceptions=False,
    )

    assert result.exit_code != 0, result.stdout
    payload = json.loads(result.stdout)
    assert payload["success"] is False
    err = payload["errors"][0]
    assert err["code"] == "OUTPUT_DIR_MISSING"
    assert err["fix_hint"] == FIX_HINTS["OUTPUT_DIR_MISSING"]
    assert isinstance(err["retryable"], bool)
    assert err["recovery_strategy"] is None


def test_cli_usage_error_json_has_fix_hint() -> None:
    runner = CliRunner()
    result = runner.invoke(
        main,
        ["apply-md", "does-not-exist.md", "--target-format", "html", "--json"],
        catch_exceptions=False,
    )

    assert result.exit_code != 0, result.stdout
    payload = json.loads(result.stdout)
    err = payload["errors"][0]
    assert err["code"] == "USAGE_ERROR"
    assert err["hint"]
    assert err["fix_hint"] == FIX_HINTS["USAGE_ERROR"]
    assert isinstance(err["retryable"], bool)
