"""ORF#181: md2pptx producing an empty deck or crashing must fall back to pandoc.

md2pptx exits 0 even when the markdown has no ATX heading, writing a PPTX with
0 slides. validate_artifact() only checks the OOXML container, so ORF reported
success on an unusable artifact. md2pptx crashing (rc != 0) also surfaced a bare
conversion error instead of degrading to the pandoc fallback.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import patch

from conftest import write_minimal_artifact
from orf.channels import md2pptx as md2pptx_mod
from orf.channels.md2pptx import MD2PPTXConverter

_EMPTY_DECK_MD = 'Hello," world.\n\n| a | b |\n|--|--|\n| 1 | 2 "|\n'

_SLIDE_XML_TEMPLATE = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
    'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
    '<p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r><a:t>{text}</a:t>'
    "</a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:sld>"
)
_A_T_TAG = "{http://schemas.openxmlformats.org/drawingml/2006/main}t"
_SLIDE_XML_RE = re.compile(r"^ppt/slides/slide[^/]*\.xml$")


def _write_content_pptx(path: Path) -> None:
    write_minimal_artifact(path, "pptx")
    with zipfile.ZipFile(path, "a") as archive:
        archive.writestr(
            "ppt/slides/slide1.xml",
            _SLIDE_XML_TEMPLATE.format(text="Hello world"),
        )


def _write_empty_pptx(path: Path) -> None:
    write_minimal_artifact(path, "pptx")


def _pptx_slide_and_text_count(path: Path) -> tuple[int, bool]:
    has_text = False
    with zipfile.ZipFile(path) as archive:
        slide_names = sorted(
            name for name in archive.namelist() if _SLIDE_XML_RE.match(name)
        )
        for slide_name in slide_names:
            root = ET.fromstring(archive.read(slide_name))
            for node in root.iter(_A_T_TAG):
                if (node.text or "").strip():
                    has_text = True
    return len(slide_names), has_text


def test_md2pptx_empty_deck_falls_back_to_pandoc(tmp_path: Path):
    md = tmp_path / "empty_deck.md"
    md.write_text(_EMPTY_DECK_MD, encoding="utf-8")
    output = tmp_path / "out.pptx"

    def fake_which(name: str) -> str | None:
        if name in ("md2pptx", "pandoc"):
            return f"/usr/bin/{name}"
        return None

    def fake_run(cmd, **kwargs):
        if cmd[0] == "md2pptx":
            _write_empty_pptx(Path(cmd[-1]))
        else:
            _write_content_pptx(Path(cmd[cmd.index("-o") + 1]))
        return CompletedProcess(cmd, 0, stdout="", stderr="")

    with patch.object(md2pptx_mod.shutil, "which", side_effect=fake_which), \
         patch.object(md2pptx_mod.subprocess, "run", side_effect=fake_run):
        result = MD2PPTXConverter().convert(md, output)

    assert result.success is True
    assert result.metadata.get("tool") == "pandoc"
    slides, has_text = _pptx_slide_and_text_count(output)
    assert slides >= 1
    assert has_text is True


def test_md2pptx_nonzero_exit_falls_back_to_pandoc(tmp_path: Path):
    md = tmp_path / "input.md"
    md.write_text("# Title\n", encoding="utf-8")
    output = tmp_path / "out.pptx"

    def fake_which(name: str) -> str | None:
        if name in ("md2pptx", "pandoc"):
            return f"/usr/bin/{name}"
        return None

    def fake_run(cmd, **kwargs):
        if cmd[0] == "md2pptx":
            return CompletedProcess(cmd, 1, stdout="", stderr="NameError: href")
        _write_content_pptx(Path(cmd[cmd.index("-o") + 1]))
        return CompletedProcess(cmd, 0, stdout="", stderr="")

    with patch.object(md2pptx_mod.shutil, "which", side_effect=fake_which), \
         patch.object(md2pptx_mod.subprocess, "run", side_effect=fake_run):
        result = MD2PPTXConverter().convert(md, output)

    assert result.success is True
    assert result.metadata.get("tool") == "pandoc"
    slides, has_text = _pptx_slide_and_text_count(output)
    assert slides >= 1
    assert has_text is True


def test_both_md2pptx_and_pandoc_unavailable_returns_failure(tmp_path: Path):
    md = tmp_path / "input.md"
    md.write_text("# Title\n", encoding="utf-8")
    output = tmp_path / "out.pptx"

    with patch.object(md2pptx_mod.shutil, "which", return_value=None):
        result = MD2PPTXConverter().convert(md, output)

    assert result.success is False
    assert result.errors
