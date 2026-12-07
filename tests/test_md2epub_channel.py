"""MD to EPUB channel tests."""

from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest
from orf.channels.md2epub import MD2EPUBConverter
from orf.converters.base import ConversionResult


@pytest.fixture
def sample_md(tmp_path: Path) -> Path:
    content = """# 用户手册

这是中文内容。
"""
    md_file = tmp_path / "test.md"
    md_file.write_text(content, encoding="utf-8")
    return md_file


def _materialise_epub():
    """Mocked pandoc that writes the EPUB the real backend would produce.

    The converter now reopens its output to validate the container, so a mock
    returning rc=0 without writing a file no longer models a real run.
    """
    from conftest import write_minimal_artifact

    def _run(cmd, **_kwargs):
        write_minimal_artifact(cmd[cmd.index("-o") + 1], "epub")
        return MagicMock(returncode=0, stdout="", stderr="")

    return _run


class TestMD2EPUBConverter:
    def test_supported_format(self):
        converter = MD2EPUBConverter()
        assert converter.supported_format == "EPUB"

    def test_validate_input_valid(self, sample_md: Path):
        converter = MD2EPUBConverter()
        assert converter.validate_input(sample_md) is True

    def test_validate_input_invalid(self, tmp_path: Path):
        txt_file = tmp_path / "test.txt"
        txt_file.touch()
        converter = MD2EPUBConverter()
        assert converter.validate_input(txt_file) is False

    @patch("subprocess.run")
    def test_convert_success(self, mock_run, sample_md: Path, tmp_path: Path):
        output = tmp_path / "output.epub"
        mock_run.side_effect = _materialise_epub()

        converter = MD2EPUBConverter()
        result = converter.convert(sample_md, output)

        assert result.success is True

        call_args = mock_run.call_args[0][0]
        assert "pandoc" in call_args
        assert "--to" in call_args
        assert "epub" in call_args

    @patch("subprocess.run")
    def test_convert_with_toc(self, mock_run, sample_md: Path, tmp_path: Path):
        from orf.converters.options import ConverterOptions

        output = tmp_path / "output.epub"
        mock_run.side_effect = _materialise_epub()

        converter = MD2EPUBConverter()
        result = converter.convert(sample_md, output, ConverterOptions(toc=True))

        assert result.success is True
        call_args = mock_run.call_args[0][0]
        assert "--toc" in call_args

    @patch("subprocess.run")
    def test_convert_pandoc_error(self, mock_run, sample_md: Path, tmp_path: Path):
        from subprocess import CalledProcessError

        output = tmp_path / "output.epub"
        mock_run.side_effect = CalledProcessError(
            1, "pandoc", stderr="Unknown extension"
        )

        converter = MD2EPUBConverter()
        result = converter.convert(sample_md, output)

        assert result.success is False
        assert len(result.errors) > 0