"""orf doctor — read-only environment self-check (ORF#154).

Answers the first question an agent asks after install: **can ORF run on
this machine, and if not, what is missing?**  Every probe is read-only (no
config writes, no network); a probe that raises becomes a ``[FAIL]`` line
with one copy-pasteable remedy instead of a traceback.

JSON contract (field names aligned with the suite's ``agent_ready.py``)::

    {"schema": "orf-doctor/v1", "ok": bool, "degraded": [str],
     "checks": [{"id", "severity", "status", "code", "detail", "remedy"}]}

``severity`` is ``required`` (ORF cannot work without it) or ``optional``
(missing means a degraded feature, not a broken install). ``status`` is
``ok`` | ``warn`` | ``fail``; ``code`` is ``ok`` | ``blocked:<reason>`` |
``degraded:<reason>``. ``ok`` covers required checks only and ``degraded``
lists the optional checks that are missing. Exit code: 0 when every
required check passes, 1 otherwise.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import click

SCHEMA = "orf-doctor/v1"
REQUIRED = "required"
OPTIONAL = "optional"
_MIN_PYTHON = (3, 13)
_MIN_PYTHON_STR = ".".join(str(part) for part in _MIN_PYTHON)
_PROBE_TIMEOUT = 20


def _pass(check_id: str, detail: str) -> dict[str, Any]:
    return {"id": check_id, "status": "ok", "code": "ok", "detail": detail, "remedy": ""}


def _fail(check_id: str, code: str, detail: str, remedy: str) -> dict[str, Any]:
    return {
        "id": check_id,
        "status": "fail",
        "code": code,
        "detail": detail,
        "remedy": remedy,
    }


def _warn(check_id: str, code: str, detail: str, remedy: str) -> dict[str, Any]:
    """Optional capability missing: degraded, never blocks the exit code."""
    return {
        "id": check_id,
        "status": "warn",
        "code": code,
        "detail": detail,
        "remedy": remedy,
    }


# ---------------------------------------------------------------------------
# python
# ---------------------------------------------------------------------------


def _check_python() -> dict[str, Any]:
    version = ".".join(str(part) for part in sys.version_info[:3])
    if sys.version_info[:2] >= _MIN_PYTHON:
        return _pass("python", f"Python {version} (requires >= {_MIN_PYTHON_STR})")
    return _fail(
        "python",
        "blocked:python-too-old",
        f"Python {version}; ORF requires >= {_MIN_PYTHON_STR}",
        f"use Python {_MIN_PYTHON_STR}+ (e.g. `uv python install 3.13`) and recreate the venv",
    )


# ---------------------------------------------------------------------------
# pandoc
# ---------------------------------------------------------------------------


def _pypandoc_pandoc() -> str | None:
    """pandoc bundled in the pypandoc wheel, or None (never downloads)."""
    try:
        import pypandoc

        reported = pypandoc.get_pandoc_path()
    except Exception:  # noqa: BLE001 - any pypandoc failure means "not available"
        return None
    if not reported:
        return None
    for candidate in (reported, reported + ".exe"):
        if Path(candidate).is_file():
            return candidate
    return None


def _find_pandoc() -> str | None:
    """PATH first, then the pypandoc wheel binary (same order as agent_ready)."""
    return shutil.which("pandoc") or _pypandoc_pandoc()


def _pandoc_version(executable: str) -> str:
    proc = subprocess.run(
        [executable, "--version"],
        capture_output=True,
        check=False,
        text=True,
        timeout=_PROBE_TIMEOUT,
    )
    first_line = (proc.stdout or proc.stderr or "").strip().splitlines()
    if proc.returncode != 0 or not first_line:
        raise RuntimeError(f"`{executable} --version` exited {proc.returncode}")
    return first_line[0].strip()


def _check_pandoc() -> dict[str, Any]:
    executable = _find_pandoc()
    if executable is None:
        return _fail(
            "pandoc",
            "blocked:missing-pandoc",
            "pandoc not found on PATH or in the pypandoc wheel",
            "install pandoc: `pip install pypandoc-binary` "
            "(bundled) or see https://pandoc.org/installing.html",
        )
    try:
        version = _pandoc_version(executable)
    except Exception as exc:  # noqa: BLE001 - report, never traceback
        return _fail(
            "pandoc",
            "blocked:pandoc-broken",
            f"pandoc found at {executable} but `--version` failed: {exc}",
            f"reinstall pandoc (`pip install --force-reinstall pypandoc-binary`) or fix {executable}",
        )
    return _pass("pandoc", f"{version} ({executable})")


# ---------------------------------------------------------------------------
# PDF engine
# ---------------------------------------------------------------------------


def _pdf_engines() -> list[str]:
    """Available PDF engines: weasyprint (python) and/or a LaTeX engine."""
    engines: list[str] = []
    if importlib.util.find_spec("weasyprint") is not None:
        engines.append("weasyprint")
    for name in ("pdflatex", "xelatex"):
        if shutil.which(name):
            engines.append(name)
    return engines


def _check_pdf_engine() -> dict[str, Any]:
    engines = _pdf_engines()
    if engines:
        return _pass("pdf-engine", "available: " + ", ".join(engines))
    return _warn(
        "pdf-engine",
        "degraded:no-pdf-engine",
        "no PDF engine found (weasyprint, pdflatex, xelatex) - md->pdf / xliff->pdf will be skipped",
        'install one: `pip install "omni-re-formatter[weasyprint]"` '
        "or a TeX engine (`sudo apt install texlive-xetex`)",
    )


# ---------------------------------------------------------------------------
# CJK font
# ---------------------------------------------------------------------------

# Normalized filename markers for CJK-capable fonts (spaces/-, _ removed).
_CJK_FONT_MARKERS = (
    "cjk",
    "notosanssc",
    "notoserifsc",
    "sourcehan",
    "simsun",
    "simhei",
    "microsoftyahei",
    "msyh",
    "pingfang",
    "hiragino",
    "songti",
    "heiti",
    "wenquanyi",
    "fangsong",
    "kaiti",
    "stsong",
    "stkaiti",
    "stheiti",
)


def _font_dirs() -> list[Path]:
    """Platform font directories used when fontconfig's fc-list is absent."""
    if sys.platform == "win32":
        windir = Path(os.environ.get("WINDIR", r"C:\Windows"))
        local = os.environ.get("LOCALAPPDATA")
        dirs = [windir / "Fonts"]
        if local:
            dirs.append(Path(local) / "Microsoft" / "Windows" / "Fonts")
        return dirs
    if sys.platform == "darwin":
        return [
            Path("/System/Library/Fonts"),
            Path("/Library/Fonts"),
            Path.home() / "Library" / "Fonts",
        ]
    return [
        Path("/usr/share/fonts"),
        Path("/usr/local/share/fonts"),
        Path.home() / ".fonts",
        Path.home() / ".local" / "share" / "fonts",
    ]


