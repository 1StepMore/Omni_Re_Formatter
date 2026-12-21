"""ORF#168: element-form ``<bx>``/``<ex>`` markers in the XLIFF target.

OL emits inline markers as REAL XML elements (``<bx id="1" type="bold"/>``)
instead of escaped text.  ``parser._target_text`` used ``itertext()``, which
drops child elements, so the target arrived tagless and the position-based
backfill wrote the whole translation into one run while the source-formatting
fallback stacked several ``<w:rPr>`` onto it.

These tests pin the contract:
  1. Element-form markers are re-serialized into the textual form the
     backfill already understands (same as the escaped-tag path).
  2. Text, tails and whitespace around the markers are preserved.
  3. The output paragraph holds one valid ``<w:r>`` per segment with the
     correct per-segment ``<w:rPr>`` and no leftover empty runs.
  4. ``inline_elements_applied`` counts a unit's inline elements once.
"""
from __future__ import annotations

import os
import tempfile
import zipfile
from pathlib import Path

from lxml import etree

from orf.channels.xliff2docx import XLIFF2DOCXConverter

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W = f"{{{W_NS}}}"
WORD_NS_MAP = {"w": W_NS}


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

def _build_docx(docx_path: Path) -> Path:
    """Minimal DOCX with one paragraph of three runs: bold / italic / plain."""
    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<w:document xmlns:w="{W_NS}"><w:body>'
        '<w:p>'
        '<w:r><w:rPr><w:b/></w:rPr>'
        '<w:t xml:space="preserve">Bold text. </w:t></w:r>'
        '<w:r><w:rPr><w:i/></w:rPr>'
        '<w:t xml:space="preserve">Italic text. </w:t></w:r>'
        '<w:r><w:t xml:space="preserve">Plain text.</w:t></w:r>'
        '</w:p>'
        '<w:sectPr/>'
        '</w:body></w:document>'
    )
    docx_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        pkg = Path(tmp) / "pkg"
        (pkg / "word").mkdir(parents=True)
        (pkg / "_rels").mkdir(parents=True)
        (pkg / "word" / "document.xml").write_text(document_xml, encoding="utf-8")
        (pkg / "_rels" / ".rels").write_text(
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"/>',
            encoding="utf-8",
        )
        (pkg / "[Content_Types].xml").write_text(
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" '
            'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/word/document.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.'
            'wordprocessingml.document.main+xml"/>'
            '</Types>',
            encoding="utf-8",
        )
        with zipfile.ZipFile(docx_path, "w", zipfile.ZIP_DEFLATED) as z:
            for root, _dirs, files in os.walk(pkg):
                for name in files:
                    full = os.path.join(root, name)
                    z.write(full, os.path.relpath(full, pkg))
    return docx_path


def _build_xliff(
    xliff_path: Path,
    *,
    source_inner: str,
    target_inner: str,
    resname: str = "para_index_0",
) -> Path:
    """XLIFF 1.2 with raw XML inner content for source/target."""
    xliff_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<xliff xmlns="urn:oasis:names:tc:xliff:document:1.2" version="1.2">\n'
        '  <file original="t" source-language="en" target-language="zh" '
        'datatype="plaintext">\n'
        '    <body>\n'
        f'      <trans-unit id="7" resname="{resname}" xml:space="preserve">\n'
        f'        <source>{source_inner}</source>\n'
        f'        <target xml:space="preserve">{target_inner}</target>\n'
        '      </trans-unit>\n'
        '    </body>\n'
        '  </file>\n'
        '</xliff>\n'
    )
    xliff_path.write_text(xliff_xml, encoding="utf-8")
    return xliff_path


def _convert(tmp_path: Path, target_inner: str, source_inner: str):
    docx_path = _build_docx(tmp_path / "input.docx")
    xliff_path = _build_xliff(
        tmp_path / "input.xlf",
        source_inner=source_inner,
        target_inner=target_inner,
    )
    output_path = tmp_path / "output.docx"
    result = XLIFF2DOCXConverter().convert(docx_path, xliff_path, output_path)
    assert result.success, f"convert failed: {result.errors}"
    with zipfile.ZipFile(output_path) as z:
        root = etree.fromstring(z.read("word/document.xml"))
    return result, root


def _run_signature(paragraph: etree._Element) -> list[tuple[tuple[str, ...], str]]:
    """(rPr child tag names, w:t text) for every direct ``w:r`` of ``paragraph``."""
    signature = []
    for run in paragraph.findall(f"{W}r"):
        rpr = run.find(f"{W}rPr")
        props = tuple(etree.QName(c).localname for c in rpr) if rpr is not None else ()
        t_elem = run.find(f"{W}t")
        signature.append((props, t_elem.text if t_elem is not None else None))
    return signature


def _first_paragraph(root: etree._Element) -> etree._Element:
    paragraphs = root.xpath("//w:p", namespaces=WORD_NS_MAP)
    assert len(paragraphs) == 1
    return paragraphs[0]


SOURCE_INNER = (
    '<bx id="1" type="bold"/>Bold text. <ex id="1"/>'
    '<bx id="2" type="italic"/>Italic text. <ex id="2"/>Plain text.'
)

TARGET_ELEMENT_FORM = (
    '<bx id="1" type="bold"/>粗体文本。<ex id="1"/>'
    '<bx id="2" type="italic"/>斜体文本。<ex id="2"/>纯文本。'
)

