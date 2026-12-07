"""Tests for deterministic post-conversion artifact validation."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from orf.converters.artifact_validator import validate_artifact


def _write_valid_docx(path: Path) -> None:
    # Build the package with the shared conftest helper instead of python-docx:
    # python-docx/python-pptx are NOT runtime dependencies of ORF (they are only
    # used opportunistically by the validator), so CI does not install them and
    # the tests must not import them.
    from conftest import write_minimal_artifact

    write_minimal_artifact(path, "docx")


def test_valid_docx_passes(tmp_path: Path) -> None:
    artifact = tmp_path / "valid.docx"
    _write_valid_docx(artifact)

    ok, errors = validate_artifact(artifact, "docx")

    assert ok is True
    assert errors == []


def test_zero_byte_file_fails(tmp_path: Path) -> None:
    artifact = tmp_path / "empty.docx"
    artifact.write_bytes(b"")

    ok, errors = validate_artifact(artifact, "docx")

    assert ok is False
    assert errors
    assert "empty" in errors[0].lower()


def test_zip_without_document_xml_fails(tmp_path: Path) -> None:
    artifact = tmp_path / "missing-part.docx"
    with zipfile.ZipFile(artifact, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")

    ok, errors = validate_artifact(artifact, "docx")

    assert ok is False
    assert any("word/document.xml" in error for error in errors)


def test_non_zip_docx_fails(tmp_path: Path) -> None:
    artifact = tmp_path / "not-a-zip.docx"
    artifact.write_bytes(b"this is definitely not a zip archive")

    ok, errors = validate_artifact(artifact, "docx")

    assert ok is False
    assert any("not a valid ZIP" in error for error in errors)


def test_missing_artifact_fails(tmp_path: Path) -> None:
    ok, errors = validate_artifact(tmp_path / "nope.docx", "docx")

    assert ok is False
    assert any("does not exist" in error for error in errors)


def test_plain_text_artifact_only_needs_to_exist(tmp_path: Path) -> None:
    artifact = tmp_path / "out.txt"
    artifact.write_text("content", encoding="utf-8")

    assert validate_artifact(artifact, "txt") == (True, [])

    artifact.write_bytes(b"")
    ok, errors = validate_artifact(artifact, "txt")
    assert ok is False
    assert errors


def test_valid_pdf_passes_header_check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Simulate a minimal install with no PDF parser: the deterministic
    # header + non-empty size checks are the whole contract then.
    monkeypatch.setattr(
        "orf.converters.artifact_validator._pdf_opener", lambda: None
    )
    artifact = tmp_path / "valid.pdf"
    artifact.write_bytes(b"%PDF-1.4\n%%EOF\n")

    ok, errors = validate_artifact(artifact, "pdf")

    assert ok is True
    assert errors == []


def test_invalid_pdf_header_fails(tmp_path: Path) -> None:
    artifact = tmp_path / "not.pdf"
    artifact.write_bytes(b"not a pdf at all")

    ok, errors = validate_artifact(artifact, "pdf")

    assert ok is False
    assert any("%PDF-" in error for error in errors)


def test_valid_pptx_passes(tmp_path: Path) -> None:
    from conftest import write_minimal_artifact

    artifact = tmp_path / "valid.pptx"
    write_minimal_artifact(artifact, "pptx")

    ok, errors = validate_artifact(artifact, "pptx")

    assert ok is True
    assert errors == []


@pytest.mark.parametrize("fmt", ["DOCX", ".docx"])
def test_format_name_is_normalized(tmp_path: Path, fmt: str) -> None:
    artifact = tmp_path / "valid.docx"
    _write_valid_docx(artifact)

    assert validate_artifact(artifact, fmt) == (True, [])


# --- ICML and RTF are *fragments*, not standalone documents -----------------
# pandoc writes ICML without a <Document> wrapper and RTF fragments that start
# with "{\pard" unless --standalone is passed. An earlier version of the
# validator demanded a root element and a "{\rtf" header, which rejected every
# real conversion (caught by the tier-1 validate job, not by unit tests).


def test_pandoc_style_icml_fragment_passes(tmp_path: Path) -> None:
    artifact = tmp_path / "story.icml"
    artifact.write_text(
        '<ParagraphStyleRange AppliedParagraphStyle="ParagraphStyle/Header1">\n'
        "  <CharacterStyleRange>\n"
        "    <Content>Title</Content>\n"
        "  </CharacterStyleRange>\n"
        "</ParagraphStyleRange>\n",
        encoding="utf-8",
    )

    ok, errors = validate_artifact(artifact, "icml")

    assert ok is True, errors


def test_truncated_icml_fails(tmp_path: Path) -> None:
    artifact = tmp_path / "story.icml"
    artifact.write_text(
        '<ParagraphStyleRange AppliedParagraphStyle="ParagraphStyle/Header1">\n'
        "  <CharacterStyleRange>",
        encoding="utf-8",
    )

    ok, errors = validate_artifact(artifact, "icml")

    assert ok is False


def test_pandoc_style_rtf_fragment_passes(tmp_path: Path) -> None:
    artifact = tmp_path / "fragment.rtf"
    artifact.write_text(
        "{\\pard \\ql \\f0 \\fs24 Title\\par}\n"
        "{\\pard \\ql \\f0 \\fs24 para\\par}\n",
        encoding="utf-8",
    )

    ok, errors = validate_artifact(artifact, "rtf")

    assert ok is True, errors


def test_rtf_with_unbalanced_braces_fails(tmp_path: Path) -> None:
    artifact = tmp_path / "truncated.rtf"
    artifact.write_text("{\\pard \\ql \\f0 Title", encoding="utf-8")

    ok, errors = validate_artifact(artifact, "rtf")

    assert ok is False
