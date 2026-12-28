"""Shared CLI support helpers: content-addressed cache and JSON/error output.

Extracted from :mod:`orf.cli` as part of the B3 CLI thin/freeze work (#172).
The names are re-exported from :mod:`orf.cli` for backward compatibility:
command modules and tests import them from there.

The fake-pandoc cache gate (``_FAKE_PANDOC_ACTIVE``) stays owned by
:mod:`orf.cli`, where the fake-pandoc seam lives. It is read through
:func:`_fake_pandoc_active` at call time so monkeypatching
``orf.cli._FAKE_PANDOC_ACTIVE`` (tests / the CLI seam) is observed here.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path
from typing import Any, Optional

from orf.logging import get_logger

# ========== A6: Content-addressed cache (~/.omni_cache/orf/) ==========
# Re-runs of the same input+config skip the expensive conversion (pandoc,
# openpyxl, etc.) and just copy the cached <sha256>.<ext> to the output
# path. The cache root can be overridden with the OMNI_CACHE_DIR env var
# (used by tests). Mode 0o700 protects any sensitive content.
# CACHE_DIR_NAME is the per-module subdirectory under OMNI_CACHE_DIR.
CACHE_DIR_NAME = "orf"
_cache_logger = get_logger("cli.cache")


def _fake_pandoc_active() -> bool:
    """Return the fake-pandoc cache gate owned by :mod:`orf.cli`.

    Imported lazily: ``orf.cli`` imports this module at import time, so a
    module-level import would be circular. By call time ``orf.cli`` is fully
    loaded.
    """
    from orf.cli import _FAKE_PANDOC_ACTIVE

    return _FAKE_PANDOC_ACTIVE


def _cache_root() -> Path:
    """Return the ORF cache root, creating it (mode 0o700) on first access.

    The env var is read at call-time (not at import-time) so tests can
    override it via monkeypatch.setenv() before any call.
    """
    root = Path(
        os.environ.get("OMNI_CACHE_DIR", str(Path.home() / ".omni_cache"))
    ) / CACHE_DIR_NAME
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    return root


def _cache_enabled() -> bool:
    """Fake-pandoc runs must never read or write the shared cache (issue #429).

    The fake seam replaces pandoc with a fixed-template stub, so its output
    carries no relation to the input. Caching it poisons real runs that later
    hit the same content key. Only the *installed* stub disables the cache.
    """
    return not _fake_pandoc_active()


def _pandoc_mode_token() -> str:
    """Cache-key discriminator for the pandoc backend (issue #165).

    Entries written by the fake-pandoc stub (before #429 stopped new writes)
    are still on disk. Without this token a real run computes exactly the same
    content key and copies a 125-byte empty PDF skeleton instead of converting.
    The token is a fixed string per mode -- never a path, mtime or version that
    could drift between runs.
    """
    return "pandoc-mode=fake" if _fake_pandoc_active() else "pandoc-mode=real"


def _hash_file(path: Path) -> str:
    """SHA-256 hex digest of a file, read in 8192-byte chunks (avoids loading the entire file into memory).

    This is used by the cache key functions so that large input files (e.g.
    14 MB+) are not fully read into memory just to check cache membership.
    """
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def _cache_key_apply_md(
    input_path: Path,
    target_format: str,
    manifest_path: Optional[Path],
    template: Optional[str],
    images_json: Optional[str],
) -> str:
    """sha256(input_bytes + target_format + pandoc_mode + manifest_bytes + template_bytes + images_json_bytes).

    Each "config" element that can change the conversion output is hashed
    in. Any change to input, target_format, pandoc backend (real vs fake,
    issue #165), manifest content, template content, or images.json content
    yields a different cache key and forces a fresh conversion.
    """
    h = hashlib.sha256()
    h.update(_hash_file(input_path).encode("utf-8"))
    h.update(target_format.encode("utf-8"))
    h.update(_pandoc_mode_token().encode("utf-8"))
    if manifest_path is not None and manifest_path.exists():
        h.update(_hash_file(manifest_path).encode("utf-8"))
    if template:
        tp = Path(template)
        if tp.exists():
            h.update(_hash_file(tp).encode("utf-8"))
    if images_json:
        ip = Path(images_json)
        if ip.exists():
            h.update(_hash_file(ip).encode("utf-8"))
    return h.hexdigest()


def _cache_key_apply_xliff(
    input_path: Path,
    xliff_path: Path,
    fmt: str,
    images_json: Optional[str],
) -> str:
    """sha256(input_bytes + xliff_bytes + format + images_json_bytes)."""
    h = hashlib.sha256()
    h.update(_hash_file(input_path).encode("utf-8"))
    h.update(_hash_file(xliff_path).encode("utf-8"))
    h.update(fmt.encode("utf-8"))
    if images_json:
        ip = Path(images_json)
        if ip.exists():
            h.update(_hash_file(ip).encode("utf-8"))
    return h.hexdigest()


def _check_cache(cache_key: str, output_path: Path, ext: str, no_cache: bool = False) -> bool:
    """If cached, copy to ``output_path`` and return True. Honors ``--no-cache``."""
    if not _cache_enabled():
        return False
    if no_cache:
        return False
    cache_file = _cache_root() / f"{cache_key}{ext}"
    if cache_file.exists():
        output_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(cache_file, output_path)
        _cache_logger.info(f"Cache hit: {cache_file} -> {output_path}")
        return True
    return False


def _write_cache(cache_key: str, output_path: Path, ext: str, no_cache: bool = False) -> None:
    """Copy ``output_path`` into the cache for next run. Honors ``--no-cache``."""
    if not _cache_enabled():
        return
    if no_cache:
        return
    if not output_path.exists():
        return
    cache_file = _cache_root() / f"{cache_key}{ext}"
    cache_file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp_file = cache_file.with_suffix(cache_file.suffix + ".tmp")
    try:
        shutil.copy(output_path, tmp_file)
        os.replace(tmp_file, cache_file)  # atomic replace: no half-written file on interrupt
    finally:
        if tmp_file.exists():
            tmp_file.unlink(missing_ok=True)
    _cache_logger.debug(f"Cache miss: wrote {cache_file}")


def _clear_orf_cache() -> int:
    """Remove all cached ORF files. Returns the number of files removed."""
    root = _cache_root()
    if not root.exists():
        return 0
    count = sum(1 for _ in root.iterdir())
    shutil.rmtree(root)
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    return count


def _error_item_to_dict(e: Any) -> dict[str, Any]:
    """Normalize error items (ErrorDetail or str) to dict for JSON output."""
    from orf.errors_contract import error_contract_fields

    if hasattr(e, 'code'):
        return {
            'code': e.code,
            'message': e.message,
            'recovery_strategy': e.recovery_strategy.value if e.recovery_strategy else None,
            **error_contract_fields(e.code),
        }
    return {
        'code': 'UNKNOWN',
        'message': str(e),
        'recovery_strategy': None,
        **error_contract_fields('UNKNOWN'),
    }


def _error_item_to_str(e: Any) -> str:
    """Normalize error items (ErrorDetail or str) to string."""
    return e.message if hasattr(e, 'message') else str(e)


def _warning_item_to_dict(w: Any) -> dict[str, str]:
    """Normalize warning items (WarningDetail or str) to dict for JSON output."""
    if hasattr(w, 'code'):
        return {'code': w.code, 'message': w.message}
    return {'code': 'UNKNOWN', 'message': str(w)}


def _safe_json_dumps(data: dict) -> str:
    """Serialize data to JSON, filtering non-serializable metadata values."""
    cleaned = dict(data)
    if 'metadata' in cleaned:
        cleaned['metadata'] = _sanitize_for_json(cleaned['metadata'])
    return json.dumps(cleaned, indent=2, default=str)


def _sanitize_for_json(obj: Any) -> Any:
    """Recursively sanitize objects for JSON serialization."""
    if isinstance(obj, dict):
        return {k: _sanitize_for_json(v) for k, v in obj.items()}
    elif isinstance(obj, (list, tuple)):
        return [_sanitize_for_json(item) for item in obj]
    elif isinstance(obj, (str, int, float, bool, type(None))):
        return obj
    else:
        return str(type(obj).__name__)
