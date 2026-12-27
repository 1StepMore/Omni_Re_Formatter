"""ORF#122: a conversion that produced no artifact must never exit 0.

The P0 defect: `orf apply-md` / `apply-xliff` printed ``Created <path>`` and
exited 0 even though the converter wrote nothing (e.g. a pandoc wrapper that
exits 0 without output, or a subprocess failure a caller swallowed).

These tests put a fake ``pandoc`` at the front of ``PATH`` and drive the real
CLI in a subprocess, so they exercise the exact user-visible contract
(exit code + stderr + absence of ``Created``), not just a unit path.
"""
from __future__ import annotations

import json
import os
import shlex
import stat
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from orf.channels.md2docx import MD2DOCXConverter
from orf.channels.md2pptx import MD2PPTXConverter
from orf.converters.base import ConversionResult

_ORF_ROOT = Path(__file__).resolve().parents[1]
_ORF_SRC = _ORF_ROOT / "src"
_MISSING_OUTPUT_MARKER = "converter produced no artifact"

pytestmark = pytest.mark.skipif(
    sys.platform == "win32",
    reason="fake pandoc is a POSIX shell script; Windows is covered by unit tests",
)


def _write_fake_pandoc(bin_dir: Path, exit_code: int) -> Path:
    """Create a `pandoc` executable that records the call, then exits.

    The sentinel matters: without it, a broken PATH injection silently lets the
    *real* pandoc run, and the assertions below then read as product failures
    instead of fixture failures (ORF#136).
    """
    bin_dir.mkdir(parents=True, exist_ok=True)
    fake = bin_dir / "pandoc"
    fake.write_text(
        "#!/bin/sh\n"
        f"echo called >> {shlex.quote(str(bin_dir / 'pandoc.called'))}\n"
        f"exit {exit_code}\n",
        encoding="utf-8",
    )
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return fake


def _cli_env(fake_bin: Path) -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(_ORF_SRC) + (
        os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else ""
    )
    env["PATH"] = str(fake_bin) + os.pathsep + env.get("PATH", "")
    # ORF#136: these cases drive a real pandoc-failure path through a fake
    # binary on PATH. The suite's CI job exports OMNI_TEST_FAKE_PANDOC=1 to
    # short-circuit external tools, which monkey-patches subprocess.run into a
    # *successful* stub — the failure we assert on can then never happen and
    # the case reads as a product bug (it is a fixture/environment clash).
    env.pop("OMNI_TEST_FAKE_PANDOC", None)
    env.setdefault("ORF_MCP_ALLOWED_DIRS", "/tmp")
    return env


def _run_apply_md(
    tmp_path: Path, fake_bin: Path, source: Path, output: Path, *extra: str
) -> subprocess.CompletedProcess[str]:
    env = _cli_env(fake_bin)
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "orf",
            "apply-md",
            str(source),
            "-o",
            str(output),
            "--target-format",
            "docx",
            "--no-cache",
            *extra,
        ],
        capture_output=True,
        text=True,
        check=False,
        env=env,
        timeout=120,
    )
    # Prove the fake binary was the pandoc that ran. Otherwise the real
    # pandoc's success would surface as a product failure (ORF#136).
    assert (fake_bin / "pandoc.called").exists(), (
        "fake pandoc was never executed; PATH injection ineffective "
        f"(PATH[0]={env['PATH'].split(os.pathsep)[0]})"
    )
    return proc


@pytest.fixture
def markdown_input(tmp_path: Path) -> Path:
    md = tmp_path / "input.md"
    md.write_text("# Title\n\nSome body text.\n", encoding="utf-8")
    return md


@pytest.fixture
def fake_pandoc_dir(tmp_path: Path) -> Path:
    return tmp_path / "fakebin"