def _normalize_font_name(name: str) -> str:
    return name.lower().replace(" ", "").replace("-", "").replace("_", "")


def _cjk_fonts_in_dirs() -> list[str]:
    found: list[str] = []
    suffixes = {".ttf", ".ttc", ".otf", ".otc"}
    for directory in _font_dirs():
        if not directory.is_dir():
            continue
        try:
            entries = directory.rglob("*")
            for path in entries:
                if path.suffix.lower() not in suffixes:
                    continue
                normalized = _normalize_font_name(path.stem)
                if any(marker in normalized for marker in _CJK_FONT_MARKERS):
                    found.append(path.name)
        except OSError:
            continue
    return found


def _cjk_font_names() -> list[str]:
    """Visible CJK font families.

    Uses the system's own font probe: ``fc-list :lang=zh`` (fontconfig is the
    database Pandoc/WeasyPrint resolve fonts from) and falls back to scanning
    the platform font directories when fc-list is unavailable.
    """
    fc_list = shutil.which("fc-list")
    if fc_list:
        try:
            proc = subprocess.run(
                [fc_list, ":lang=zh", "family"],
                capture_output=True,
                check=False,
                text=True,
                timeout=_PROBE_TIMEOUT,
            )
            if proc.returncode == 0:
                names: list[str] = []
                for line in proc.stdout.splitlines():
                    for name in line.split(","):
                        name = name.strip()
                        if name and name not in names:
                            names.append(name)
                # fontconfig answered: trust it (an empty list means none visible)
                return names
        except (OSError, subprocess.SubprocessError):
            pass
    return _cjk_fonts_in_dirs()


def _cjk_font_remedy() -> str:
    if sys.platform == "win32":
        return (
            "install a CJK font: Settings > System > Optional features > "
            "Chinese supplemental fonts, or install Noto Sans SC from "
            "https://fonts.google.com/noto/specimen/Noto+Sans+SC"
        )
    if sys.platform == "darwin":
        return "install a CJK font: `brew install --cask font-noto-sans-sc`"
    return (
        "install a CJK font: `sudo apt install fonts-noto-cjk` (Debian/Ubuntu) "
        "or `sudo dnf install google-noto-sans-cjk-fonts` (Fedora)"
    )


def _check_cjk_font() -> dict[str, Any]:
    fonts = _cjk_font_names()
    if fonts:
        shown = ", ".join(fonts[:3])
        if len(fonts) > 3:
            shown += f" (+{len(fonts) - 3} more)"
        return _pass("cjk-font", f"visible: {shown}")
    return _warn(
        "cjk-font",
        "degraded:missing-cjk-font",
        "no CJK font found; Chinese text in PDF/EPUB will render as tofu/blank",
        _cjk_font_remedy(),
    )


