"""Deterministic validation of conversion artifacts.

A converter exiting with status 0 is not proof that the file it wrote is
well-formed: a truncated or half-written DOCX/PPTX/XLSX/PDF can still be
produced by a crashed or misbehaving backend. ORF historically reported
success on the exit code alone, so downstream consumers were the first to
notice a broken artifact.

This module reopens the produced file and checks its container structure
before the caller reports success (and, in the CLI path, before the staged
file is published). It is deliberately deterministic — no rendering, no
LLM judgement — and only uses dependencies ORF already ships with.
"""

from __future__ import annotations

import zipfile
from pathlib import Path
from typing import Callable

# OOXML formats: the package must be a readable ZIP containing the part
# that identifies the document type.
_OOXML_REQUIRED_MEMBER: dict[str, str] = {
    "docx": "word/document.xml",
    "pptx": "ppt/presentation.xml",
    "xlsx": "xl/workbook.xml",
}


def _normalize_format(fmt: str) -> str:
    """Lower-case a format name and strip a leading dot."""
    return (fmt or "").strip().lower().lstrip(".")


def _parse_docx(path: str) -> object:
    import docx  # type: ignore[import-not-found]

    return docx.Document(path)


def _parse_pptx(path: str) -> object:
    import pptx  # type: ignore[import-not-found]

    return pptx.Presentation(path)


# Optional structural parsers. ``zipfile`` already proves the OOXML package
# is a valid archive; these additionally prove the library ORF's own writers
# rely on can open it. They are optional so a minimal install still gets the
# deterministic ZIP checks instead of an ImportError.
_OOXML_PARSERS: dict[str, Callable[[str], object]] = {
    "docx": _parse_docx,
    "pptx": _parse_pptx,
}


def _validate_ooxml(path: Path, fmt: str) -> list[str]:
    required_member = _OOXML_REQUIRED_MEMBER[fmt]
    if not zipfile.is_zipfile(path):
        return [f"Artifact is not a valid ZIP archive: {path}"]

    try:
        with zipfile.ZipFile(path) as archive:
            bad_member = archive.testzip()
            if bad_member is not None:
                return [f"Artifact ZIP member is corrupt ({bad_member}): {path}"]
            if required_member not in archive.namelist():
                return [
                    f"Artifact ZIP is missing required member "
                    f"'{required_member}': {path}"
                ]
    except (zipfile.BadZipFile, OSError) as exc:
        return [f"Artifact ZIP cannot be read ({exc}): {path}"]

    parser = _OOXML_PARSERS.get(fmt)
    if parser is not None:
        try:
            parser(str(path))
        except ImportError:
            # Optional parser not installed — the ZIP checks above already
            # proved the container is structurally valid.
            return []
        except Exception as exc:  # parser raises many library-specific errors
            return [f"Artifact cannot be parsed as {fmt.upper()} ({exc}): {path}"]

    return []


def _pdf_opener() -> Callable[[str], object] | None:
    """Return an opener for whichever PDF dependency is installed, if any."""
    try:
        from pypdf import PdfReader  # type: ignore[import-not-found]

        return lambda path: len(PdfReader(path).pages)
    except ImportError:
        pass

    try:
        import fitz  # type: ignore[import-not-found]

        def _open_with_fitz(path: str) -> object:
            document = fitz.open(path)
            try:
                return document.page_count
            finally:
                document.close()

        return _open_with_fitz
    except ImportError:
        return None


def _validate_pdf(path: Path) -> list[str]:
    try:
        with path.open("rb") as handle:
            header = handle.read(5)
    except OSError as exc:
        return [f"PDF artifact cannot be read ({exc}): {path}"]

    if header != b"%PDF-":
        return [f"Artifact is not a PDF (missing %PDF- header): {path}"]

    opener = _pdf_opener()
    if opener is None:
        # No PDF dependency available: the header and non-empty size checks
        # are all we can do deterministically.
        return []

    try:
        opener(str(path))
    except Exception as exc:  # parser raises many library-specific errors
        return [f"PDF artifact cannot be parsed ({exc}): {path}"]

    return []


def validate_artifact(path: Path | str, fmt: str) -> tuple[bool, list[str]]:
    """Validate that ``path`` is a structurally sound ``fmt`` artifact.

    Args:
        path: The artifact written by a converter.
        fmt: Target format, e.g. ``"docx"``, ``"pptx"``, ``"xlsx"``,
            ``"pdf"`` or ``"html"``.

    Returns:
        ``(True, [])`` when the artifact passes, otherwise
        ``(False, [<human-readable error>, ...])``.
    """
    artifact = Path(path)
    normalized = _normalize_format(fmt)

    if not artifact.exists():
        return False, [f"Artifact does not exist: {artifact}"]

    try:
        size = artifact.stat().st_size
    except OSError as exc:
        return False, [f"Artifact cannot be inspected ({exc}): {artifact}"]

    if size <= 0:
        return False, [f"Artifact is empty (0 bytes): {artifact}"]

    if normalized in _OOXML_REQUIRED_MEMBER:
        errors = _validate_ooxml(artifact, normalized)
        return (not errors), errors

    if normalized == "pdf":
        errors = _validate_pdf(artifact)
        return (not errors), errors

    # Every other format only gets the deterministic "exists and is
    # non-empty" guarantee.
    return True, []