class TestApplyMdNoArtifact:
    """The mandated regression: exit 0, no file -> must fail loudly."""

    def test_exit_zero_without_output_fails(
        self, tmp_path: Path, markdown_input: Path, fake_pandoc_dir: Path
    ):
        _write_fake_pandoc(fake_pandoc_dir, exit_code=0)
        output = tmp_path / "out" / "result.docx"
        output.parent.mkdir()

        proc = _run_apply_md(tmp_path, fake_pandoc_dir, markdown_input, output)

        assert proc.returncode != 0, (
            "converter wrote no file but apply-md exited 0\n"
            f"stdout={proc.stdout}\nstderr={proc.stderr}"
        )
        assert _MISSING_OUTPUT_MARKER in proc.stderr, proc.stderr
        assert str(output) in proc.stderr
        assert "Created" not in proc.stdout
        assert not output.exists()

    def test_nonzero_pandoc_exit_fails(
        self, tmp_path: Path, markdown_input: Path, fake_pandoc_dir: Path
    ):
        _write_fake_pandoc(fake_pandoc_dir, exit_code=1)
        output = tmp_path / "out.docx"

        proc = _run_apply_md(tmp_path, fake_pandoc_dir, markdown_input, output)

        assert proc.returncode != 0, proc.stderr
        assert "Created" not in proc.stdout
        assert not output.exists()

    def test_stale_output_is_not_reported_as_created(
        self, tmp_path: Path, markdown_input: Path, fake_pandoc_dir: Path
    ):
        """A previous artifact must not mask a converter that wrote nothing."""
        _write_fake_pandoc(fake_pandoc_dir, exit_code=0)
        output = tmp_path / "out.docx"
        output.write_bytes(b"previous artifact")

        proc = _run_apply_md(tmp_path, fake_pandoc_dir, markdown_input, output)

        assert proc.returncode != 0, proc.stderr
        assert "Created" not in proc.stdout
        # Atomic staging: the previous good artifact is left untouched.
        assert output.read_bytes() == b"previous artifact"

    def test_json_mode_reports_failure_without_output(
        self, tmp_path: Path, markdown_input: Path, fake_pandoc_dir: Path
    ):
        _write_fake_pandoc(fake_pandoc_dir, exit_code=0)
        output = tmp_path / "out.docx"

        proc = _run_apply_md(
            tmp_path, fake_pandoc_dir, markdown_input, output, "--json"
        )

        assert proc.returncode != 0, proc.stderr
        assert '"success": false' in proc.stdout
        assert "OUTPUT_MISSING" in proc.stdout


class TestChannelsCheckReturnCode:
    """Channels layer must inspect rc, not assume pandoc succeeded."""

    @patch("subprocess.run")
    def test_md2docx_nonzero_exit_returns_failure(
        self, mock_run, tmp_path: Path
    ):
        md = tmp_path / "input.md"
        md.write_text("# Title\n", encoding="utf-8")
        output = tmp_path / "out.docx"
        mock_run.return_value = MagicMock(
            returncode=1, stdout="", stderr="pandoc exploded"
        )

        result = MD2DOCXConverter().convert(md, output)

        assert result.success is False
        assert "exit 1" in result.errors[0].message
        assert "pandoc exploded" in result.errors[0].message

    @patch("orf.channels.md2pptx.shutil.which")
    @patch("orf.channels.md2pptx.subprocess.run")
    def test_md2pptx_nonzero_exit_returns_failure(
        self, mock_run, mock_which, tmp_path: Path
    ):
        md = tmp_path / "input.md"
        md.write_text("# Title\n", encoding="utf-8")
        output = tmp_path / "out.pptx"
        # ORF#181: rc != 0 now tries the pandoc fallback. Keep this test on the
        # no-fallback failure path by making pandoc unavailable.
        mock_which.side_effect = lambda name: (
            "/usr/bin/md2pptx" if name == "md2pptx" else None
        )
        mock_run.return_value = MagicMock(
            returncode=2, stdout="", stderr="md2pptx exploded"
        )

        result = MD2PPTXConverter().convert(md, output)

        assert result.success is False
        assert "exit 2" in result.errors[0].message
        assert "md2pptx exploded" in result.errors[0].message


