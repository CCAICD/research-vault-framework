"""
Source Lifecycle Manager for Zotero-BibTeX → Source Markdown Sync.

Manages deactivation (quarantine) and revive of source Markdowns when
collection policy labels change. Uses a hidden quarantine folder with
a structured deactivation index for tracking excluded sources.

Quarantine folder: .research_os_excluded_sources/ (vault root)
Index file: _deactivation_index.json
"""

import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

QUARANTINE_DIR_NAME = ".research_os_excluded_sources"
DEACTIVATION_INDEX_FILE = "_deactivation_index.json"


# ---------------------------------------------------------------------------
# Deactivation index management
# ---------------------------------------------------------------------------

def quarantine_dir(vault_root: Path) -> Path:
    """Return the absolute quarantine directory path."""
    return vault_root / QUARANTINE_DIR_NAME


def deactivation_index_path(vault_root: Path) -> Path:
    """Return path to the deactivation index JSON file."""
    return quarantine_dir(vault_root) / DEACTIVATION_INDEX_FILE


def load_deactivation_index(vault_root: Path) -> dict[str, dict[str, Any]]:
    """Load _deactivation_index.json from quarantine directory."""
    idx_path = deactivation_index_path(vault_root)
    if not idx_path.exists():
        return {}
    try:
        with open(idx_path, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict):
                return data
    except (json.JSONDecodeError, OSError) as e:
        logger.warning("Failed to load deactivation index: %s", e)
    return {}


def save_deactivation_index(
    vault_root: Path,
    index: dict[str, dict[str, Any]],
) -> None:
    """Persist deactivation index to disk."""
    idx_dir = quarantine_dir(vault_root)
    idx_dir.mkdir(parents=True, exist_ok=True)
    idx_path = idx_dir / DEACTIVATION_INDEX_FILE
    try:
        with open(idx_path, "w", encoding="utf-8") as f:
            json.dump(index, f, ensure_ascii=False, indent=2, default=str)
    except OSError as e:
        logger.error("Failed to save deactivation index: %s", e)


# ---------------------------------------------------------------------------
# Deactivation detection
# ---------------------------------------------------------------------------