# ---------------------------------------------------------------------------
# temp dir
# ---------------------------------------------------------------------------


def _check_temp_dir() -> dict[str, Any]:
    tmp = Path(tempfile.gettempdir())
    fd: int | None = None
    probe: str | None = None
    try:
        fd, probe = tempfile.mkstemp(prefix="orf-doctor-", dir=tmp)
    except OSError as exc:
        return _fail(
            "temp-dir",
            "blocked:temp-dir-not-writable",
            f"{tmp} is not writable: {exc}",
            f"point TMPDIR/TEMP at a writable directory (current: {tmp})",
        )
    finally:
        if fd is not None:
            os.close(fd)
        if probe:
            try:
                Path(probe).unlink(missing_ok=True)
            except OSError:
                pass
    return _pass("temp-dir", f"writable: {tmp}")


# ---------------------------------------------------------------------------
# apply-md registration
# ---------------------------------------------------------------------------


def _check_apply_md_help() -> dict[str, Any]:
    """Render `orf apply-md --help` in-process: proves the subcommand is wired."""
    from orf.cli import main

    command = main.commands.get("apply-md")
    if command is None:
        return _fail(
            "apply-md",
            "blocked:apply-md-unavailable",
            "`apply-md` is not registered on the `orf` command group",
            "reinstall ORF: `pip install -e .`",
        )
    ctx = click.Context(command, info_name="apply-md", parent=click.Context(main, info_name="orf"))
    help_text = command.get_help(ctx)
    if not help_text.strip():
        return _fail(
            "apply-md",
            "blocked:apply-md-unavailable",
            "`orf apply-md --help` produced no output",
            "reinstall ORF: `pip install -e .`",
        )
    return _pass("apply-md", "`orf apply-md --help` renders")


# ---------------------------------------------------------------------------
# report
# ---------------------------------------------------------------------------

_PROBES: tuple[tuple[str, str, Callable[[], dict[str, Any]]], ...] = (
    ("python", REQUIRED, _check_python),
    ("pandoc", REQUIRED, _check_pandoc),
    ("pdf-engine", OPTIONAL, _check_pdf_engine),
    ("cjk-font", OPTIONAL, _check_cjk_font),
    ("temp-dir", REQUIRED, _check_temp_dir),
    ("apply-md", REQUIRED, _check_apply_md_help),
)


def collect_checks() -> list[dict[str, Any]]:
    """Run every probe; a broken probe becomes a line, never a traceback."""
    checks: list[dict[str, Any]] = []
    for check_id, severity, probe in _PROBES:
        try:
            check = probe()
        except Exception as exc:  # noqa: BLE001 - doctor must never traceback
            check = _fail(
                check_id,
                "blocked:probe-error",
                f"probe raised {type(exc).__name__}: {exc}",
                "report this at https://github.com/1StepMore/Omni_Re_Formatter/issues",
            )
        check["severity"] = severity
        if severity == OPTIONAL and check["status"] == "fail":
            # An optional probe that errors is a degradation, not a blocker.
            check["status"] = "warn"
            if check["code"].startswith("blocked:"):
                check["code"] = "degraded:" + check["code"].split(":", 1)[1]
        checks.append(check)
    return checks


def build_report(checks: list[dict[str, Any]]) -> dict[str, Any]:
    ok = all(check["status"] == "ok" for check in checks if check["severity"] == REQUIRED)
    degraded = [
        check["id"] for check in checks if check["severity"] == OPTIONAL and check["status"] != "ok"
    ]
    return {
        "schema": SCHEMA,
        "ok": ok,
        "degraded": degraded,
        "checks": checks,
    }


@click.command("doctor")
@click.option("--json", "output_json", is_flag=True, help="Machine-readable JSON (orf-doctor/v1)")
def doctor(output_json: bool) -> None:
    """Read-only self-check: can ORF run on this machine?"""
    checks = collect_checks()
    report = build_report(checks)

    if output_json:
        click.echo(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        marks = {"ok": "PASS", "warn": "WARN", "fail": "FAIL"}
        for check in checks:
            click.echo(f"[{marks[check['status']]}] {check['id']}: {check['detail']}")
            if check["status"] != "ok" and check["remedy"]:
                click.echo(f"       fix: {check['remedy']}")
        passed = sum(1 for check in checks if check["status"] == "ok")
        status = "ok" if report["ok"] else "blocked"
        summary = f"orf doctor: {status} ({passed}/{len(checks)} passed"
        if report["degraded"]:
            summary += "; degraded: " + ", ".join(report["degraded"])
        click.echo(summary + ")")

    if not report["ok"]:
        raise SystemExit(1)
