"""Issue #138: failure-path error contract (§R3 JSON fallback, §R6 staged leak).

Both cases come from the truth-set run against the real CLI, not from unit
reasoning:

* a read-only output directory raised ``PermissionError`` through
  ``MD2DOCXConverter._extract_images_separately`` and the traceback replaced
  the ``--json`` body on stdout — an agent could not read ``errors[].code``;
* a target that is itself a directory failed at ``publish()`` with the staged
  temp sibling (``.r.<hash>.docx``) quoted in the user-facing message.

The assertions below pin the contract, not the implementation: stdout parses
as one JSON object with a code, and no staged name reaches the error text.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import pytest
from click.testing import CliRunner

from orf.cli import main

# ``temp_sibling_path`` = ``.<stem>.<16 lowercase hex><suffix>``.
_STAGED_RE = re.compile(r"\.[A-Za-z0-9_-]+\.[0-9a-f]{16}\b")


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()


@pytest.fixture(autouse=True)
def _isolated_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OMNI_CACHE_DIR", str(tmp_path / "omni_cache"))


def _deny_images_mkdir(monkeypatch: pytest.MonkeyPatch, images_dir: Path) -> None:
    """Emulate a read-only parent when permission bits are bypassed (root)."""
    real_mkdir = os.mkdir

    def _mkdir(path, *args, **kwargs):
        if Path(path) == images_dir:
            raise PermissionError(13, "Permission denied", str(path))
        return real_mkdir(path, *args, **kwargs)

    monkeypatch.setattr(os, "mkdir", _mkdir)


def test_apply_md_json_readonly_output_dir_is_structured(
    runner: CliRunner, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§R3: a PermissionError must still be one parseable failure object."""
    md = tmp_path / "in.md"
    md.write_text("# Hello\n", encoding="utf-8")
    out_dir = tmp_path / "readonly"
    out_dir.mkdir()
    out_dir.chmod(0o500)
    try:
        if os.access(out_dir, os.W_OK):
            # Root ignores the permission bits; inject the same OSError.
            _deny_images_mkdir(monkeypatch, out_dir / "images")

        result = runner.invoke(
            main,
            [
                "apply-md", str(md),
                "--target-format", "docx",
                "-o", str(out_dir / "r.docx"),
                "--json",
            ],
            catch_exceptions=False,
        )
    finally:
        out_dir.chmod(0o700)

    assert result.exit_code != 0, result.stdout
    payload = json.loads(result.stdout)
    assert payload["success"] is False
    assert payload["errors"], payload
    assert payload["errors"][0].get("code"), payload
    assert "Traceback" not in result.stdout
    assert "Permission denied" in payload["errors"][0]["message"]


def test_apply_md_json_uncaught_exception_is_structured(
    runner: CliRunner, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§R3: the CLI boundary turns any uncaught exception into JSON."""
    md = tmp_path / "in.md"
    md.write_text("# Hello\n", encoding="utf-8")
    output = tmp_path / "out.html"

    from orf.cli import MD2HTMLConverter

    def _boom(self, *_args, **_kwargs):
        raise RuntimeError("synthetic uncaught failure")

    monkeypatch.setattr(MD2HTMLConverter, "convert", _boom)

    result = runner.invoke(
        main,
        [
            "apply-md", str(md),
            "--target-format", "html",
            "-o", str(output),
            "--json",
        ],
        catch_exceptions=False,
    )

    assert result.exit_code != 0, result.stdout
    payload = json.loads(result.stdout)
    assert payload["success"] is False
    assert payload["errors"], payload
    assert payload["errors"][0].get("code"), payload
    assert "Traceback" not in result.stdout
    assert "synthetic uncaught failure" in payload["errors"][0]["message"]


def test_apply_md_target_directory_does_not_leak_staged_name(
    runner: CliRunner, tmp_path: Path
) -> None:
    """§R6: the publish failure names the user path, never the temp sibling."""
    md = tmp_path / "in.md"
    md.write_text("# Hello\n", encoding="utf-8")
    target = tmp_path / "dest_dir"
    target.mkdir()

    result = runner.invoke(
        main,
        [
            "apply-md", str(md),
            "--target-format", "html",
            "-o", str(target),
        ],
        catch_exceptions=False,
    )

    assert result.exit_code != 0, result.output
    message = result.output
    assert not _STAGED_RE.search(message), message
    assert ".r." not in message, message
    assert ".docx'" not in message, message
    assert "directory" in message.lower(), message
    assert str(target) in message, message
