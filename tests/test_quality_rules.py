"""Unit tests for the deterministic content-quality rules (blind review #179).

These exercise ``orf.quality`` directly; the CLI-level coverage lives in
``tests/test_quality_gate.py``.
"""

from __future__ import annotations

from pathlib import Path

from orf.quality import (
    GlossaryEntry,
    find_glossary_inconsistencies,
    find_leakage,
    find_spacing_inconsistencies,
    find_unit_inconsistencies,
    parse_glossary,
)


# ---------------------------------------------------------------------------
# leakage
# ---------------------------------------------------------------------------


def test_find_leakage_detects_system_instruction() -> None:
    hits = find_leakage("Some translated body text. Output only translation.")
    assert any("Output only translation" in hit.label for hit in hits)


def test_find_leakage_detects_process_monologue() -> None:
    hits = find_leakage("Let me produce final translation.\nThe body text.")
    assert any("Let me" in hit.label for hit in hits)


def test_find_leakage_detects_deliberation() -> None:
    hits = find_leakage(
        "Body text.Wait — brand name: 三翼鸟 is Haier's brand. I'll render as "
        '"Sanyiniao". Better: use "Sanyiniao". Keep simple: "Sanyiniao".'
    )
    labels = " ".join(hit.label for hit in hits)
    assert "Wait" in labels
    assert "I'll render" in labels


def test_find_leakage_ignores_ordinary_first_person() -> None:
    assert find_leakage("I will use the tool to measure the part.") == []


def test_find_leakage_reports_line_number() -> None:
    hits = find_leakage("line one\nline two\nOutput only translation.")
    assert hits and hits[0].line == 3


def test_find_leakage_clean_text() -> None:
    assert find_leakage("这是一段干净的交付正文。") == []


# ---------------------------------------------------------------------------
# unit consistency
# ---------------------------------------------------------------------------


def test_find_unit_inconsistencies_flags_mixed_mass() -> None:
    hits = find_unit_inconsistencies("3 kg、3 千克、25公斤")
    assert len(hits) == 1
    assert hits[0].kind == "unit"
    assert "mass" in hits[0].message


def test_find_unit_inconsistencies_single_form() -> None:
    assert find_unit_inconsistencies("3 kg and 25 kg") == []


def test_find_unit_inconsistencies_ignores_unrelated_units() -> None:
    # mm alone is fine; mixing mm with cm is a different group and not flagged.
    assert find_unit_inconsistencies("500 mm 与 20 cm") == []


def test_find_unit_inconsistencies_flags_mixed_length() -> None:
    hits = find_unit_inconsistencies("500 mm 与 300 毫米")
    assert any("mm" in hit.message for hit in hits)


# ---------------------------------------------------------------------------
# CJK / Latin spacing consistency
# ---------------------------------------------------------------------------


def test_find_spacing_inconsistencies_flags_token() -> None:
    text = (
        "Meridian Robotics 是一家全球性的工业自动化系统制造商。\n"
        "Meridian Robotics在波士顿设有研究中心。\n"
    )
    hits = find_spacing_inconsistencies(text)
    assert any("Robotics" in hit.message for hit in hits)


def test_find_spacing_inconsistencies_consistent_text() -> None:
    text = "Meridian Robotics 在波士顿。\nMeridian Robotics 在深圳。\n"
    assert find_spacing_inconsistencies(text) == []


def test_find_spacing_inconsistencies_english_only() -> None:
    assert find_spacing_inconsistencies("Meridian Robotics is in Boston.") == []


# ---------------------------------------------------------------------------
# glossary consistency
# ---------------------------------------------------------------------------


def test_find_glossary_inconsistencies_flags_alias_mix() -> None:
    entries = [GlossaryEntry("Meridian Robotics", ("子午线机器人公司",))]
    hits = find_glossary_inconsistencies(
        "Meridian Robotics 与 子午线机器人公司", entries
    )
    assert len(hits) == 1
    assert hits[0].kind == "glossary"


def test_find_glossary_inconsistencies_single_form() -> None:
    entries = [GlossaryEntry("Meridian Robotics", ("子午线机器人公司",))]
    assert find_glossary_inconsistencies("Meridian Robotics 是一家公司。", entries) == []


def test_parse_glossary(tmp_path: Path) -> None:
    path = tmp_path / "glossary.txt"
    path.write_text(
        "# comment\n"
        "Meridian Robotics | 子午线机器人公司\n"
        "\n"
        "VX-Series | VX 系列\n",
        encoding="utf-8",
    )
    entries = parse_glossary(path)
    assert [entry.canonical for entry in entries] == ["Meridian Robotics", "VX-Series"]
    assert entries[0].forms == ("Meridian Robotics", "子午线机器人公司")