TARGET_ESCAPED_FORM = (
    '&lt;bx id="1" type="bold"/&gt;粗体文本。&lt;ex id="1"/&gt;'
    '&lt;bx id="2" type="italic"/&gt;斜体文本。&lt;ex id="2"/&gt;纯文本。'
)

EXPECTED_SIGNATURE = [
    (("b",), "粗体文本。"),
    (("i",), "斜体文本。"),
    ((), "纯文本。"),
]


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------

class TestParserElementFormTarget:
    def test_markers_are_reserialized_into_target_text(self, tmp_path: Path):
        xliff_path = _build_xliff(
            tmp_path / "in.xlf",
            source_inner=SOURCE_INNER,
            target_inner=TARGET_ELEMENT_FORM,
        )
        units = XLIFF2DOCXConverter()._parse_xliff(xliff_path)

        target = units[0]["target"]
        assert '<bx id="1" type="bold"/>' in target
        assert '<ex id="1"/>' in target
        assert '<bx id="2" type="italic"/>' in target
        assert '<ex id="2"/>' in target
        assert "粗体文本。" in target and "斜体文本。" in target and "纯文本。" in target

    def test_text_tails_and_whitespace_preserved(self, tmp_path: Path):
        xliff_path = _build_xliff(
            tmp_path / "in.xlf",
            source_inner="A",
            target_inner='A<bx id="1" type="bold"/>B<ex id="1"/>C',
        )
        units = XLIFF2DOCXConverter()._parse_xliff(xliff_path)
        assert units[0]["target"] == 'A<bx id="1" type="bold"/>B<ex id="1"/>C'

    def test_leading_trailing_whitespace_preserved(self, tmp_path: Path):
        xliff_path = _build_xliff(
            tmp_path / "in.xlf",
            source_inner="A",
            target_inner='<bx id="1" type="bold"/> lead <ex id="1"/> tail ',
        )
        units = XLIFF2DOCXConverter()._parse_xliff(xliff_path)
        assert units[0]["target"] == (
            '<bx id="1" type="bold"/> lead <ex id="1"/> tail '
        )

    def test_attribute_order_is_normalized_for_downstream_regex(self, tmp_path: Path):
        """``type`` before ``id`` in the XML must still yield ``id`` first."""
        xliff_path = _build_xliff(
            tmp_path / "in.xlf",
            source_inner="A",
            target_inner='<bx type="bold" id="1"/>B<ex id="1"/>C',
        )
        units = XLIFF2DOCXConverter()._parse_xliff(xliff_path)
        assert units[0]["target"] == '<bx id="1" type="bold"/>B<ex id="1"/>C'

    def test_non_marker_child_text_is_kept_without_its_tag(self, tmp_path: Path):
        xliff_path = _build_xliff(
            tmp_path / "in.xlf",
            source_inner="A",
            target_inner='<g id="9">grouped</g> tail',
        )
        units = XLIFF2DOCXConverter()._parse_xliff(xliff_path)
        assert units[0]["target"] == "grouped tail"


# ---------------------------------------------------------------------------
# End-to-end backfill
# ---------------------------------------------------------------------------

class TestElementFormBackfill:
    def test_output_has_one_run_per_segment_with_correct_rpr(self, tmp_path: Path):
        _result, root = _convert(tmp_path, TARGET_ELEMENT_FORM, SOURCE_INNER)
        paragraph = _first_paragraph(root)
        assert _run_signature(paragraph) == EXPECTED_SIGNATURE

    def test_no_marker_leaks_into_visible_text(self, tmp_path: Path):
        _result, root = _convert(tmp_path, TARGET_ELEMENT_FORM, SOURCE_INNER)
        visible = "".join(
            t.text or "" for t in root.xpath("//w:t", namespaces=WORD_NS_MAP)
        )
        assert "<bx" not in visible and "<ex" not in visible
        assert visible == "粗体文本。斜体文本。纯文本。"

    def test_metadata_counts_inline_elements_once(self, tmp_path: Path):
        result, _root = _convert(tmp_path, TARGET_ELEMENT_FORM, SOURCE_INNER)
        # Source has two open markers (bold + italic); the two <ex> closes
        # are not counted separately.
        assert result.metadata["inline_elements_applied"] == 2

    def test_element_form_matches_escaped_form_output(self, tmp_path: Path):
        element_dir = tmp_path / "element"
        escaped_dir = tmp_path / "escaped"
        _r1, element_root = _convert(element_dir, TARGET_ELEMENT_FORM, SOURCE_INNER)
        _r2, escaped_root = _convert(escaped_dir, TARGET_ESCAPED_FORM, SOURCE_INNER)
        assert _run_signature(_first_paragraph(element_root)) == (
            _run_signature(_first_paragraph(escaped_root))
        )

    def test_space_preserved_around_segments(self, tmp_path: Path):
        _result, root = _convert(
            tmp_path,
            '<bx id="1" type="bold"/> lead <ex id="1"/> tail ',
            "A",
        )
        assert _run_signature(_first_paragraph(root)) == [
            (("b",), " lead "),
            ((), " tail "),
        ]

    def test_marker_with_extra_attributes_still_formats(self, tmp_path: Path):
        _result, root = _convert(
            tmp_path,
            '<bx id="1" type="bold" ctype="x-bold"/>B<ex id="1"/> plain',
            "A",
        )
        assert _run_signature(_first_paragraph(root)) == [
            (("b",), "B"),
            ((), " plain"),
        ]
