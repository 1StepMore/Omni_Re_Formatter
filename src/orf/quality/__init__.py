"""Deterministic content-quality rules for ORF outputs.

These rules back the L2 quality gate (``scripts/quality_gate.py``). They are
pure and deterministic — no network, no LLM — and operate on the text extracted
from a produced artifact (``.txt``/``.md`` or the text view of a ``.docx``).

They exist because blind review (#179) judged three ORF products *fail* while
the L2 gate passed them: the gate only knew about placeholders, empty content
and control characters. Two defect classes were uncovered:

* translator monologue / system-instruction leakage (:mod:`orf.quality.leakage`)
* terminology, unit and CJK/Latin-spacing inconsistency
  (:mod:`orf.quality.terminology`)

Both modules return structured hits; the gate turns them into defect strings.
"""

from __future__ import annotations

from orf.quality.leakage import LeakageHit, find_leakage
from orf.quality.terminology import (
    ConsistencyHit,
    GlossaryEntry,
    find_glossary_inconsistencies,
    find_spacing_inconsistencies,
    find_unit_inconsistencies,
    parse_glossary,
)

__all__ = [
    "ConsistencyHit",
    "GlossaryEntry",
    "LeakageHit",
    "find_glossary_inconsistencies",
    "find_leakage",
    "find_spacing_inconsistencies",
    "find_unit_inconsistencies",
    "parse_glossary",
]