def detect_deactivation_candidates(
    cp_result: dict[str, Any],
    registry: dict[str, dict[str, Any]],
    bib_entries: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """Detect existing sources that are now excluded by collection policy.

    Args:
        cp_result: Output of evaluate_collection_policy().
            Must contain per_entry_labels dict.
        registry: citation_key → registry_entry from file_registry.json.
        bib_entries: citation_key → BibTeX entry dict.

    Returns:
        List of deactivation candidate dicts:
        [{citation_key, markdown_path, title, excluding_rule, ...}]
    """
    labels = cp_result.get("per_entry_labels", {})
    candidates: list[dict[str, Any]] = []

    for cite_key, entry in bib_entries.items():
        label = labels.get(cite_key, "")
        if label != "exclude":
            continue

        reg = registry.get(cite_key, {})
        md_path = reg.get("markdown_path")
        if not md_path:
            continue

        candidates.append({
            "citation_key": cite_key,
            "markdown_path": md_path,
            "title": entry.get("title", reg.get("title", "N/A")),
            "doi": entry.get("doi", reg.get("doi", "")),
            "authors": entry.get("author", reg.get("authors", "")),
            "year": entry.get("year", reg.get("year", "")),
            "excluding_rule": "collection_policy",
            "deactivation_reason": (
                f"Excluded by collection policy "
                f"(triggered {datetime.now(timezone.utc).isoformat()})"
            ),
        })

    return candidates


# ---------------------------------------------------------------------------
# Quarantine operation
# ---------------------------------------------------------------------------

def quarantine_source(
    vault_root: Path,
    citation_key: str,
    source_path: str,
    excluding_rule: str,
    deactivation_reason: str,
    yaml_snapshot: dict[str, Any],
) -> dict[str, Any]:
    """Move a source Markdown from 01_Sources/ to quarantine.

    Preserves subdirectory structure relative to 01_Sources/.

    Returns:
        dict with quarantine metadata for _deactivation_index.json.
    """
    from pathlib import Path as _Path

    qdir = quarantine_dir(vault_root)
    src_path = vault_root / source_path

    if not src_path.exists():
        logger.warning("Source not found for quarantine: %s", source_path)
        return {}

    # Determine relative path within sources_root/ to preserve structure
    # Prefer config-driven path, fall back to hardcoded default
    _sources_root_name = "01_Sources"
    try:
        from pathlib import Path as _Path
        _skill_dir = vault_root / ".agents" / "tools" / "research_os_sync"
        _config_path = _skill_dir / "sync_config.yaml"
        if _config_path.exists():
            from ruamel.yaml import YAML
            _yaml = YAML()
            with open(_config_path, "r", encoding="utf-8") as _f:
                _config = _yaml.load(_f)
            if _config:
                _sources_root_name = _config.get("paths", {}).get(
                    "sources_root", _sources_root_name)
    except Exception:
        pass
    sources_root = vault_root / _sources_root_name
    try:
        rel_parts = src_path.relative_to(sources_root).parts
    except ValueError:
        rel_parts = (src_path.name,)

    # Build quarantine path preserving subdirectory structure
    q_subdir = qdir
    for part in rel_parts[:-1]:  # skip filename
        q_subdir = q_subdir / part
    q_subdir.mkdir(parents=True, exist_ok=True)

    q_path = q_subdir / src_path.name

    # Build metadata entry
    entry = {
        "citation_key": citation_key,
        "title": yaml_snapshot.get("title", "N/A"),
        "doi": yaml_snapshot.get("doi", ""),
        "authors": yaml_snapshot.get("authors", ""),
        "year": yaml_snapshot.get("year", ""),
        "original_path": str(src_path.relative_to(vault_root) if src_path.is_relative_to(vault_root) else source_path),
        "quarantine_path": str(q_path.relative_to(vault_root) if q_path.is_relative_to(vault_root) else q_path),
        "deactivated_date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "excluding_rule": excluding_rule,
        "deactivation_reason": deactivation_reason,
        "yaml_snapshot": yaml_snapshot,
        "revive_candidate": True,
    }

    # Move file (only in apply mode; dry-run skips this)
    logger.info(
        "Quarantining %s → %s",
        entry["original_path"], entry["quarantine_path"],
    )
    # Note: actual file move is done by caller (sync_sources.py) in apply mode.
    # This function only prepares metadata.

    return entry


# ---------------------------------------------------------------------------
# Revive detection
# ---------------------------------------------------------------------------

def normalize_doi(doi: str) -> str:
    """Normalize a DOI string for comparison."""
    if not doi:
        return ""
    return re.sub(r"^https?://(dx\.)?doi\.org/", "", doi).strip().lower()


def compute_title_similarity(title1: str, title2: str) -> float:
    """Compute Jaccard similarity of word sets from normalized titles."""
    if not title1 or not title2:
        return 0.0

    def _normalize(t: str) -> set[str]:
        # lowercase, remove punctuation, split by whitespace
        cleaned = re.sub(r"[^\w\s]", " ", t.lower())
        words = cleaned.split()
        # filter out very short tokens
        return {w for w in words if len(w) > 1}

    s1 = _normalize(title1)
    s2 = _normalize(title2)

    if not s1 or not s2:
        return 0.0

    intersection = s1 & s2
    union = s1 | s2
    return len(intersection) / len(union) if union else 0.0


def _first_author_surname(author_str: str) -> str:
    """Extract first author's surname from a BibTeX author string."""
    if not author_str:
        return ""
    first = author_str.split(" and ")[0].strip()
    return first.split(",")[0].strip().lower()


def _normalize_url(url: str) -> str:
    """Normalize URL for comparison (strip scheme, trailing slash, www)."""
    if not url:
        return ""
    cleaned = re.sub(r"^https?://(www\.)?", "", url.lower())
    return cleaned.rstrip("/")


def detect_revive_candidates(
    bib_entries: dict[str, dict[str, Any]],
    registry: dict[str, dict[str, Any]],
    deactivation_index: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """Detect new BibTeX entries that match quarantined sources.

    Checks new entries (not in registry with markdown_path) against
    the deactivation index.

    Match signals (in priority order):
      - doi_exact_match (strong)
      - title_author_year_match (strong: Jaccard ≥0.85 + author + year)
      - url_match (medium)
      - attachment_filename_match (medium)
      - title_match_only (medium: Jaccard ≥0.85 without author/year)

    Trigger: 1 strong OR ≥2 medium signals.

    Returns:
        List of revive candidate dicts.
    """
    if not deactivation_index:
        return []

    candidates: list[dict[str, Any]] = []

    for cite_key, entry in bib_entries.items():
        # Skip entries already in active registry
        if cite_key in registry and registry[cite_key].get("markdown_path"):
            continue

        entry_doi = normalize_doi(entry.get("doi", ""))
        entry_title = entry.get("title", "")
        entry_author = entry.get("author", "")
        entry_url = _normalize_url(entry.get("url", ""))
        entry_year = str(entry.get("year", ""))
        entry_first_author = _first_author_surname(entry_author)
        entry_source_file = entry.get("file", "")

        for qkey, qentry in deactivation_index.items():
            signals: list[dict[str, Any]] = []

            q_doi = normalize_doi(qentry.get("doi", ""))
            q_title = qentry.get("title", "")
            q_authors = qentry.get("authors", "")
            q_year = str(qentry.get("year", ""))
            q_url = _normalize_url(qentry.get("url", ""))
            q_first_author = _first_author_surname(q_authors)

            # Strong: DOI exact match
            if entry_doi and q_doi and entry_doi == q_doi:
                signals.append({"signal": "doi_exact_match", "strength": "strong"})

            # Strong: title + author + year
            title_sim = compute_title_similarity(entry_title, q_title)
            author_match = (
                entry_first_author
                and q_first_author
                and entry_first_author == q_first_author
            )
            year_match = entry_year and q_year and entry_year == q_year
            if title_sim >= 0.85 and author_match and year_match:
                signals.append({"signal": "title_author_year_match", "strength": "strong",
                                "title_similarity": round(title_sim, 3)})

            # Medium: URL match
            if entry_url and q_url and entry_url == q_url:
                signals.append({"signal": "url_match", "strength": "medium"})

            # Medium: attachment filename similarity
            if entry_source_file and qentry.get("yaml_snapshot", {}).get("source_file"):
                q_file = qentry["yaml_snapshot"].get("source_file", "")
                if _filename_basename_match(entry_source_file, q_file):
                    signals.append({"signal": "attachment_filename_match", "strength": "medium"})

            # Medium: title only
            if title_sim >= 0.85:
                signals.append({"signal": "title_match_only", "strength": "medium",
                                "title_similarity": round(title_sim, 3)})

            if not signals:
                continue

            strong_count = sum(1 for s in signals if s["strength"] == "strong")
            medium_count = sum(1 for s in signals if s["strength"] == "medium")

            if strong_count >= 1 or medium_count >= 2:
                confidence = "high" if strong_count >= 1 else (
                    "medium" if medium_count >= 2 else "low"
                )
                candidates.append({
                    "new_key": cite_key,
                    "quarantined_key": qkey,
                    "quarantined_title": q_title,
                    "quarantined_path": qentry.get("quarantine_path", ""),
                    "match_signals": signals,
                    "confidence": confidence,
                })
                break  # first match wins

    return candidates


def _filename_basename_match(path1: str, path2: str) -> bool:
    """Check if two file paths share the same base filename."""
    try:
        b1 = Path(path1).stem.lower()
        b2 = Path(path2).stem.lower()
        return b1 == b2 and len(b1) > 5  # require meaningful filename
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Revive operation
# ---------------------------------------------------------------------------

def revive_source(
    vault_root: Path,
    quarantined_key: str,
    new_key: str,
    yaml_updates: dict[str, Any],
    deactivation_index: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Restore a quarantined source to 01_Sources/.

    Reads quarantine metadata from deactivation_index, moves file back
    to its original subdirectory (or a sensible location), updates YAML
    citation_key and other fields per yaml_updates, marks the index entry
    as revived.

    Note: actual file move and YAML update are done by the caller.
    This function returns the plan.

    Returns:
        dict with revive plan: {original_path, restore_path, yaml_updates, key_migration}
    """
    if quarantined_key not in deactivation_index:
        logger.warning("Quarantined key not found in index: %s", quarantined_key)
        return {}

    qentry = deactivation_index[quarantined_key]

    plan = {
        "quarantined_key": quarantined_key,
        "new_key": new_key,
        "original_path": qentry.get("original_path", ""),
        "quarantine_path": qentry.get("quarantine_path", ""),
        "yaml_updates": yaml_updates,
        "key_migration": {
            "old_key": quarantined_key,
            "new_key": new_key,
        },
        "revive_date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
    }

    # Mark as revived in index
    qentry["revive_candidate"] = False
    qentry["revived_date"] = plan["revive_date"]
    qentry["revived_to_key"] = new_key
    qentry["previous_key"] = quarantined_key

    return plan
