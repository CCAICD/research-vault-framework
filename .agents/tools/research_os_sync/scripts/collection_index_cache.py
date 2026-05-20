"""
Collection Index Cache for Zotero-BibTeX → Source Markdown Sync.

Caches the citation_key → collection_paths index to avoid re-parsing
39 library-*.bib files on every dry-run. Invalidates on any bib file change.

Cache structure (collection_index_cache.json):
{
  "cache_version": 1,
  "created_at": "2026-05-15T...",
  "export_dir": "D:\\...",
  "bib_files": {"library-*.bib": {"sha256": "...", "size": N}},
  "index": {"cite_key": ["path", ...]},
  "index_stats": {"keys_in_collection_index": N, ...}
}
"""

import hashlib
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

CACHE_VERSION = 1


def build_file_manifest(export_dir: Path, glob_pattern: str) -> dict[str, dict[str, Any]]:
    """Build a manifest of collection bib files with sha256 and size.

    Returns {filename: {"sha256": hex, "size": bytes}}
    """
    manifest: dict[str, dict[str, Any]] = {}
    if not export_dir.exists():
        return manifest

    for bf in sorted(export_dir.glob(glob_pattern)):
        try:
            file_bytes = bf.read_bytes()
            manifest[bf.name] = {
                "sha256": hashlib.sha256(file_bytes).hexdigest(),
                "size": len(file_bytes),
            }
        except OSError as e:
            logger.warning("Failed to read %s for manifest: %s", bf.name, e)

    return manifest


def load_cache(cache_path: Path) -> dict[str, Any] | None:
    """Load collection index cache if it exists and is valid JSON."""
    if not cache_path.exists():
        return None
    try:
        with open(cache_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and data.get("cache_version") == CACHE_VERSION:
            return data
        logger.info("Cache version mismatch, ignoring.")
        return None
    except (json.JSONDecodeError, OSError) as e:
        logger.warning("Failed to load collection index cache: %s", e)
        return None


def is_cache_valid(
    cache: dict[str, Any],
    export_dir: Path,
    glob_pattern: str,
) -> bool:
    """Check if cached manifest matches current bib files on disk.

    Returns True if every file in the manifest exists with same sha256 and size,
    and every current bib file is covered by the manifest.
    """
    cached_files = cache.get("bib_files", {})
    if not cached_files:
        return False

    current_files = build_file_manifest(export_dir, glob_pattern)

    # Must have same set of filenames
    if set(cached_files.keys()) != set(current_files.keys()):
        logger.info(
            "Cache invalid: file set changed (cached=%d current=%d)",
            len(cached_files), len(current_files),
        )
        return False

    # Each file must match sha256 and size
    for fname, meta in cached_files.items():
        cur = current_files.get(fname)
        if cur is None:
            logger.info("Cache invalid: %s no longer exists", fname)
            return False
        if meta.get("sha256") != cur.get("sha256"):
            logger.info("Cache invalid: %s sha256 changed", fname)
            return False
        if meta.get("size") != cur.get("size"):
            logger.info("Cache invalid: %s size changed", fname)
            return False

    return True


def save_cache(
    cache_path: Path,
    export_dir: Path,
    glob_pattern: str,
    index: dict[str, list[str]],
    index_stats: dict[str, Any],
) -> None:
    """Persist collection index cache to disk."""
    try:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        manifest = build_file_manifest(export_dir, glob_pattern)
        cache = {
            "cache_version": CACHE_VERSION,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "export_dir": str(export_dir),
            "glob_pattern": glob_pattern,
            "bib_files": manifest,
            "index": index,
            "index_stats": index_stats,
        }
        with open(cache_path, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False, indent=2, default=str)
        logger.info(
            "Collection index cache saved: %d keys, %d bib files",
            len(index), len(manifest),
        )
    except OSError as e:
        logger.warning("Failed to save collection index cache: %s", e)
