"""Tests for `orf doctor` (ORF#154) and the `orf version` subcommand (#141)."""

from __future__ import annotations

import json
import re

import pytest
from click.testing import CliRunner

from orf.cli import main
from orf.commands import doctor as doctor_mod


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()


@pytest.fixture
def healthy_host(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pin host-dependent probes so the test is portable.

    CI runners have pandoc + weasyprint but often no CJK fonts; the real
    probes are covered by their own tests below.
    """
    monkeypatch.setattr(doctor_mod, "_find_pandoc", lambda: "/usr/bin/pandoc")
    monkeypatch.setattr(doctor_mod, "_pandoc_version", lambda executable: "pandoc 3.1.11")
    monkeypatch.setattr(doctor_mod, "_pdf_engines", lambda: ["weasyprint"])
    monkeypatch.setattr(doctor_mod, "_cjk_font_names", lambda: ["Noto Sans CJK SC"])


def test_doctor_all_pass(runner: CliRunner, healthy_host: None) -> None:
    result = runner.invoke(main, ["doctor"])
    assert result.exit_code == 0, result.output
    assert "[PASS]" in result.output
    assert "[FAIL]" not in result.output


def test_doctor_json_contract(runner: CliRunner, healthy_host: None) -> None:
    result = runner.invoke(main, ["doctor", "--json"])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["schema"] == "orf-doctor/v1"
    assert payload["ok"] is True
    assert payload["degraded"] == []
    ids = {check["id"] for check in payload["checks"]}
    assert ids == {"python", "pandoc", "pdf-engine", "cjk-font", "temp-dir", "apply-md"}
    severities = {check["id"]: check["severity"] for check in payload["checks"]}
    assert severities == {
        "python": "required",
        "pandoc": "required",
        "pdf-engine": "optional",
        "cjk-font": "optional",
        "temp-dir": "required",
        "apply-md": "required",
    }
    for check in payload["checks"]:
        assert {"id", "severity", "status", "code", "detail", "remedy"} <= set(check)
        assert check["status"] in {"ok", "warn", "fail"}


def test_doctor_default_install_degrades_but_does_not_fail(
    runner: CliRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Default install has no weasyprint/TeX: md→pdf is unavailable, nothing is broken."""
    monkeypatch.setattr(doctor_mod, "_find_pandoc", lambda: "/usr/bin/pandoc")
    monkeypatch.setattr(doctor_mod, "_pandoc_version", lambda executable: "pandoc 3.1.11")
    monkeypatch.setattr(doctor_mod, "_pdf_engines", list)
    monkeypatch.setattr(doctor_mod, "_cjk_font_names", lambda: ["Noto Sans CJK SC"])

    result = runner.invoke(main, ["doctor", "--json"])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["ok"] is True
    assert payload["degraded"] == ["pdf-engine"]
    pdf = next(check for check in payload["checks"] if check["id"] == "pdf-engine")
    assert pdf["severity"] == "optional"
    assert pdf["status"] == "warn"
    assert "md->pdf" in pdf["detail"]
    assert "xliff->pdf" in pdf["detail"]
    assert pdf["detail"].isascii(), f"WARN detail must stay ASCII for Windows consoles: {pdf['detail']!r}"
    assert pdf["remedy"]

    human = runner.invoke(main, ["doctor"])
    assert human.exit_code == 0, human.output
    assert "[WARN] pdf-engine" in human.output
    assert "[FAIL]" not in human.output
    assert "degraded: pdf-engine" in human.output


def test_doctor_missing_cjk_font_warns(runner: CliRunner, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(doctor_mod, "_find_pandoc", lambda: "/usr/bin/pandoc")
    monkeypatch.setattr(doctor_mod, "_pandoc_version", lambda executable: "pandoc 3.1.11")
    monkeypatch.setattr(doctor_mod, "_pdf_engines", lambda: ["weasyprint"])
    monkeypatch.setattr(doctor_mod, "_cjk_font_names", list)

    result = runner.invoke(main, ["doctor", "--json"])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["ok"] is True
    assert payload["degraded"] == ["cjk-font"]
    cjk = next(check for check in payload["checks"] if check["id"] == "cjk-font")
    assert cjk["severity"] == "optional"
    assert cjk["status"] == "warn"
    assert "PDF" in cjk["detail"]
    assert cjk["remedy"]


def test_doctor_missing_pandoc_fails_with_remedy(
    runner: CliRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(doctor_mod.shutil, "which", lambda name: None)
    monkeypatch.setattr(doctor_mod, "_pypandoc_pandoc", lambda: None)
    # Keep the other host-dependent checks green so pandoc alone drives the rc.
    monkeypatch.setattr(doctor_mod, "_pdf_engines", lambda: ["weasyprint"])
    monkeypatch.setattr(doctor_mod, "_cjk_font_names", lambda: ["Noto Sans CJK SC"])

    result = runner.invoke(main, ["doctor"])
    assert result.exit_code == 1, result.output
    assert "[FAIL] pandoc" in result.output
    assert "pip install pypandoc-binary" in result.output
    assert "Traceback" not in result.output

    as_json = runner.invoke(main, ["doctor", "--json"])
    assert as_json.exit_code == 1, as_json.output
    payload = json.loads(as_json.output)
    assert payload["ok"] is False
    assert payload["degraded"] == []


def test_doctor_optional_probe_exception_warns_not_fails(
    runner: CliRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom() -> list[str]:
        raise RuntimeError("probe exploded")

    monkeypatch.setattr(doctor_mod, "_cjk_font_names", boom)

    result = runner.invoke(main, ["doctor"])
    assert result.exit_code == 0, result.output
    assert "[WARN] cjk-font" in result.output
    assert "probe exploded" in result.output
    assert "blocked:probe-error" not in result.output  # human output shows detail, not code
    assert "Traceback" not in result.output


def test_doctor_required_probe_exception_fails_without_traceback(
    runner: CliRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom() -> str:
        raise RuntimeError("probe exploded")

    monkeypatch.setattr(doctor_mod, "_find_pandoc", boom)

    result = runner.invoke(main, ["doctor"])
    assert result.exit_code == 1, result.output
    assert "[FAIL] pandoc" in result.output
    assert "probe exploded" in result.output
    assert "Traceback" not in result.output


def test_version_subcommand_matches_version_option(runner: CliRunner) -> None:
    subcommand = runner.invoke(main, ["version"])
    option = runner.invoke(main, ["--version"])
    assert subcommand.exit_code == 0, subcommand.output
    assert option.exit_code == 0, option.output
    assert subcommand.output.strip() == option.output.strip()


def test_version_subcommand_is_listed_in_help(runner: CliRunner) -> None:
    """#141 is about discoverability: `orf --help` must list the subcommand."""
    result = runner.invoke(main, ["--help"])
    assert result.exit_code == 0, result.output
    commands = result.output.split("Commands:", 1)[-1]
    assert re.search(r"^\s+version\s", commands, re.MULTILINE), result.output
