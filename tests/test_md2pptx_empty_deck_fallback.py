"""ORF#181: md2pptx producing an empty deck or crashing must fall back to pandoc.

md2pptx exits 0 even when the markdown has no ATX heading, writing a PPTX with
0 slides. validate_artifact() only checks the OOXML container, so ORF reported
success on an unusable artifact. md2pptx crashing (rc != 0) also surfaced a bare
conversion error instead of degrading to the pandoc fallback.
"""
from __future__ import annotations

from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import patch

from orf.channels import md2pptx as md2pptx_mod
from orf.channels.md2pptx import MD2PPTXConverter

_EMPTY_DECK_MD = 'Hello," world.\n\n| a | b |\n|--|--|\n| 1 | 2 "|\n'


def _write_content_pptx(path: Path) -> None:
    from pptx import Presentation
    from pptx.util import Inches

    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    box = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1))
    box.text_frame.text = "Hello world"
    prs.save(str(path))


def _write_empty_pptx(path: Path) -> None:
    from pptx import Presentation

    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Presentation().save(str(path))


def _pptx_slide_and_text_count(path: Path) -> tuple[int, bool]:
    from pptx import Presentation

    prs = Presentation(str(path))
    has_text = False
    for slide in prs.slides:
        for shape in slide.shapes:
            if shape.has_text_frame and shape.text_frame.text.strip():
                has_text = True
            if shape.has_table:
                for row in shape.table.rows:
                    for cell in row.cells:
                        if cell.text.strip():
                            has_text = True
    return len(prs.slides), has_text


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
