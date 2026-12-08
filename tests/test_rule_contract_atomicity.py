"""Regression tests for the atomicity rules in docs/rules/conversion-contract.md.

R4 (atomic publish, no half-written artifact) and R5 (only a validated artifact
enters the cache) had no test evidence at all until this file existed - which
is exactly what ``scripts/check_decision_layer.py`` reports as "an untested
rule is a wish".

Both rules protect the same failure mode: a broken artifact that survives the
run. A leftover ``.result.<hash>`` file or a poisoned cache entry turns the next
run into "fast and wrong", and nothing in the logs says so.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC = REPO_ROOT / "src"

BAD_MD = b"---\nsource_lang: en\ntarget_lang: zh\n---\n\n# Bad\n\n\xff\xfe\x00 broken\n"
GOOD_MD = b"---\nsource_lang: en\ntarget_lang: zh\n---\n\n# Title\n\nHello.\n"


def _run_apply_md(args: list[str], cache_dir: Path) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(SRC) + (
        os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else ""
    )
    env["OMNI_CACHE_DIR"] = str(cache_dir)
    # ORF#136: the suite's CI job sets OMNI_TEST_FAKE_PANDOC=1, which turns
    # subprocess.run into a *successful* stub. These cases assert on real
    # cache-eligibility rules, so the stub must not be active here.
    env.pop("OMNI_TEST_FAKE_PANDOC", None)
    return subprocess.run(
        [sys.executable, "-m", "orf", "apply-md", *args],
        capture_output=True,
        text=True,
        env=env,
    )


def test_failed_conversion_leaves_no_partial_artifact(tmp_path: Path) -> None:
    """R4: a failure must leave the output directory exactly as it found it."""
    src = tmp_path / "bad.md"
    src.write_bytes(BAD_MD)
    out_dir = tmp_path / "out"
    out_dir.mkdir()

    proc = _run_apply_md(
        [str(src), "--target-format", "html", "-o", str(out_dir / "bad.html")],
        tmp_path / "cache",
    )

    assert proc.returncode != 0, proc.stdout
    leftovers = [p.name for p in out_dir.iterdir()]
    assert leftovers == [], f"failure left files behind: {leftovers}"


def test_failed_conversion_writes_no_cache_entry(tmp_path: Path) -> None:
    """R5: a poison artifact must never reach the cache.

    Once a broken artifact is cached every later run reports "cache hit" and
    copies it - the failure becomes silent and permanent.
    """
    src = tmp_path / "bad.md"
    src.write_bytes(BAD_MD)
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    cache_dir = tmp_path / "cache"

    proc = _run_apply_md(
        [str(src), "--target-format", "html", "-o", str(out_dir / "bad.html")],
        cache_dir,
    )

    assert proc.returncode != 0, proc.stdout
    cached = [p for p in cache_dir.rglob("*") if p.is_file()] if cache_dir.exists() else []
    assert cached == [], f"failure wrote cache entries: {cached}"


def test_successful_conversion_is_cached(tmp_path: Path) -> None:
    """R5: the positive half - success does populate the cache.

    Without this, the previous test would also pass if caching were simply
    broken off, which would hide the rule rather than enforce it.
    """
    src = tmp_path / "good.md"
    src.write_bytes(GOOD_MD)
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    cache_dir = tmp_path / "cache"

    proc = _run_apply_md(
        [str(src), "--target-format", "html", "-o", str(out_dir / "good.html")],
        cache_dir,
    )

    assert proc.returncode == 0, proc.stderr
    assert (out_dir / "good.html").exists()
    cached = [p for p in cache_dir.rglob("*") if p.is_file()]
    assert cached, "successful conversion did not populate the cache"
