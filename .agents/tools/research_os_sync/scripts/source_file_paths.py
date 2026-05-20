"""
Portable source file path utilities for Zotero-BibTeX → Source Markdown Sync.

Converts between three representations of Zotero attachment paths:

  raw      – BibTeX ``file`` field (semicolon-separated, MIME-type suffixes)
  portable – ``${ZOTERO_STORAGE_DIR}/<storage_key>/<filename>``  (YAML frontmatter)
  resolved – real absolute path on the current machine

This module is **pure functions only** — no config-file reads, no I/O beyond
Path operations.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# Template variable used in portable paths
PORTABLE_VAR = "${ZOTERO_STORAGE_DIR}"


# ---------------------------------------------------------------------------
# Normalisation helpers
# ---------------------------------------------------------------------------

def _to_fwd_slash(path_str: str) -> str:
    """Normalise all backslashes to forward slashes."""
    return path_str.replace("\\", "/")


def _strip_trailing_slash(path_str: str) -> str:
    """Strip a single trailing slash if present."""
    return path_str.rstrip("/")


def _looks_like_portable(path_str: str) -> bool:
    """Return True if *path_str* starts with ``${ZOTERO_STORAGE_DIR}``."""
    return path_str.strip().startswith(PORTABLE_VAR)


# ---------------------------------------------------------------------------
# make_portable_from_bibtex_file  (raw BibTeX ``file`` field → portable)
# ---------------------------------------------------------------------------

def make_portable_from_bibtex_file(
    raw_file_field: str,
    zotero_storage_dir: str,
    path_mappings: list[dict[str, str]] | None = None,
) -> str | None:
    """Convert a raw BibTeX ``file`` field to portable form.

    Parameters
    ----------
    raw_file_field:
        The raw ``file`` field from a Zotero Better-BibTeX export, e.g.
        ``D:\\...\\storage\\KEY\\paper.pdf; ...:application/pdf``.
    zotero_storage_dir:
        The canonical Zotero storage root (forward slashes), e.g.
        ``D:/Zotero/storage``.
    path_mappings:
        Optional remapping rules from ``sync_config.yaml``.

    Returns
    -------
    Portable path (``${ZOTERO_STORAGE_DIR}/KEY/filename.pdf``) or **None**
    if the field is empty / unparseable / outside the Zotero storage tree.
    """
    if not raw_file_field or not zotero_storage_dir:
        return None

    # Import here to avoid circular dependency at module level
    from bibtex_parser import _parse_zotero_file_field

    parsed = _parse_zotero_file_field(raw_file_field, path_mappings)
    if not parsed:
        return None

    # Take the first path that has a resolved_path
    resolved_path = ""
    for entry in parsed:
        rp = entry.get("resolved_path", entry.get("path", ""))
        if rp:
            resolved_path = rp
            break

    if not resolved_path:
        return None

    return _extract_portable_from_resolved(resolved_path, zotero_storage_dir)


# ---------------------------------------------------------------------------
# make_portable_from_source_path  (YAML ``source_file`` → portable)
# ---------------------------------------------------------------------------

def make_portable_from_source_path(
    source_file_value: str,
    zotero_storage_dir: str,
    path_mappings: list[dict[str, str]] | None = None,
) -> tuple[str | None, str]:
    """Convert a YAML ``source_file`` value to portable form.

    Parameters
    ----------
    source_file_value:
        The ``source_file`` from a source Markdown's YAML frontmatter — may
        already be portable, may be an absolute path, or may be empty.
    zotero_storage_dir:
        The canonical Zotero storage root (forward slashes).
    path_mappings:
        Optional remapping rules (applied to resolve the path before
        extracting the relative portion).

    Returns
    -------
    ``(portable_path_or_None, category)`` where *category* is one of:

    * ``"already_portable"`` — the value already uses ``${ZOTERO_STORAGE_DIR}``
    * ``"convertible"`` — successfully converted from absolute → portable
    * ``"outside_zotero_storage"`` — absolute path not under the storage root
    * ``"missing_or_empty"`` — empty / whitespace-only value
    """
    if not source_file_value or not source_file_value.strip():
        return None, "missing_or_empty"

    val = source_file_value.strip()

    # Already portable — return as-is
    if _looks_like_portable(val):
        return val, "already_portable"

    # Try to resolve any path-mapping redirects first, then check
    resolved = _apply_mappings(val, path_mappings)
    if resolved is None:
        return None, "outside_zotero_storage"

    portable = _extract_portable_from_resolved(resolved, zotero_storage_dir)
    if portable is None:
        return None, "outside_zotero_storage"

    return portable, "convertible"


# ---------------------------------------------------------------------------
# resolve_source_file  (portable or absolute → real absolute path)
# ---------------------------------------------------------------------------

def resolve_source_file(
    source_file_str: str,
    zotero_storage_dir: str,
    path_mappings: list[dict[str, str]] | None = None,
) -> str | None:
    """Resolve a portable or absolute *source_file* to a real absolute path.

    Parameters
    ----------
    source_file_str:
        A portable path (``${ZOTERO_STORAGE_DIR}/...``) or an absolute path.
    zotero_storage_dir:
        The canonical Zotero storage root (forward slashes).
    path_mappings:
        Optional remapping rules.

    Returns
    -------
    Real absolute filesystem path (platform-native separators), or **None**
    if the input is empty.
    """
    if not source_file_str or not source_file_str.strip():
        return None

    val = source_file_str.strip()

    # Portable → expand the variable
    if _looks_like_portable(val) and zotero_storage_dir:
        # Replace the template variable with the real storage dir
        zsd = _to_fwd_slash(zotero_storage_dir).rstrip("/")
        expanded = val.replace(PORTABLE_VAR, zsd, 1)
    else:
        expanded = val

    # Apply path-mapping remaps (e.g. symlink redirects)
    resolved = _apply_mappings(expanded, path_mappings)
    if resolved is None:
        resolved = expanded

    # Normalise to platform-native separators
    return str(Path(resolved))


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _extract_portable_from_resolved(
    resolved_path: str,
    zotero_storage_dir: str,
) -> str | None:
    """Extract the ``storage_key/filename`` portion from a resolved path.

    Returns the portable form (``${ZOTERO_STORAGE_DIR}/key/file``) or **None**
    if the resolved path does not live under *zotero_storage_dir*.
    """
    if not resolved_path or not zotero_storage_dir:
        return None

    norm_path = _to_fwd_slash(resolved_path)
    norm_root = _strip_trailing_slash(_to_fwd_slash(zotero_storage_dir))

    # Case-insensitive comparison on Windows
    norm_path_l = norm_path.lower()
    norm_root_l = norm_root.lower()

    if not norm_path_l.startswith(norm_root_l):
        return None

    # Storage root must be followed by '/' (or be exactly the root)
    suffix = norm_path[len(norm_root):]
    if suffix and not suffix.startswith("/"):
        return None

    relative = suffix.lstrip("/")
    if not relative:
        return None

    return f"{PORTABLE_VAR}/{relative}"


def _apply_mappings(
    path_str: str,
    mappings: list[dict[str, str]] | None,
) -> str | None:
    """Apply *path_mappings* to *path_str*, returning the remapped path.

    Returns **None** when no mapping applies and the path is neither an
    existing absolute path nor a portable template string (caller decides).
    """
    if not mappings or not path_str:
        return path_str

    norm = _to_fwd_slash(path_str)

    for m in mappings:
        src = _to_fwd_slash(m["from"]).rstrip("/").lower()
        dst = _to_fwd_slash(m["to"]).rstrip("/")
        if norm.lower().startswith(src):
            suffix = norm[len(src):]
            resolved = dst + suffix
            return resolved

    return path_str