class TestApplyXliffNoArtifact:
    """apply-xliff had the weaker path: it never checked the output existed."""

    def test_success_without_output_fails(self, tmp_path: Path, monkeypatch):
        from click.testing import CliRunner

        from orf.channels.xliff2docx import XLIFF2DOCXConverter
        from orf.commands.apply_xliff import apply_xliff

        skeleton = tmp_path / "source.docx"
        skeleton.write_bytes(b"PK\x03\x04 fake skeleton")
        xliff = tmp_path / "translated.xlf"
        xliff.write_text("<xliff/>", encoding="utf-8")
        output = tmp_path / "result.docx"

        monkeypatch.setattr(
            XLIFF2DOCXConverter, "validate_input", lambda self, path: True
        )
        monkeypatch.setattr(
            XLIFF2DOCXConverter,
            "convert",
            lambda self, input_path, xliff_path, output_path, options=None: (
                ConversionResult(output_path=Path(output_path), success=True)
            ),
        )

        result = CliRunner().invoke(
            apply_xliff,
            [
                str(skeleton),
                "--xliff",
                str(xliff),
                "-o",
                str(output),
                "--format",
                "docx",
                "--no-cache",
            ],
        )

        assert result.exit_code != 0, result.output
        assert _MISSING_OUTPUT_MARKER in result.output
        assert "Created" not in result.output
        assert not output.exists()


def test_converter_reason_survives_and_staged_path_never_leaks(tmp_path: Path) -> None:
    """A converter that fails on its own terms keeps its reason.

    Regression for the #126 follow-up: the artifact-existence check ran first and
    replaced the real cause ("codec can't decode byte ...") with a bare
    "no artifact", and the quoted staged temp name leaked into the message.
    """
    src = tmp_path / "bad.md"
    src.write_bytes(
        b"---\nsource_lang: en\ntarget_lang: zh\n---\n\n# Bad\n\n\xff\xfe\x00 broken\n"
    )
    out = tmp_path / "out" / "bad.html"
    out.parent.mkdir(parents=True, exist_ok=True)

    env = os.environ.copy()
    env["PYTHONPATH"] = str(_ORF_SRC) + (
        os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else ""
    )
    proc = subprocess.run(
        [sys.executable, "-m", "orf", "apply-md", str(src), "--target-format", "html", "-o", str(out)],
        capture_output=True,
        text=True,
        env=env,
    )

    assert proc.returncode != 0, proc.stdout
    assert "Error: Conversion failed" in proc.stderr, proc.stderr
    assert "decode" in proc.stderr, proc.stderr
    assert ".result." not in proc.stderr, proc.stderr
    assert not out.exists()


def test_json_mode_keeps_converter_error_code(tmp_path: Path) -> None:
    """A converter failure must not be rewritten as OUTPUT_MISSING.

    Callers branch on the error code; collapsing a real conversion failure into
    "no artifact" makes the machine-readable contract useless (same defect the
    tier-1 xliff scenarios caught in apply-xliff).
    """
    src = tmp_path / "bad.md"
    src.write_bytes(
        b"---\nsource_lang: en\ntarget_lang: zh\n---\n\n# Bad\n\n\xff\xfe\x00 broken\n"
    )
    out = tmp_path / "out" / "bad.html"
    out.parent.mkdir(parents=True, exist_ok=True)

    env = os.environ.copy()
    env["PYTHONPATH"] = str(_ORF_SRC) + (
        os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else ""
    )
    proc = subprocess.run(
        [
            sys.executable, "-m", "orf", "apply-md", str(src),
            "--target-format", "html", "-o", str(out), "--json",
        ],
        capture_output=True,
        text=True,
        env=env,
    )

    assert proc.returncode != 0, proc.stdout
    body = json.loads(proc.stdout)
    codes = [e.get("code") for e in body["errors"]]
    assert codes and "OUTPUT_MISSING" not in codes, body
    assert "decode" in json.dumps(body), body
