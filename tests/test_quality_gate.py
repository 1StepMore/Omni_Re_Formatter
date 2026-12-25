"""Tests for scripts/quality_gate.py (deterministic L2 rule gate)."""

from __future__ import annotations

import json
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts" / "quality_gate.py"
FIXTURES = Path(__file__).resolve().parent / "fixtures"


def run_gate(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        cwd=str(REPO_ROOT),
    )


def _make_minimal_docx(path: Path, text: str = "hello") -> Path:
    """Create a minimal valid docx containing one paragraph with the given text."""
    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body><w:p><w:r><w:t>"
        f"{text}"
        "</w:t></w:r></w:p></w:body></w:document>"
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        "</Types>"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="word/document.xml"/>'
        "</Relationships>"
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("word/document.xml", document_xml)
    return path


def _make_xliff(path: Path, targets: list[str | None]) -> Path:
    """Create a minimal XLIFF 1.2 file with the given target texts.

    None means emit an empty <target/>.
    """
    units = []
    for i, t in enumerate(targets, start=1):
        if t is None:
            target_xml = "<target></target>"
        else:
            # minimal escaping
            esc = (
                t.replace("&", "&amp;")
                .replace("<", "&lt;")
                .replace(">", "&gt;")
            )
            target_xml = f"<target>{esc}</target>"
        units.append(
            f'<trans-unit id="{i}"><source>src {i}</source>{target_xml}</trans-unit>'
        )
    body = "\n".join(units)
    xliff = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<xliff version="1.2" xmlns="urn:oasis:names:tc:xliff:document:1.2">'
        f"<file source-language=\"en\" target-language=\"zh\" datatype=\"plaintext\"><body>{body}</body></file>"
        "</xliff>"
    )
    path.write_text(xliff, encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# Good sample
# ---------------------------------------------------------------------------


def test_good_sample_orf_haier_txt() -> None:
    sample = FIXTURES / "orf__haier.txt"
    assert sample.exists(), f"fixture missing: {sample}"
    res = run_gate(str(sample), "--json")
    assert res.returncode == 0, f"stdout={res.stdout}\nstderr={res.stderr}"
    payload = json.loads(res.stdout)
    assert payload["defects"] == []
    assert payload["files"] == 1


# ---------------------------------------------------------------------------
# Canary negative samples (must go red)
# ---------------------------------------------------------------------------


def test_placeholder_marker_is_defect(tmp_path: Path) -> None:
    p = tmp_path / "bad.txt"
    p.write_text("hello {{ placeholder }} world", encoding="utf-8")
    res = run_gate(str(p))
    assert res.returncode == 1
    assert "placeholder" in (res.stdout + res.stderr).lower() or "{{" in res.stdout


def test_todo_marker_is_defect(tmp_path: Path) -> None:
    p = tmp_path / "bad.md"
    p.write_text("# Title\n\nTODO: fill this in\n", encoding="utf-8")
    res = run_gate(str(p))
    assert res.returncode == 1
    assert "TODO" in res.stdout


def test_empty_file_is_defect(tmp_path: Path) -> None:
    p = tmp_path / "empty.txt"
    p.write_text("", encoding="utf-8")
    res = run_gate(str(p))
    assert res.returncode == 1
    assert "empty" in res.stdout.lower()


def test_fake_docx_missing_document_xml_is_defect(tmp_path: Path) -> None:
    p = tmp_path / "fake.docx"
    with zipfile.ZipFile(p, "w") as zf:
        zf.writestr("not_word.txt", "this is not a docx")
    res = run_gate(str(p))
    assert res.returncode == 1
    assert "word/document.xml" in res.stdout


def test_minimal_valid_docx_is_clean(tmp_path: Path) -> None:
    p = _make_minimal_docx(tmp_path / "ok.docx", text="hello")
    res = run_gate(str(p), "--json")
    assert res.returncode == 0, f"stdout={res.stdout}\nstderr={res.stderr}"
    payload = json.loads(res.stdout)
    assert payload["defects"] == []


# ---------------------------------------------------------------------------
# XLIFF cross-check
# ---------------------------------------------------------------------------


def test_xliff_empty_target_is_defect(tmp_path: Path) -> None:
    product = tmp_path / "product.txt"
    product.write_text("This is the product text with enough content.", encoding="utf-8")
    xliff = _make_xliff(tmp_path / "t.xliff", ["This is the product text", None])
    res = run_gate(str(product), "--xliff", str(xliff))
    assert res.returncode == 1
    assert "empty" in res.stdout.lower()


def test_xliff_target_not_in_product_is_defect(tmp_path: Path) -> None:
    product = tmp_path / "product.txt"
    product.write_text("Hello world", encoding="utf-8")
    xliff = _make_xliff(tmp_path / "t.xliff", ["completely different text that is missing"])
    res = run_gate(str(product), "--xliff", str(xliff))
    assert res.returncode == 1
    assert "not found" in res.stdout.lower()


def test_xliff_all_targets_hit_is_clean(tmp_path: Path) -> None:
    product = tmp_path / "product.txt"
    product.write_text("Hello world. Goodbye moon.", encoding="utf-8")
    xliff = _make_xliff(tmp_path / "t.xliff", ["Hello world.", "Goodbye moon."])
    res = run_gate(str(product), "--xliff", str(xliff), "--json")
    assert res.returncode == 0, f"stdout={res.stdout}\nstderr={res.stderr}"
    payload = json.loads(res.stdout)
    assert payload["defects"] == []
    assert payload["files"] == 2


# ---------------------------------------------------------------------------
# Bad path / usage
# ---------------------------------------------------------------------------


def test_bad_path_exit_2() -> None:
    res = run_gate("/no/such/file/ever/orf_missing.txt")
    assert res.returncode == 2


def test_bad_xliff_path_exit_2(tmp_path: Path) -> None:
    product = tmp_path / "product.txt"
    product.write_text("Hello world", encoding="utf-8")
    res = run_gate(str(product), "--xliff", str(tmp_path / "nope.xliff"))
    assert res.returncode == 2
