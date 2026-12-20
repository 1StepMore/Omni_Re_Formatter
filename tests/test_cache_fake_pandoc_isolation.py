"""Issue #429: fake-pandoc runs must never read or write the shared ORF cache.

``OMNI_TEST_FAKE_PANDOC=1`` swaps pandoc for a fixed-template stub whose
output carries no relation to the input. Caching that output would poison
real runs hitting the same content key. These tests pin the isolation
behavior (cache read skip, cache write skip) plus the real-mode baseline
(caching still works, atomic write leaves no ``.tmp`` residue).
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

import orf.cli as orf_cli
from orf.cli import _cache_key_apply_md, _check_cache, _write_cache

FAKE_KEY = "deadbeef" * 8  # 64-char sha256-shaped cache key


@pytest.fixture
def cache_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point OMNI_CACHE_DIR at a temp dir (never the real ~/.omni_cache)."""
    root = tmp_path / "omni_cache"
    root.mkdir()
    monkeypatch.setenv("OMNI_CACHE_DIR", str(root))
    return root


def _cached_file(cache_dir: Path, ext: str) -> Path:
    return cache_dir / "orf" / f"{FAKE_KEY}{ext}"


def test_fake_pandoc_disables_cache_read(
    cache_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With the fake-pandoc stub installed a pre-seeded cache entry is ignored.

    Gate on the module flag (set only when the stub is really installed), not on
    the env var: CI exports OMNI_TEST_FAKE_PANDOC process-wide for the ORF test
    job, but those runs never go through main(), so the cache stays live.
    """
    monkeypatch.setattr(orf_cli, "_FAKE_PANDOC_ACTIVE", True)
    cached = _cached_file(cache_dir, ".docx")
    cached.parent.mkdir(parents=True)
    cached.write_bytes(b"poisoned fake-pandoc output")

    output_path = tmp_path / "out.docx"
    hit = _check_cache(FAKE_KEY, output_path, ".docx")

    assert hit is False
    assert not output_path.exists()


def test_fake_pandoc_disables_cache_write(
    cache_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With the fake-pandoc stub installed nothing is written into the cache."""
    monkeypatch.setattr(orf_cli, "_FAKE_PANDOC_ACTIVE", True)
    output_path = tmp_path / "out.docx"
    output_path.write_bytes(b"fake template content")

    _write_cache(FAKE_KEY, output_path, ".docx")

    orf_dir = cache_dir / "orf"
    assert not orf_dir.exists() or not any(orf_dir.iterdir())


def test_real_mode_still_caches(
    cache_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without the stub installed, cache write stores the file for reuse."""
    monkeypatch.setattr(orf_cli, "_FAKE_PANDOC_ACTIVE", False)
    output_path = tmp_path / "out.docx"
    output_path.write_bytes(b"real converted content")

    _write_cache(FAKE_KEY, output_path, ".docx")
    cached = _cached_file(cache_dir, ".docx")
    assert cached.exists()
    assert cached.read_bytes() == b"real converted content"

    # And the written entry is a hit on the next run.
    output_path2 = tmp_path / "out2.docx"
    assert _check_cache(FAKE_KEY, output_path2, ".docx") is True
    assert output_path2.read_bytes() == b"real converted content"


def test_cache_key_differs_between_fake_and_real_pandoc(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Issue #165: same input+config, different pandoc backend => different key."""
    input_md = tmp_path / "input.md"
    input_md.write_text("# Hello\n\nWorld.\n", encoding="utf-8")

    monkeypatch.setattr(orf_cli, "_FAKE_PANDOC_ACTIVE", True)
    fake_key = _cache_key_apply_md(input_md, "pdf", None, None, None)
    monkeypatch.setattr(orf_cli, "_FAKE_PANDOC_ACTIVE", False)
    real_key = _cache_key_apply_md(input_md, "pdf", None, None, None)

    assert fake_key != real_key


def _legacy_key(input_path: Path, target_format: str) -> str:
    """Recompute the pre-#165 key (no pandoc-mode token) to seed a stale entry."""
    h = hashlib.sha256()
    h.update(orf_cli._hash_file(input_path).encode("utf-8"))
    h.update(target_format.encode("utf-8"))
    return h.hexdigest()


def test_real_mode_ignores_legacy_fake_pdf_cache_entry(
    cache_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Issue #165: a 125-byte fake PDF entry under the old key is never served."""
    monkeypatch.setattr(orf_cli, "_FAKE_PANDOC_ACTIVE", False)
    input_md = tmp_path / "input.md"
    input_md.write_text("# Hello\n\nWorld.\n", encoding="utf-8")

    # Simulate the empty PDF skeleton the fake-pandoc stub left on disk.
    legacy = cache_dir / "orf" / f"{_legacy_key(input_md, 'pdf')}.pdf"
    legacy.parent.mkdir(parents=True)
    legacy.write_bytes(b"%PDF-1.4\n%%EOF\n")

    real_key = _cache_key_apply_md(input_md, "pdf", None, None, None)
    output_path = tmp_path / "result.pdf"
    assert _check_cache(real_key, output_path, ".pdf") is False
    assert not output_path.exists()


def test_cache_write_is_atomic(cache_dir: Path, tmp_path: Path) -> None:
    """Real-mode cache write leaves no .tmp residue behind."""
    output_path = tmp_path / "out.docx"
    output_path.write_bytes(b"real converted content")

    _write_cache(FAKE_KEY, output_path, ".docx")

    orf_dir = _cached_file(cache_dir, ".docx").parent
    residue = [p.name for p in orf_dir.iterdir() if p.name.endswith(".tmp")]
    assert residue == []
    assert _cached_file(cache_dir, ".docx").exists()
