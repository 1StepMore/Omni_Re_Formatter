"""Detect translator monologue and system-instruction leakage.

Blind review #179 found delivered products that still carried the LLM
translator's working notes: system instructions (``Output only translation.``),
first-person process talk (``Let me produce final translation.``) and
deliberation (``Wait — brand name: ... I'll render as ...``). None of that
belongs in a delivered product.

The rules are deliberately conservative. Each pattern names a construct that is
essentially never part of a legitimate translated document (a system prompt, a
translator's aside, or a translation wrapper), so a hit is a defect rather than
a style warning. Ordinary first-person prose such as ``I will use the tool`` is
left alone; only translation-specific verbs (``render``/``translate``/…) or a
quoted ``I'll use "..."`` are matched.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# (compiled pattern, human-readable label). Patterns are matched
# case-insensitively; the label names the leaked construct. A label is reported
# at most once per document (first occurrence wins).
_LEAKAGE_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"\boutput\s+only\s+(?:the\s+)?translation\b", re.IGNORECASE),
        "system instruction: 'Output only translation'",
    ),
    (
        re.compile(r"\bonly\s+output\s+(?:the\s+)?translation\b", re.IGNORECASE),
        "system instruction: 'Only output the translation'",
    ),
    (
        re.compile(
            r"\bdo\s+not\s+(?:output|include|translate|add)\s+(?:the\s+|any\s+)?"
            r"(?:translation|notes?|explanations?|commentary)\b",
            re.IGNORECASE,
        ),
        "system instruction: 'Do not output ...'",
    ),
    (
        re.compile(
            r"\byou\s+are\s+(?:a|an)\s+"
            r"(?:professional\s+|skilled\s+|expert\s+|native\s+)?translator\b",
            re.IGNORECASE,
        ),
        "system prompt: 'You are a ... translator'",
    ),
    (
        re.compile(r"\bas\s+an\s+ai\s+(?:language\s+)?model\b", re.IGNORECASE),
        "system prompt: 'As an AI ... model'",
    ),
    (
        re.compile(
            r"\blet\s+me\s+(?:produce|translate|render|re-?translate|finali[sz]e"
            r"|reconsider|redo|re-?do)\b",
            re.IGNORECASE,
        ),
        "process monologue: 'Let me ...'",
    ),
    (
        re.compile(
            r"\bwait\s*[\u2014\u2013-]\s*(?:brand|the|this|actually|i\b)",
            re.IGNORECASE,
        ),
        "deliberation: 'Wait — ...'",
    ),
    (
        re.compile(r"\bactually,?\s+the\s+(?:brand|term|word|name)\b", re.IGNORECASE),
        "deliberation: 'Actually the brand ...'",
    ),
    (
        re.compile(r"\bbetter\s*:\s", re.IGNORECASE),
        "deliberation: 'Better: ...'",
    ),
    (
        re.compile(r"\bkeep\s+(?:it\s+)?simple\b", re.IGNORECASE),
        "deliberation: 'Keep (it) simple'",
    ),
    (
        re.compile(
            r"\bi(?:'ll| will)\s+(?:render|translate|produce|finali[sz]e"
            r"|go\s+with|keep)\b",
            re.IGNORECASE,
        ),
        "first-person process: \"I'll render/translate ...\"",
    ),
    (
        re.compile(r"\bi(?:'ll| will)\s+use\s+[\"'\u201c\u2018]", re.IGNORECASE),
        "first-person process: \"I'll use '...'\"",
    ),
    (
        re.compile(r"\b(?:i|we)\s+(?:should|must)\s+(?:now\s+)?(?:translate|render|produce)\b", re.IGNORECASE),
        "first-person process: 'I should translate ...'",
    ),
    (
        re.compile(r"\bhere(?:'s| is)\s+the\s+translation\b", re.IGNORECASE),
        "translation wrapper: 'Here is the translation'",
    ),
    (
        re.compile(r"\bfinal\s+translation\s*:", re.IGNORECASE),
        "translation wrapper: 'Final translation:'",
    ),
    (
        re.compile(r"^[ \t]*translation[ \t]*:", re.IGNORECASE | re.MULTILINE),
        "translation wrapper: 'Translation:'",
    ),
    (
        re.compile(r"\bnote\s+to\s+(?:the\s+)?translator\b", re.IGNORECASE),
        "translator note: 'Note to translator'",
    ),
)


@dataclass(frozen=True)
class LeakageHit:
    """One leaked construct found in a product text."""

    label: str
    line: int
    snippet: str


def _snippet(text: str, match: re.Match[str], *, width: int = 60) -> str:
    start = max(0, match.start() - 15)
    end = min(len(text), match.end() + width)
    return " ".join(text[start:end].split())


def find_leakage(text: str) -> list[LeakageHit]:
    """Return every distinct leaked construct in *text* (first occurrence)."""
    hits: list[LeakageHit] = []
    seen: set[str] = set()
    for pattern, label in _LEAKAGE_PATTERNS:
        if label in seen:
            continue
        match = pattern.search(text)
        if match is None:
            continue
        seen.add(label)
        hits.append(
            LeakageHit(
                label=label,
                line=text.count("\n", 0, match.start()) + 1,
                snippet=_snippet(text, match),
            )
        )
    return hits
