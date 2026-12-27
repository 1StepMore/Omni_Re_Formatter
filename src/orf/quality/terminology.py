"""Terminology, unit and CJK/Latin-spacing consistency rules.

Blind review #179 found a single delivered product mixing several surface forms
for the same concept:

* ``VX-Series`` next to ``VX 系列`` (same product line, two spellings);
* ``3 kg`` / ``3 千克`` / ``25公斤`` (one mass unit, three spellings);
* ``Meridian Robotics`` next to ``子午线机器人公司`` (same company, two names);
* ``Meridian Robotics在波士顿`` next to ``Meridian Robotics 是一家`` (the same
  Latin token separated from CJK sometimes with a space, sometimes without).

The rules are:

* **unit consistency** — a built-in equivalence table (mass, length) flags a
  document that spells one unit more than one way;
* **glossary consistency** — an optional user glossary maps a canonical term to
  aliases and flags a document that uses more than one form;
* **CJK/Latin spacing consistency** — the same Latin token must not sit next to
  CJK both space-separated and unseparated.

All three are deterministic and need no LLM.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

# ---------------------------------------------------------------------------
# Unit consistency
# ---------------------------------------------------------------------------

# Canonical unit group -> surface forms considered interchangeable. Only
# unambiguous units are listed: a bare ``m``/``L`` would collide with ordinary
# words, so those groups are intentionally absent.
UNIT_GROUPS: dict[str, tuple[str, ...]] = {
    "mass": ("kg", "千克", "公斤"),
    "length (mm)": ("mm", "毫米"),
    "length (cm)": ("cm", "厘米"),
    "length (km)": ("km", "公里", "千米"),
}

# A Latin unit form must not be glued to other letters (``kg`` matches, ``kgs``
# does not); CJK forms are plain substrings.
_LATIN_UNIT_RES: dict[str, re.Pattern[str]] = {
    form: re.compile(rf"(?<![A-Za-z]){re.escape(form)}(?![A-Za-z])")
    for forms in UNIT_GROUPS.values()
    for form in forms
    if form.isascii()
}


@dataclass(frozen=True)
class ConsistencyHit:
    """One terminology / unit / spacing inconsistency."""

    kind: str  # 'unit' | 'spacing' | 'glossary'
    message: str


@dataclass(frozen=True)
class GlossaryEntry:
    """A canonical term plus the aliases it may be spelled as."""

    canonical: str
    aliases: tuple[str, ...] = ()

    @property
    def forms(self) -> tuple[str, ...]:
        return (self.canonical, *self.aliases)


def _unit_present(text: str, form: str) -> bool:
    if form.isascii():
        return _LATIN_UNIT_RES[form].search(text) is not None
    return form in text


def find_unit_inconsistencies(text: str) -> list[ConsistencyHit]:
    """Flag a unit group spelled more than one way."""
    hits: list[ConsistencyHit] = []
    for group, forms in UNIT_GROUPS.items():
        present = [form for form in forms if _unit_present(text, form)]
        if len(present) > 1:
            listed = ", ".join(repr(form) for form in present)
            hits.append(
                ConsistencyHit(
                    kind="unit",
                    message=(
                        f"unit inconsistency for {group}: found {listed} — "
                        "use a single spelling"
                    ),
                )
            )
    return hits


# ---------------------------------------------------------------------------
# CJK / Latin spacing consistency
# ---------------------------------------------------------------------------

_CJK_RANGES = "\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff"
_CJK_CHAR = re.compile(f"[{_CJK_RANGES}]")
# A Latin token: starts with a letter, may carry internal digits, hyphens and
# apostrophes (``VX-Series``, ``AI-Quality``, ``Three-Winged``).
_LATIN_TOKEN = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:[-'\u2019][A-Za-z0-9]+)*")


def _boundary_style(text: str, index: int, direction: int) -> str | None:
    """Classify the CJK boundary at *index* moving in *direction*.

    Returns ``"spaced"`` when a single space separates the token from CJK,
    ``"unspaced"`` when CJK touches the token directly, and ``None`` when no CJK
    is adjacent.
    """
    if direction > 0:
        if index < len(text) and _CJK_CHAR.match(text[index]):
            return "unspaced"
        if (
            index + 1 < len(text)
            and text[index] == " "
            and _CJK_CHAR.match(text[index + 1])
        ):
            return "spaced"
        return None
    i = index - 1
    if i >= 0 and _CJK_CHAR.match(text[i]):
        return "unspaced"
    if i - 1 >= 0 and text[i] == " " and _CJK_CHAR.match(text[i - 1]):
        return "spaced"
    return None


def find_spacing_inconsistencies(text: str) -> list[ConsistencyHit]:
    """Flag a Latin token separated from CJK both with and without a space."""
    styles: dict[tuple[str, str], set[str]] = {}
    for match in _LATIN_TOKEN.finditer(text):
        token = match.group(0)
        for side, index, direction in (
            ("after", match.end(), 1),
            ("before", match.start(), -1),
        ):
            style = _boundary_style(text, index, direction)
            if style is not None:
                styles.setdefault((token, side), set()).add(style)

    hits: list[ConsistencyHit] = []
    for (token, side), found in sorted(styles.items()):
        if len(found) > 1:
            hits.append(
                ConsistencyHit(
                    kind="spacing",
                    message=(
                        f"CJK/Latin spacing inconsistency for token {token!r} "
                        f"({side}): both spaced and unspaced next to CJK"
                    ),
                )
            )
    return hits


# ---------------------------------------------------------------------------
# Glossary consistency
# ---------------------------------------------------------------------------


def parse_glossary(path: str | Path) -> list[GlossaryEntry]:
    """Parse a glossary file.

    One entry per line, forms separated by ``|`` (or a tab); the first form is
    canonical, the rest are aliases. Blank lines and ``#`` comments are
    ignored. Raises ``OSError`` when the file cannot be read.
    """
    text = Path(path).read_text(encoding="utf-8")
    entries: list[GlossaryEntry] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = [part.strip() for part in re.split(r"[|\t]", line) if part.strip()]
        if len(parts) < 2:
            continue
        entries.append(GlossaryEntry(canonical=parts[0], aliases=tuple(parts[1:])))
    return entries


def find_glossary_inconsistencies(
    text: str, entries: list[GlossaryEntry]
) -> list[ConsistencyHit]:
    """Flag a glossary term used in more than one of its forms."""
    hits: list[ConsistencyHit] = []
    for entry in entries:
        present = [form for form in entry.forms if form and form in text]
        if len(present) > 1:
            listed = ", ".join(repr(form) for form in present)
            hits.append(
                ConsistencyHit(
                    kind="glossary",
                    message=(
                        f"terminology inconsistency for {entry.canonical!r}: "
                        f"found {listed} — use a single form"
                    ),
                )
            )
    return hits
