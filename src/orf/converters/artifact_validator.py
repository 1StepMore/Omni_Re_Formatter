"""Deterministic validation of conversion artifacts.

A converter exiting with status 0 is not proof that the file it wrote is
well-formed: a truncated or half-written DOCX/PPTX/XLSX/PDF can still be
produced by a crashed or misbehaving backend. ORF historically reported
success on the exit code alone, so downstream consumers were the first to
notice a broken artifact.

This module reopens the produced file and checks its container structure
before the caller reports success (and, in the CLI path, before the staged
file is published). It is deliberately deterministic — no rendering, no
LLM judgement — and only uses the standard library plus dependencies ORF
already ships with.

Coverage by format family:

* OOXML (``docx``/``pptx``/``xlsx``): readable ZIP + required part, plus an
  optional structural parse when python-docx/python-pptx is installed.
* ``pdf``: ``%PDF-`` header, plus an optional page-count parse.
* ZIP + ``mimetype`` (``epub``/``odt``): ODF/EPUB readers identify the
  container from the first, uncompressed ``mimetype`` member; without it
  the archive is well-formed ZIP but not a readable document.
* Structured text (``icml``/``xml``/``json``/``ipynb``): parse successfully
  (and, where the format has a required shape, carry it).
* Plain text (``html``/``csv``/``srt``/``rtf``/``eml``): the deterministic
  structural guarantee the format itself promises.
* Everything else (including ``msg``, an OLE compound file the standard
  library cannot parse): exists and is non-empty.
"""

from __future__ import annotations

import csv
import io
import json
import re
import xml.etree.ElementTree as ET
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

# ZIP containers whose type is declared by a ``mimetype`` member. Per the
# EPUB and ODF specifications that member must be the FIRST entry of the
# archive; readers refuse the file when it is missing or moved, so the
# position is part of the format contract, not a stylistic detail.
_ZIP_MIMETYPE_FORMATS: dict[str, str] = {
    "epub": "application/epub+zip",
    "odt": "application/vnd.oasis.opendocument.text",
}

# RFC 5322 header line, anchored at the start of a line.
_EML_HEADER_PATTERN = re.compile(r"^[A-Za-z-]+:", re.MULTILINE)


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


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _read_bytes(path: Path) -> bytes:
    return path.read_bytes()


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
        except Exception as exc:  # expected: library-specific parser errors, surfaced as an error string below
            return [f"Artifact cannot be parsed as {fmt.upper()} ({exc}): {path}"]

    return []


def _validate_zip_mimetype(path: Path, fmt: str) -> list[str]:
    """Validate an EPUB/ODT container: ZIP, clean members, leading mimetype."""
    expected = _ZIP_MIMETYPE_FORMATS[fmt]
    if not zipfile.is_zipfile(path):
        return [f"Artifact is not a valid ZIP archive: {path}"]

    try:
        with zipfile.ZipFile(path) as archive:
            bad_member = archive.testzip()
            if bad_member is not None:
                return [f"Artifact ZIP member is corrupt ({bad_member}): {path}"]

            members = archive.namelist()
            if not members or members[0] != "mimetype":
                return [
                    f"Artifact ZIP first member must be 'mimetype': {path}"
                ]
            actual = archive.read("mimetype").decode("ascii", "replace").strip()
    except (zipfile.BadZipFile, OSError) as exc:
        return [f"Artifact ZIP cannot be read ({exc}): {path}"]

    if actual != expected:
        return [
            f"Artifact mimetype is '{actual}', expected '{expected}': {path}"
        ]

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
    except Exception as exc:  # expected: library-specific parser errors, surfaced as an error string below
        return [f"PDF artifact cannot be parsed ({exc}): {path}"]

    return []


def _validate_icml(path: Path) -> list[str]:
    # pandoc emits ICML as a *fragment* meant to be pasted into an InCopy story:
    # there is no <Document> wrapper, so the file is not well-formed XML.
    # Requiring a root element rejected every real conversion - the tier-1
    # validate job caught it on the first CI run. Judge the fragment instead: a
    # story marker plus a closing tag, which a truncated write cannot satisfy.
    try:
        text = _read_text(path)
    except OSError as exc:
        return [f"ICML artifact cannot be read ({exc}): {path}"]

    opened = text.count("<ParagraphStyleRange")
    if opened == 0:
        return [f"Artifact has no ParagraphStyleRange (ICML story marker): {path}"]
    if opened != text.count("</ParagraphStyleRange>"):
        return [
            f"ICML artifact has {opened} open vs "
            f"{text.count('</ParagraphStyleRange>')} closed ParagraphStyleRange "
            f"(truncated write?): {path}"
        ]

    return []


