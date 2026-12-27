"""Markdown to PPTX conversion channel using md2pptx CLI."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from logging import Logger
from typing import Optional

from orf.converters.artifact_validator import validate_artifact
from orf.converters.base import BaseConverter, ConversionResult
from orf.parsers.manifest import Manifest
from orf.parsers.frontmatter import FrontmatterMetadata
from orf.logging import get_logger
from orf.converters.options import ConverterOptions

logger = get_logger("channel.md2pptx")

_CONVERSION_TIMEOUT = int(os.environ.get("ORF_CONVERSION_TIMEOUT", "300"))

_TIP_MD2PPTX_FALLBACK = (
    "💡 Tip: For higher-quality PPTX output, install md2pptx:\n"
    "   git clone https://github.com/MartinPacker/md2pptx.git\n"
    "   chmod +x md2pptx/md2pptx   # keep the directory beside its helper modules\n"
    "   Requires Python 3 + python-pptx>=1.0 (optional: latex2mathml + lxml for inline math).\n"
    "   Otherwise, ORF will use the pandoc fallback which produces "
    "lower-quality output."
)
_tip_shown = False


def _show_md2pptx_tip_once(logger_inst: Logger) -> None:
    global _tip_shown
    if not _tip_shown:
        logger_inst.info(_TIP_MD2PPTX_FALLBACK)
        _tip_shown = True


def _md2pptx_install_hint() -> str:
    """Return an install hint for the md2pptx script.

    md2pptx (MartinPacker/md2pptx) is a Python 3 script, not a pip package
    and not a prebuilt binary. It imports helper modules (funnel.py,
    paragraph.py, …) from its own directory, so the clone must stay intact
    and be run in place.
    """
    return (
        "md2pptx not found in PATH. md2pptx is a Python 3 script "
        "(MartinPacker/md2pptx), not a pip package. Install it with:\n"
        "  git clone https://github.com/MartinPacker/md2pptx.git\n"
        "  chmod +x md2pptx/md2pptx\n"
        "  export PATH=\"$PWD/md2pptx:$PATH\"   "
        "# keep the clone directory beside its helper modules\n"
        "Requirements: Python 3 + python-pptx>=1.0 "
        "(`pip install 'python-pptx>=1.0'`); inline math additionally needs "
        "`latex2mathml` + `lxml`.\n"
        "ORF invokes it as: md2pptx INPUT.md OUTPUT.pptx\n"
        "Alternative: use the pandoc fallback for lower-fidelity output."
    )


_SLIDE_XML_RE = re.compile(r"^ppt/slides/slide[^/]*\.xml$")
_DRAWINGML_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
_A_T_TAG = f"{{{_DRAWINGML_NS}}}t"


def _pptx_has_content(path: Path) -> tuple[bool, str]:
    """Return (ok, reason): PPTX must have >=1 slide with non-empty text.

    md2pptx exits 0 on markdown without ATX headings while writing a deck with
    zero slides, which the structural validator accepts (ORF#181). Implemented
    with stdlib only (zipfile + ElementTree) so the probe also works when
    python-pptx is not installed.
    """
    try:
        archive = zipfile.ZipFile(path)
    except Exception as exc:  # expected: unreadable/invalid ZIP
        return False, f"PPTX cannot be opened: {exc}"

    with archive:
        slide_names = sorted(
            name for name in archive.namelist() if _SLIDE_XML_RE.match(name)
        )
        if not slide_names:
            return False, "PPTX contains 0 slides"

        for slide_name in slide_names:
            try:
                root = ET.fromstring(archive.read(slide_name))
            except Exception as exc:  # expected: malformed slide XML
                return False, f"PPTX slide XML cannot be parsed: {exc}"
            for node in root.iter(_A_T_TAG):
                if (node.text or "").strip():
                    return True, ""

    return False, "PPTX contains no text in any slide"


class MD2PPTXConverter(BaseConverter):
    """Markdown to PPTX converter using md2pptx CLI."""

    def __init__(
        self,
        manifest: Optional[Manifest] = None,
        frontmatter: Optional[FrontmatterMetadata] = None,
    ) -> None:
        super().__init__(manifest, frontmatter)

    @property
    def supported_format(self) -> str:
        return "PPTX"

    def validate_input(self, input_path: Path | str) -> bool:
        input_path = Path(input_path)
        return input_path.exists() and input_path.suffix.lower() == ".md"

    def _convert_via_pandoc(
        self, input_path: Path, output_path: Path
    ) -> ConversionResult:
        """Fallback: convert MD to PPTX via pandoc when md2pptx is unavailable."""
        _show_md2pptx_tip_once(logger)
        warning_msg = (
            "md2pptx unavailable or produced unusable output, using pandoc "
            "fallback — quality may differ. Install md2pptx for higher-quality "
            "output (tip shown above)."
        )
        logger.warning(warning_msg)
        cmd = ["pandoc", str(input_path), "-o", str(output_path)]
        try:
            result = subprocess.run(
                cmd, capture_output=True, text=True, timeout=60
            )
            result.check_returncode()
            artifact_ok, artifact_errors = validate_artifact(output_path, "pptx")
            if not artifact_ok:
                logger.error("PPTX artifact validation failed: %s", artifact_errors)
                return ConversionResult(
                    output_path=output_path,
                    success=False,
                    errors=artifact_errors,
                )
            return ConversionResult(
                output_path=output_path,
                success=True,
                metadata={
                    "tool": "pandoc",
                    "fallback_from": "md2pptx",
                    "warning": warning_msg,
                },
            )
        except subprocess.CalledProcessError as e:
            return ConversionResult(
                output_path=output_path,
                success=False,
                errors=[
                    {
                        "code": "PANDOC_FAILED",
                        "message": f"pandoc conversion failed: {e.stderr.strip()}",
                    }
                ],
            )
        except FileNotFoundError:
            return ConversionResult(
                output_path=output_path,
                success=False,
                errors=[
                    {
                        "code": "PANDOC_NOT_FOUND",
                        "message": "pandoc binary not found after pre-flight check",
                    }
                ],
            )
        except subprocess.TimeoutExpired:
            return ConversionResult(
                output_path=output_path,
                success=False,
                errors=[
                    {
                        "code": "PANDOC_TIMEOUT",
                        "message": "pandoc conversion timed out after 60 seconds",
                    }
                ],
            )

    def convert(
        self,
        input_path: Path | str,
        output_path: Path | str,
        options: ConverterOptions | None = None,
    ) -> ConversionResult:
        input_path = Path(input_path)
        output_path = Path(output_path)

        if not self.validate_input(input_path):
            return ConversionResult(
                output_path=output_path,
                success=False,
                errors=[f"Invalid input file: {input_path}"],
            )

        # E2E-79: pre-flight check for the md2pptx binary. The previous
        # code relied on FileNotFoundError being raised by subprocess.run
        # which gave no actionable guidance. Now we surface the install
        # hint up front.
        # ORF#7: if md2pptx is missing but pandoc is available, fall back
        # to pandoc automatically (graceful degradation).
        if shutil.which("md2pptx") is None:
            if shutil.which("pandoc") is not None:
                return self._convert_via_pandoc(input_path, output_path)
            hint = _md2pptx_install_hint()
            logger.error(hint)
            return ConversionResult(
                output_path=output_path,
                success=False,
                errors=[hint],
            )

        # md2pptx (MartinPacker) uses positional INPUT OUTPUT — no -o flag.
        # The earlier `md2pptx INPUT -o OUTPUT` form made md2pptx treat "-o"
        # as the output filename and silently created a file literally named
        # "-o" in CWD. See .omo/plans/2026-06-17-fix-plan-round-13.md.
        cmd = [
            "md2pptx",
            str(input_path),
            str(output_path),
        ]

        try:
            logger.info(f"Running: {' '.join(cmd)}")
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                check=False,
                timeout=_CONVERSION_TIMEOUT,
            )

            logger.debug(f"md2pptx output: {result.stdout}")

            # ORF#122: never report success when the converter exited non-zero.
            if result.returncode != 0:
                stderr_summary = (result.stderr or result.stdout or "").strip()
                if len(stderr_summary) > 500:
                    stderr_summary = stderr_summary[:500] + "..."
                logger.error(
                    "md2pptx exited with code %s: %s",
                    result.returncode, stderr_summary or "<no stderr>",
                )
                detail = f": {stderr_summary}" if stderr_summary else ""
                md2pptx_error = f"md2pptx exit {result.returncode}{detail}"
                if shutil.which("pandoc") is not None:
                    logger.warning(
                        "md2pptx failed (exit %s); falling back to pandoc",
                        result.returncode,
                    )
                    return self._convert_via_pandoc(input_path, output_path)
                return ConversionResult(
                    output_path=output_path,
                    success=False,
                    errors=[md2pptx_error],
                )
            if result.stderr:
                logger.warning(f"md2pptx stderr: {result.stderr}")

            artifact_ok, artifact_errors = validate_artifact(output_path, "pptx")
            if not artifact_ok:
                logger.error("PPTX artifact validation failed: %s", artifact_errors)
                return ConversionResult(
                    output_path=output_path,
                    success=False,
                    errors=artifact_errors,
                )

            content_ok, content_reason = _pptx_has_content(output_path)
            if not content_ok:
                logger.warning(
                    "md2pptx produced unusable PPTX (%s); falling back to pandoc",
                    content_reason,
                )
                return self._convert_via_pandoc(input_path, output_path)

            return ConversionResult(
                output_path=output_path,
                success=True,
                metadata={"tool": "md2pptx", "cmd": " ".join(cmd)},
            )

        except subprocess.TimeoutExpired:
            logger.error(f"md2pptx timed out after {_CONVERSION_TIMEOUT}s")
            return ConversionResult(
                output_path=output_path,
                success=False,
                errors=[f"md2pptx timed out after {_CONVERSION_TIMEOUT}s"],
            )
        except subprocess.CalledProcessError as e:
            logger.error(f"md2pptx failed: {e.stderr}")
            return ConversionResult(
                output_path=output_path,
                success=False,
                errors=[f"md2pptx error: {e.stderr}"],
            )
        except FileNotFoundError:
            # E2E-79: rare race — binary on PATH at pre-flight but gone
            # now. Surface the same hint.
            hint = _md2pptx_install_hint()
            logger.error(hint)
            return ConversionResult(
                output_path=output_path,
                success=False,
                errors=[hint],
            )