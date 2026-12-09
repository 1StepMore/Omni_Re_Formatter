"""The failure hint must match the failure (#146 follow-up).

An unwritable ``--output`` used to end with "Verify input file is valid", which
points the reader at the wrong thing.  The hint list is now chosen from the
error codes the conversion actually produced.
"""

from __future__ import annotations

from types import SimpleNamespace

from orf.commands.apply_md import _hints_for_errors


def _err(code: str) -> SimpleNamespace:
    return SimpleNamespace(code=code, message="")


def test_output_not_writable_points_at_the_output_path() -> None:
    hints = _hints_for_errors([_err("OUTPUT_NOT_WRITABLE")])

    assert "output path is not writable" in hints
    assert "Verify input file" not in hints


def test_pandoc_failure_points_at_pandoc() -> None:
    hints = _hints_for_errors([_err("PANDOC_NOT_FOUND")])

    assert "Check Pandoc is installed" in hints
    assert "Verify input file" not in hints


def test_unknown_failure_keeps_the_generic_hint() -> None:
    hints = _hints_for_errors([_err("CONVERSION_ERROR")])

    assert "Verify input file is valid" in hints
