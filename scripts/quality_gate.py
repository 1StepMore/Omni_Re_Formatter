#!/usr/bin/env python3
"""Deterministic L2 quality gate for ORF backfill outputs.

Checks a finished product (.docx) or a text view (.txt/.md) for obvious
defects. No network, no LLM.

Exit codes:
    0  clean (no defects)
    1  defects found
    2  usage / cannot read / cannot open
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

# Let the gate run straight from a checkout (``python scripts/quality_gate.py``)
# even when the ``orf`` package is not installed: put ``<repo>/src`` on the path.
_SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if _SRC_DIR.is_dir() and str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from orf.quality import (  # noqa: E402  (import after the path bootstrap)
    find_glossary_inconsistencies,
    find_leakage,
    find_spacing_inconsistencies,
    find_unit_inconsistencies,
    parse_glossary,
)

PLACEHOLDER_MARKERS = [
    "Traceback (most recent call last)",
    "TODO",
    "待补充",
    "{{",
    "{%",
    "\ufffd",
]

# Control chars except \n, \t, \r
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _normalize_ws(text: str) -> str:
    return " ".join(text.split())


def _local_name(tag: str) -> str:
    """Return the local (namespace-stripped) tag name."""
    if "}" in tag:
        return tag.rsplit("}", 1)[1]
    return tag


def _read_text_file(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return path.read_text(encoding="utf-8", errors="replace")


def _extract_docx_text(path: Path) -> tuple[str, list[str]]:
    """Return (extracted_text, defects) for a .docx file.

    Raises ValueError for open/parse failures that should map to exit 2.
    """
    defects: list[str] = []
    try:
        zf = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as exc:
        raise ValueError(f"not a valid zip/docx: {exc}") from exc

    with zf:
        names = set(zf.namelist())
        if "word/document.xml" not in names:
            defects.append("docx missing required part: word/document.xml")
            return "", defects
        try:
            raw = zf.read("word/document.xml")
        except Exception as exc:  # pragma: no cover - defensive
            raise ValueError(f"cannot read word/document.xml: {exc}") from exc

    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise ValueError(f"word/document.xml is not well-formed XML: {exc}") from exc

    paragraphs = [el for el in root.iter() if _local_name(el.tag) == "p"]
    texts: list[str] = []
    for el in root.iter():
        if _local_name(el.tag) == "t":
            texts.append(el.text or "")

    full_text = "".join(texts)
    if len(paragraphs) == 0:
        defects.append("docx contains no <w:p> paragraphs")
    if len(full_text) == 0:
        defects.append("docx contains no <w:t> text")
    return full_text, defects


def _check_common(text: str, *, label: str) -> list[str]:
    defects: list[str] = []
    if len(text) == 0:
        defects.append(f"{label}: content is empty")
    for marker in PLACEHOLDER_MARKERS:
        if marker in text:
            defects.append(f"{label}: contains forbidden marker {marker!r}")
    # control chars (except \n, \t, \r)
    bad = _CONTROL_RE.findall(text)
    if bad:
        samples = sorted({repr(c) for c in bad[:5]})
        defects.append(f"{label}: contains control characters: {', '.join(samples)}")
    return defects


def _check_leakage(text: str, *, label: str) -> list[str]:
    """Translator monologue / system-instruction leakage (blind review #179)."""
    return [
        f"{label}: translator/instruction leakage — {hit.label} "
        f"(line {hit.line}): {hit.snippet!r}"
        for hit in find_leakage(text)
    ]


def _check_terminology(text: str, *, label: str, glossary: Path | None) -> list[str]:
    """Terminology / unit / CJK-Latin-spacing consistency (blind review #179)."""
    defects: list[str] = []
    for hit in find_unit_inconsistencies(text):
        defects.append(f"{label}: {hit.message}")
    for hit in find_spacing_inconsistencies(text):
        defects.append(f"{label}: {hit.message}")
    if glossary is not None:
        try:
            entries = parse_glossary(glossary)
        except OSError as exc:
            raise ValueError(f"cannot read glossary: {exc}") from exc
        for hit in find_glossary_inconsistencies(text, entries):
            defects.append(f"{label}: {hit.message}")
    return defects


def _parse_xliff_targets(xliff_path: Path) -> list[str]:
    """Parse XLIFF and return list of target texts.

    Raises ValueError on read/parse errors (exit 2).
    """
    try:
        raw = xliff_path.read_bytes()
    except OSError as exc:
        raise ValueError(f"cannot read xliff: {exc}") from exc
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise ValueError(f"xliff is not well-formed XML: {exc}") from exc

    # Collect <trans-unit> elements (XLIFF 1.2) regardless of namespace.
    trans_units = [el for el in root.iter() if _local_name(el.tag) == "trans-unit"]
    if not trans_units:
        raise DefectSignal(["xliff: no <trans-unit> elements found"])

    targets: list[str] = []
    for i, tu in enumerate(trans_units, start=1):
        # find direct/descendant target
        target_el = None
        for child in tu.iter():
            if _local_name(child.tag) == "target":
                target_el = child
                break
        if target_el is None:
            # missing target is treated as empty/defect
            targets.append("")
            continue
        # gather all text within target
        target_text = "".join(target_el.itertext())
        targets.append(target_text)
    return targets


class DefectSignal(Exception):
    """Carries defects that should produce exit 1 (semantic check failures)."""

    def __init__(self, defects: list[str]):
        self.defects = defects
        super().__init__("; ".join(defects))


def _check_xliff(product_text: str, xliff_path: Path, *, allow_missing: int) -> list[str]:
    defects: list[str] = []
    try:
        targets = _parse_xliff_targets(xliff_path)
    except DefectSignal as sig:
        return list(sig.defects)

    norm_product = _normalize_ws(product_text)

    for idx, target in enumerate(targets, start=1):
        if target.strip() == "":
            defects.append(f"xliff: <trans-unit> #{idx} has empty <target>")
            continue
        norm_target = _normalize_ws(target)
        if not norm_target:
            defects.append(f"xliff: <trans-unit> #{idx} has empty <target> after normalization")
            continue
        if norm_target not in norm_product:
            defects.append(
                f"xliff: <trans-unit> #{idx} target not found in product: {norm_target[:80]!r}"
            )

    # Apply allow-missing only to "not found" defects
    if allow_missing > 0:
        missing = [d for d in defects if "target not found in product" in d]
        others = [d for d in defects if "target not found in product" not in d]
        if len(missing) <= allow_missing:
            missing = []
        else:
            # keep the excess beyond allowance? spec says "allow-missing N can relax, default 0"
            # simplest: drop up to N missing defects
            missing = missing[allow_missing:]
        defects = others + missing

    return defects


def run_gate(
    path: Path,
    *,
    xliff: Path | None = None,
    allow_missing: int = 0,
    glossary: Path | None = None,
) -> tuple[list[str], int]:
    """Return (defects, files_checked).

    Raises ValueError for usage/read/open errors (exit 2).
    """
    if not path.exists():
        raise ValueError(f"input path does not exist: {path}")
    if not path.is_file():
        raise ValueError(f"input path is not a file: {path}")

    if glossary is not None:
        if not glossary.exists():
            raise ValueError(f"glossary path does not exist: {glossary}")
        if not glossary.is_file():
            raise ValueError(f"glossary path is not a file: {glossary}")

    defects: list[str] = []
    files_checked = 1
    suffix = path.suffix.lower()

    if suffix == ".docx":
        label = "docx"
        text, docx_defects = _extract_docx_text(path)
        defects.extend(docx_defects)
        # Common checks run on extracted text; if extraction already flagged no-text,
        # the common empty check would be redundant but harmless. Keep both for clarity.
        defects.extend(_check_common(text, label=label))
    elif suffix in {".txt", ".md"}:
        label = suffix.lstrip(".")
        try:
            text = _read_text_file(path)
        except OSError as exc:
            raise ValueError(f"cannot read input file: {exc}") from exc
        defects.extend(_check_common(text, label=label))
    else:
        # For other plain-text-like files, try to read as text; still apply common checks.
        # But spec only mentions .docx or .txt/.md. Treat unknown as read error to be safe.
        raise ValueError(f"unsupported input type: {suffix!r} (expected .docx, .txt, or .md)")

    # Content-quality rules (blind review #179): translator leakage and
    # terminology/unit/spacing consistency.
    defects.extend(_check_leakage(text, label=label))
    defects.extend(_check_terminology(text, label=label, glossary=glossary))

    if xliff is not None:
        files_checked += 1
        if not xliff.exists():
            raise ValueError(f"xliff path does not exist: {xliff}")
        if not xliff.is_file():
            raise ValueError(f"xliff path is not a file: {xliff}")
        defects.extend(_check_xliff(text, xliff, allow_missing=allow_missing))

    return defects, files_checked


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="quality_gate.py",
        description="Deterministic L2 quality gate for ORF outputs (.docx/.txt/.md).",
    )
    p.add_argument("path", help="Path to product file (.docx, .txt, or .md)")
    p.add_argument("--xliff", help="Optional XLIFF file to cross-check against the product")
    p.add_argument(
        "--allow-missing",
        type=int,
        default=0,
        help="Allow up to N missing xliff targets (default: 0)",
    )
    p.add_argument(
        "--glossary",
        help=(
            "Optional glossary file (one term per line, forms separated by '|'; "
            "first form canonical). Flags a document that uses more than one "
            "form of the same term."
        ),
    )
    p.add_argument("--json", action="store_true", dest="json_output", help="Emit JSON result")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    path = Path(args.path)
    xliff = Path(args.xliff) if args.xliff else None
    glossary = Path(args.glossary) if args.glossary else None
    allow_missing = args.allow_missing
    if allow_missing < 0:
        msg = "--allow-missing must be >= 0"
        if args.json_output:
            print(json.dumps({"defects": [msg], "files": 0}, ensure_ascii=False))
        else:
            print(f"ERROR: {msg}", file=sys.stderr)
        return 2

    try:
        defects, files_checked = run_gate(
            path, xliff=xliff, allow_missing=allow_missing, glossary=glossary
        )
    except ValueError as exc:
        if args.json_output:
            print(json.dumps({"defects": [str(exc)], "files": 0}, ensure_ascii=False))
        else:
            print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    result = {"defects": defects, "files": files_checked}

    if args.json_output:
        print(json.dumps(result, ensure_ascii=False))
    else:
        if defects:
            print(f"FAIL: {len(defects)} defect(s) found (files checked: {files_checked})")
            for d in defects:
                print(f" - {d}")
        else:
            print(f"PASS: no defects (files checked: {files_checked})")

    return 1 if defects else 0


if __name__ == "__main__":
    raise SystemExit(main())