def _validate_rtf(path: Path) -> list[str]:
    # Same story: without --standalone pandoc writes RTF *fragments* that begin
    # with "{\\pard" rather than the "{\\rtf1" document header. A fragment is a
    # valid artifact here, so check what truncation actually breaks: control
    # words present, braces balanced.
    try:
        text = _read_text(path)
    except OSError as exc:
        return [f"RTF artifact cannot be read ({exc}): {path}"]

    if not text.startswith("{"):
        return [f"Artifact is not RTF (does not start with a brace): {path}"]
    if "\\" not in text:
        return [f"Artifact is not RTF (no control words): {path}"]
    if text.count("{") != text.count("}"):
        return [f"RTF artifact has unbalanced braces (truncated write?): {path}"]

    return []


def _validate_html(path: Path) -> list[str]:
    try:
        lowered = _read_text(path).lower()
    except OSError as exc:
        return [f"HTML artifact cannot be read ({exc}): {path}"]

    if "<html" not in lowered and "<!doctype" not in lowered:
        return [
            f"Artifact is not an HTML document (no <html> or <!DOCTYPE>): {path}"
        ]

    return []


def _validate_csv(path: Path) -> list[str]:
    try:
        rows = [
            row
            for row in csv.reader(io.StringIO(_read_text(path)))
            if any(cell.strip() for cell in row)
        ]
    except (csv.Error, OSError) as exc:
        return [f"Artifact is not valid CSV ({exc}): {path}"]

    if not rows:
        return [f"CSV artifact contains no non-empty rows: {path}"]

    return []


def _validate_srt(path: Path) -> list[str]:
    try:
        lines = _read_text(path).splitlines()
    except OSError as exc:
        return [f"SRT artifact cannot be read ({exc}): {path}"]

    for index, line in enumerate(lines[:-1]):
        if line.strip().isdigit() and "-->" in lines[index + 1]:
            return []

    return [
        f"SRT artifact has no subtitle block "
        f"(index line followed by an '-->' timecode): {path}"
    ]


def _validate_xml(path: Path) -> list[str]:
    try:
        ET.fromstring(_read_bytes(path))
    except (ET.ParseError, OSError) as exc:
        return [f"Artifact is not well-formed XML ({exc}): {path}"]

    return []


def _validate_json(path: Path) -> list[str]:
    try:
        json.loads(_read_text(path))
    except (ValueError, OSError) as exc:
        return [f"Artifact is not valid JSON ({exc}): {path}"]

    return []


def _validate_ipynb(path: Path) -> list[str]:
    try:
        data = json.loads(_read_text(path))
    except (ValueError, OSError) as exc:
        return [f"Artifact is not valid JSON ({exc}): {path}"]

    if not isinstance(data, dict) or not isinstance(data.get("cells"), list):
        return [
            f"Artifact is not a Jupyter notebook "
            f"(missing 'cells' list): {path}"
        ]

    return []


def _validate_eml(path: Path) -> list[str]:
    try:
        text = _read_text(path)
    except OSError as exc:
        return [f"EML artifact cannot be read ({exc}): {path}"]

    if not _EML_HEADER_PATTERN.search(text):
        return [f"EML artifact has no RFC 5322 header line: {path}"]

    return []


# Deterministic structural checks for text/XML based formats. Formats absent
# from this map fall through to the "exists and is non-empty" guarantee.
_STRUCTURAL_VALIDATORS: dict[str, Callable[[Path], list[str]]] = {
    "icml": _validate_icml,
    "rtf": _validate_rtf,
    "html": _validate_html,
    "csv": _validate_csv,
    "srt": _validate_srt,
    "xml": _validate_xml,
    "json": _validate_json,
    "ipynb": _validate_ipynb,
    "eml": _validate_eml,
}


def validate_artifact(path: Path | str, fmt: str) -> tuple[bool, list[str]]:
    """Validate that ``path`` is a structurally sound ``fmt`` artifact.

    Args:
        path: The artifact written by a converter.
        fmt: Target format, e.g. ``"docx"``, ``"pptx"``, ``"xlsx"``,
            ``"pdf"``, ``"epub"``, ``"odt"``, ``"html"`` or ``"json"``.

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

    if normalized in _ZIP_MIMETYPE_FORMATS:
        errors = _validate_zip_mimetype(artifact, normalized)
        return (not errors), errors

    if normalized == "pdf":
        errors = _validate_pdf(artifact)
        return (not errors), errors

    validator = _STRUCTURAL_VALIDATORS.get(normalized)
    if validator is not None:
        errors = validator(artifact)
        return (not errors), errors

    # Every other format — including "msg", an OLE compound file the
    # standard library cannot parse — only gets the deterministic "exists
    # and is non-empty" guarantee.
    return True, []
