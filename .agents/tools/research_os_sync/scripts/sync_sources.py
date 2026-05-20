#!/usr/bin/env python3
"""
Zotero-BibTeX → Source Markdown Sync Tool (Main Orchestrator)

Reads a Zotero-exported .bib file, compares with existing source markdowns
in 01_Sources/, and generates a sync plan. Supports dry-run (default) and
apply modes.

Usage:
    python sync_sources.py --bib path/to/library.bib --dry-run
    python sync_sources.py --bib path/to/library.bib --apply [--allow-delete]

Environment:
    MINERU_API_TOKEN    MinerU API token (optional; skip MinerU if not set)

Safety:
    - Dry-run by default; no files are modified unless --apply is passed
    - YAML changes require explicit user confirmation
    - Renames are conservative (only major semantic changes trigger)
    - sync_lock: true prevents all modifications to a source file
    - Deletions require --allow-delete → quarantine (never permanent)
    - Requires clean git working tree for --apply
"""

import argparse
import json
import logging
import os
import re
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_DIR = SCRIPT_DIR.parent


def detect_vault_root(start: Path) -> Path:
    """Find the Obsidian vault root from a tool/script path."""
    for candidate in [start, *start.parents]:
        if (candidate / "01_Sources").exists() and (candidate / "AGENTS.md").exists():
            return candidate
    return SKILL_DIR.parents[2]


VAULT_ROOT = detect_vault_root(SKILL_DIR)

sys.path.insert(0, str(SCRIPT_DIR))

from bibtex_parser import (
    parse_bibtex_file,
    parse_bibtex_file_raw,
    generate_parse_diagnostic,
    load_path_mappings,
    compute_snapshot,
    compare_snapshots,
    compute_metadata_hash,
)
from yaml_normalizer import (
    read_frontmatter,
    compute_field_diff,
    has_manual_lock,
    HUMAN_MAINTAINED_FIELDS,
    UPDATABLE_FIELDS,
)
from file_router import (
    get_target_folder_with_part,
    get_part_capacity_status,
    generate_filename,
    resolve_filename_collision,
    build_file_registry,
    scan_source_markdowns,
    detect_basename_conflicts,
)
from source_file_paths import (
    make_portable_from_bibtex_file,
    make_portable_from_source_path,
    resolve_source_file,
)
from report_writer import (
    generate_report,
    save_report,
    save_summary_to_index,
    append_sync_history,
)

logger = logging.getLogger("sync_sources")


# ---------------------------------------------------------------------------
# Utility
# ---------------------------------------------------------------------------

def setup_logging(verbose: bool = False) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def load_json(filepath: Path) -> dict[str, Any]:
    if filepath.exists():
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                return json.load(f)
        except json.JSONDecodeError:
            logger.warning("Invalid JSON in %s, treating as empty", filepath)
    return {}


def save_json(filepath: Path, data: dict[str, Any]) -> None:
    filepath.parent.mkdir(parents=True, exist_ok=True)
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, default=str)


def check_git_clean(vault_root: Path) -> dict[str, Any]:
    """Check git working tree status. Returns clean, changes (porcelain), diff_stat."""
    import subprocess
    try:
        result = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=vault_root,
            capture_output=True,
            text=True,
            timeout=10,
        )
        if result.returncode != 0:
            return {"clean": True, "changes": "", "diff_stat": "", "error": "Not a git repo or git failed"}
        changes = result.stdout.strip()

        # Get git diff --stat
        diff_stat = ""
        try:
            dr = subprocess.run(
                ["git", "diff", "--stat"],
                cwd=vault_root,
                capture_output=True,
                text=True,
                timeout=10,
            )
            if dr.returncode == 0 and dr.stdout.strip():
                diff_stat = dr.stdout.strip()
        except Exception:
            pass

        return {"clean": not changes, "changes": changes, "diff_stat": diff_stat, "error": ""}
    except FileNotFoundError:
        return {"clean": True, "changes": "", "diff_stat": "", "error": "Git not found"}
    except Exception as e:
        return {"clean": True, "changes": "", "diff_stat": "", "error": str(e)}


# ---------------------------------------------------------------------------
# Entry classification: source-candidate vs citation-only
# ---------------------------------------------------------------------------

# Attachment extensions that qualify for source-candidate status
SOURCE_ATTACHMENT_EXTS: set[str] = {".pdf", ".doc", ".docx"}


def _has_valid_source_attachment(
    source_file: str,
    path_mappings: list[dict[str, str]] | None = None,
) -> tuple[bool, str | None, str]:
    """Check if a BibTeX file field contains a valid source attachment.

    A valid source attachment is a PDF or Word document that exists on disk.

    Returns: (has_attachment, resolved_path_or_None, reason)
    """
    if not source_file:
        return False, None, "missing_file_field"

    paths = _parse_zotero_file_field(source_file, path_mappings)
    for p in paths:
        resolved = p.get("resolved_path", p["path"])
        rp = Path(resolved)
        if rp.exists() and rp.suffix.lower() in SOURCE_ATTACHMENT_EXTS:
            return True, str(rp), "ok"
        elif rp.exists():
            return False, None, f"unsupported_type:{rp.suffix}"

    return False, None, "file_path_invalid"


def classify_entries(
    bib_entries: dict[str, dict[str, Any]],
    path_mappings: list[dict[str, str]] | None = None,
    file_registry: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Classify all BibTeX entries into source-candidates vs citation-only.

    KEY RULES:
      1. No valid PDF/Word attachment → default is citation-only (NOT an error)
      2. Existing source markdowns are NEVER downgraded to citation-only
      3. missing_attachment_source_expected ONLY for explicitly tagged entries
      4. Invalid attachment split by new vs existing source

    Returns dict with keys:
      source_candidates: valid PDF/Word attachment, eligible for MinerU/source creation
      citation_only_entries: no valid attachment → NOT creating source (normal, not error)
      invalid_attachment_entries: new entries with file field but path broken
      existing_source_invalid_attachment: existing source with broken attachment path (info only)
      missing_attachment_source_expected: explicitly tagged, no file field (needs attention)
      duplicate_classification: citation_variant / source_risk
    """
    reg = file_registry or {}
    existing_source_keys: set[str] = {
        k for k, v in reg.items() if v.get("markdown_path")
    }

    source_candidates: list[dict[str, Any]] = []
    citation_only: list[dict[str, Any]] = []
    invalid_attachment_new: list[dict[str, Any]] = []
    existing_source_invalid_attachment: list[dict[str, Any]] = []
    missing_expected: list[dict[str, Any]] = []

    for cite_key, entry in bib_entries.items():
        source_file = entry.get("source_file", "")
        has_att, resolved_path, reason = _has_valid_source_attachment(
            source_file, path_mappings,
        )
        has_existing_source = cite_key in existing_source_keys

        base = {
            "citation_key": cite_key,
            "title": entry.get("title", ""),
            "source_type": entry.get("source_type", ""),
            "doi": entry.get("doi", ""),
            "year": entry.get("year", ""),
        }

        if has_att and resolved_path:
            # Valid attachment → source candidate
            source_candidates.append({
                **base,
                "attachment_path": resolved_path,
                "attachment_type": Path(resolved_path).suffix.lower(),
                "has_existing_source": has_existing_source,
            })
        elif has_existing_source:
            # Existing source WITHOUT valid attachment — keep as source,
            # but flag attachment status for diagnostics
            if reason == "file_path_invalid":
                existing_source_invalid_attachment.append({
                    **base,
                    "reason": "file_path_invalid",
                    "source_file_raw": source_file[:150],
                })
            elif reason == "missing_file_field":
                missing_expected.append({
                    **base,
                    "reason": "missing_file_field__existing_source",
                })
            else:
                # Has existing source, no valid attachment, citation-only by attachment
                citation_only.append({
                    **base,
                    "reason": f"{reason}__existing_source",
                })
        elif reason == "file_path_invalid":
            # NEW entry, no existing source, file path broken
            invalid_attachment_new.append({
                **base,
                "reason": "file_path_invalid",
                "source_file_raw": source_file[:150],
            })
        else:
            # NEW entry, no existing source, no valid attachment → citation-only (default)
            citation_only.append({
                **base,
                "reason": reason if reason else "no_valid_attachment",
            })

    # Duplicate DOI classification
    from collections import Counter
    dois_list = [e["doi"] for e in bib_entries.values() if e.get("doi")]
    dup_dois = {doi for doi, c in Counter(dois_list).items() if c > 1}

    dup_classification: dict[str, list[dict[str, Any]]] = {
        "citation_variant": [],
        "source_risk": [],
    }

    for doi in sorted(dup_dois):
        keys = [k for k, e in bib_entries.items() if e.get("doi") == doi]
        sc_keys = [k for k in keys if k in {s["citation_key"] for s in source_candidates}]
        ci_keys = [k for k in keys if k not in set(sc_keys)]

        group = {
            "doi": doi,
            "keys": keys,
            "source_candidate_keys": sc_keys,
            "citation_only_keys": ci_keys,
        }

        if len(sc_keys) == 1 and len(ci_keys) >= 1:
            dup_classification["citation_variant"].append(group)
        elif len(sc_keys) >= 2:
            dup_classification["source_risk"].append(group)
        # else: all citation-only → not tracked (no issue)

    return {
        "source_candidates": source_candidates,
        "citation_only_entries": citation_only,
        "invalid_attachment_entries": invalid_attachment_new,
        "existing_source_invalid_attachment": existing_source_invalid_attachment,
        "missing_attachment_source_expected": missing_expected,
        "duplicate_classification": dup_classification,
        "key_changed_candidates": [],  # filled by detect_key_changed_candidates
    }


# ---------------------------------------------------------------------------
# Key-changed candidate detection
# ---------------------------------------------------------------------------

def detect_key_changed_candidates(
    bib_entries: dict[str, dict[str, Any]],
    file_registry: dict[str, dict[str, Any]],
    only_in_bib: set[str],
    only_in_src: set[str],
    vault_root: Path,
) -> list[dict[str, Any]]:
    """Detect orphaned sources that are likely key-changed candidates.

    Trigger rule (from sync_config.yaml key_migration_detection):
      - DOI exact match → single signal sufficient (strong)
      - ≥ 2 medium signals → trigger
      - Weak signals alone never trigger

    Signals:
      - strong:  doi_exact_match
      - medium:  normalized_title_similarity, normalized_url_match,
                 title_author_year_similarity, attachment_filename_similarity
      - weak:    zotero_storage_key_similarity

    Returns list of {orphan_key, new_key, similarity, evidence} dicts.
    """
    from yaml_normalizer import read_frontmatter
    from urllib.parse import urlparse

    kcc_list: list[dict[str, Any]] = []

    for orphan_key in sorted(only_in_src):
        orphan_path_str = file_registry.get(orphan_key, {}).get("markdown_path", "")
        if not orphan_path_str:
            continue
        orphan_path = vault_root / orphan_path_str
        orphan_fm = read_frontmatter(orphan_path)
        if not orphan_fm:
            continue

        orphan_doi = str(orphan_fm.get("doi", "")).strip().casefold()
        orphan_title = str(orphan_fm.get("title", "")).strip()
        orphan_url = str(orphan_fm.get("url", "")).strip()
        orphan_authors = orphan_fm.get("authors", [])
        orphan_year = str(orphan_fm.get("year", "")).strip()
        orphan_sf = str(orphan_fm.get("source_file", "")).strip()

        for new_key in sorted(only_in_bib):
            new_entry = bib_entries.get(new_key, {})
            new_doi = str(new_entry.get("doi", "")).strip().casefold()
            new_title = str(new_entry.get("title", "")).strip()
            new_url = str(new_entry.get("url", "")).strip()
            new_authors = new_entry.get("authors", [])
            new_year = str(new_entry.get("year", "")).strip()
            new_sf = str(new_entry.get("source_file", "")).strip()

            title_sim = _title_similarity(orphan_title, new_title)

            evidence: list[str] = []
            strong_count = 0
            medium_count = 0
            weak_count = 0

            # --- Strong signals ---
            if orphan_doi and new_doi and orphan_doi == new_doi:
                evidence.append("doi_exact_match")
                strong_count += 1

            # --- Medium signals ---
            # Normalized title similarity
            if title_sim >= 0.8:
                evidence.append(f"title_similarity={title_sim:.2f}")
                medium_count += 1

            # Normalized URL match (strip protocol, trailing slash)
            if orphan_url and new_url:
                ou = orphan_url.casefold().rstrip("/").replace("https://", "").replace("http://", "")
                nu = new_url.casefold().rstrip("/").replace("https://", "").replace("http://", "")
                if ou == nu:
                    evidence.append("url_exact_match")
                    medium_count += 1
                elif _title_similarity(ou, nu) >= 0.7:
                    evidence.append(f"url_similarity={_title_similarity(ou, nu):.2f}")
                    medium_count += 1

            # Title + author + year combined similarity
            if orphan_authors and new_authors:
                orphan_first = _first_author_surname(orphan_authors)
                new_first = _first_author_surname(new_authors)
                author_match = orphan_first == new_first
                year_match = orphan_year == new_year
                if author_match and year_match and title_sim >= 0.6:
                    evidence.append("title_author_year_match")
                    medium_count += 1

            # Attachment filename similarity
            if orphan_sf and new_sf:
                orphan_fname = Path(orphan_sf).stem.casefold()
                new_fname = Path(new_sf).stem.casefold()
                if _title_similarity(orphan_fname, new_fname) >= 0.7:
                    evidence.append(f"attachment_filename_sim={_title_similarity(orphan_fname, new_fname):.2f}")
                    medium_count += 1

            # --- Weak signals ---
            if orphan_sf and new_sf:
                orphan_dir = Path(orphan_sf).parent.name if Path(orphan_sf).parent else ""
                new_dir = Path(new_sf).parent.name if Path(new_sf).parent else ""
                if orphan_dir and orphan_dir == new_dir:
                    evidence.append("zotero_storage_key_match")
                    weak_count += 1

            # --- Trigger rule ---
            triggered = strong_count >= 1 or medium_count >= 2

            if triggered:
                kcc_list.append({
                    "orphan_key": orphan_key,
                    "new_key": new_key,
                    "orphan_markdown_path": orphan_path_str,
                    "orphan_title": orphan_title[:80],
                    "new_title": new_title[:80],
                    "similarity": title_sim,
                    "evidence": evidence,
                    "strong_count": strong_count,
                    "medium_count": medium_count,
                    "weak_count": weak_count,
                })

    return kcc_list


def _count_collection_bib_keys(bib_path: Path) -> int:
    """Count citation keys in a collection .bib file. Returns 0 on error."""
    try:
        from bibtex_parser import parse_bibtex_file
        return len(parse_bibtex_file(bib_path))
    except Exception:
        return 0


def _parse_zotero_file_field(
    file_field: str,
    path_mappings: list[dict[str, str]] | None = None,
) -> list[dict[str, str]]:
    """Parse Zotero file field. Delegates to bibtex_parser's implementation."""
    from bibtex_parser import _parse_zotero_file_field as _parser
    return _parser(file_field, path_mappings)


# ---------------------------------------------------------------------------
# Manual lock detection
# ---------------------------------------------------------------------------

def detect_locked_files(
    bib_entries: dict[str, dict[str, Any]],
    file_registry: dict[str, dict[str, Any]],
    vault_root: Path,
) -> list[dict[str, Any]]:
    """Detect source files with sync_lock: true that must be skipped."""
    locked: list[dict[str, Any]] = []
    for cite_key, reg_entry in file_registry.items():
        md_rel_path = reg_entry.get("markdown_path", "")
        if not md_rel_path:
            continue
        md_path = vault_root / md_rel_path
        if has_manual_lock(md_path):
            locked.append({
                "citation_key": cite_key,
                "markdown_path": md_rel_path,
                "title": reg_entry.get("title", ""),
                "reason": "sync_lock: true in YAML frontmatter",
            })
    return locked


# ---------------------------------------------------------------------------
# YAML change plan
# ---------------------------------------------------------------------------

def build_yaml_change_plan(
    diff: dict[str, Any],
    bib_entries: dict[str, dict[str, Any]],
    file_registry: dict[str, dict[str, Any]],
    vault_root: Path,
    locked_keys: set[str],
) -> list[dict[str, Any]]:
    """Build YAML change plan, skipping locked files."""
    yaml_changes: list[dict[str, Any]] = []

    for change in diff.get("changed", []):
        cite_key = change["citation_key"]
        if cite_key in locked_keys:
            continue
        bib_entry = bib_entries.get(cite_key, {})
        reg_entry = file_registry.get(cite_key, {})
        md_rel_path = reg_entry.get("markdown_path", "")
        if not md_rel_path:
            continue
        md_path = vault_root / md_rel_path
        existing_fm = read_frontmatter(md_path)
        if not existing_fm:
            continue
        field_changes = compute_field_diff(existing_fm, bib_entry)
        if field_changes:
            yaml_changes.append({
                "citation_key": cite_key,
                "markdown_path": md_rel_path,
                "title": bib_entry.get("title", ""),
                "changes": field_changes,
            })
    return yaml_changes


# ---------------------------------------------------------------------------
# Rename freeze strategy
# ---------------------------------------------------------------------------

# Default threshold, overridden by sync_config.yaml if available
RENAME_TITLE_SIMILARITY_THRESHOLD = 0.5


def _load_rename_threshold(skill_dir: Path) -> float:
    """Load rename_freeze.title_similarity_threshold from sync_config.yaml."""
    try:
        from ruamel.yaml import YAML
        yaml = YAML()
        config_path = skill_dir / "sync_config.yaml"
        if config_path.exists():
            with open(config_path, "r", encoding="utf-8") as f:
                config = yaml.load(f)
            if config:
                rf = config.get("rename_freeze", {})
                if isinstance(rf, dict):
                    return float(rf.get("title_similarity_threshold", RENAME_TITLE_SIMILARITY_THRESHOLD))
    except Exception:
        pass
    return RENAME_TITLE_SIMILARITY_THRESHOLD


def _load_zotero_storage_dir(
    skill_dir: Path,
    path_mappings: list[dict[str, str]] | None = None,
) -> str | None:
    """Load ``paths.zotero_storage_dir`` from sync_config.yaml.

    Fallback: if not configured, derive from ``path_mappings[0].to``.
    Returns the directory with forward slashes, or **None** if completely
    unavailable.
    """
    try:
        from ruamel.yaml import YAML
        yaml = YAML()
        config_path = skill_dir / "sync_config.yaml"
        if config_path.exists():
            with open(config_path, "r", encoding="utf-8") as f:
                config = yaml.load(f)
            if config:
                zsd = config.get("paths", {}).get("zotero_storage_dir", "")
                if zsd:
                    return zsd.replace("\\", "/").rstrip("/")
    except Exception:
        pass

    # Fallback: first path_mapping's "to" field
    if path_mappings:
        for m in path_mappings:
            to_val = m.get("to", "")
            if to_val:
                return to_val.replace("\\", "/").rstrip("/")

    return None


def _first_author_surname(authors: Any) -> str:
    """Extract first author surname for rename comparison."""
    if not authors:
        return ""
    if isinstance(authors, list) and len(authors) > 0:
        a = str(authors[0]).strip()
    else:
        a = str(authors).strip()
    if "," in a:
        return a.split(",")[0].strip().lower()
    parts = a.split()
    return parts[-1].strip().lower() if parts else a.lower()


def _title_fingerprint(title: str) -> str:
    """Create a stable title fingerprint for semantic comparison.

    Strips capitalization, punctuation, extra spaces.
    """
    t = title.lower().strip()
    t = re.sub(r"[^\w\s]", " ", t)
    t = re.sub(r"\s+", " ", t)
    return t.strip()


def _title_similarity(old_title: str, new_title: str) -> float:
    """Compute a simple similarity ratio between two title fingerprints."""
    old_fp = _title_fingerprint(old_title)
    new_fp = _title_fingerprint(new_title)
    if not old_fp or not new_fp:
        return 0.0
    old_words = set(old_fp.split())
    new_words = set(new_fp.split())
    if not old_words or not new_words:
        return 0.0
    intersection = old_words & new_words
    union = old_words | new_words
    return len(intersection) / len(union)


def detect_rename_needs(
    yaml_changes: list[dict[str, Any]],
    bib_entries: dict[str, dict[str, Any]],
    file_registry: dict[str, dict[str, Any]],
    vault_root: Path,
    locked_keys: set[str],
    title_similarity_threshold: float | None = None,
) -> list[dict[str, Any]]:
    """Detect files that genuinely need renaming.

    RENAME FREEZE STRATEGY — only trigger a rename when:
      1. First author surname CHANGED (not just formatting)
      2. Year CHANGED
      3. Title has a SEMANTIC change (similarity < threshold)

    Threshold from sync_config.yaml (rename_freeze.title_similarity_threshold),
    default 0.5.

    NEVER rename for:
      - Capitalization differences
      - Author formatting (e.g. "Smith, J." vs "Smith, John")
      - Minor title corrections
      - Whitespace-only changes
    """
    if title_similarity_threshold is None:
        title_similarity_threshold = RENAME_TITLE_SIMILARITY_THRESHOLD
    rename_plan: list[dict[str, Any]] = []

    for yc in yaml_changes:
        cite_key = yc.get("citation_key", "")
        if cite_key in locked_keys:
            continue

        changes = yc.get("changes", {})

        # Check if any rename trigger field has changed
        trigger_fields = {"title", "authors", "year"}
        if not (trigger_fields & set(changes.keys())):
            continue

        reg_entry = file_registry.get(cite_key, {})
        md_rel_path = yc.get("markdown_path", "")
        if not md_rel_path:
            continue

        bib_entry = bib_entries.get(cite_key, {})

        # --- Check 1: First author changed? ---
        old_authors = reg_entry.get("authors", [])
        new_authors = bib_entry.get("authors", [])
        author_changed = (
            _first_author_surname(old_authors) != _first_author_surname(new_authors)
        )

        # --- Check 2: Year changed? ---
        old_year = str(reg_entry.get("year", "")).strip()
        new_year = str(bib_entry.get("year", "")).strip()
        year_changed = old_year and new_year and old_year != new_year

        # --- Check 3: Title semantic change? ---
        old_title = str(reg_entry.get("title", "")).strip()
        new_title = str(bib_entry.get("title", "")).strip()
        title_stable = (
            old_title.lower().strip() == new_title.lower().strip()
            or _title_similarity(old_title, new_title) >= title_similarity_threshold
        )
        title_semantically_changed = not title_stable and old_title != new_title

        should_rename = author_changed or year_changed or title_semantically_changed

        if not should_rename:
            # Minor change — freeze the filename
            logger.info(
                "Rename freeze: %s — title/author/year change is cosmetic, not renaming",
                cite_key,
            )
            continue

        # Generate what the new filename would be
        new_filename = generate_filename(bib_entry)
        current_path = vault_root / md_rel_path
        if current_path.name == new_filename:
            continue

        rename_plan.append({
            "citation_key": cite_key,
            "old_path": md_rel_path,
            "new_name": new_filename,
            "reason": ", ".join([
                t for t, flag in [
                    ("first author changed", author_changed),
                    ("year changed", year_changed),
                    ("title semantically changed", title_semantically_changed),
                ] if flag
            ]),
            "trigger_fields": sorted(trigger_fields & set(changes.keys())),
            "frozen_cosmetic_changes": sorted(
                trigger_fields & set(changes.keys()) -
                {f for f, flag in [
                    ("authors", author_changed),
                    ("year", year_changed),
                    ("title", title_semantically_changed),
                ] if flag}
            ),
        })

    return rename_plan


# ---------------------------------------------------------------------------
# Ingest queue
# ---------------------------------------------------------------------------

def build_ingest_queue_v2(
    diff: dict[str, Any],
    bib_entries: dict[str, dict[str, Any]],
    classif: dict[str, Any],
) -> list[dict[str, Any]]:
    """Build ingest queue using new source-candidate classification.

    Only source_candidates enter the queue. Citation-only entries are excluded.
    """
    queue: list[dict[str, Any]] = []
    sc_keys = {s["citation_key"] for s in classif["source_candidates"]}
    ci_keys = {s["citation_key"] for s in classif["citation_only_entries"]}

    for cite_key in diff.get("added", []):
        entry = bib_entries.get(cite_key, {})
        is_sc = cite_key in sc_keys
        is_ci = cite_key in ci_keys

        validation_errors: list[str] = []
        if not entry.get("title"):
            validation_errors.append("missing_title")
        if not entry.get("authors"):
            validation_errors.append("missing_authors")
        if not entry.get("year"):
            validation_errors.append("missing_year")

        sc_info = next(
            (s for s in classif["source_candidates"] if s["citation_key"] == cite_key),
            None,
        )

        queue.append({
            "citation_key": cite_key,
            "title": entry.get("title", ""),
            "source_type": entry.get("source_type", ""),
            "is_source_candidate": is_sc,
            "is_citation_only": is_ci,
            "attachment_path": sc_info["attachment_path"] if sc_info else "",
            "parse_status": "mineru_ready" if is_sc else "citation_only",
            "mineru_status": "pending" if is_sc else "n/a",
            "validation_errors": validation_errors,
            "pending_user_decision": bool(validation_errors),
            "ingest_stage": (
                "pdf_validated" if is_sc
                else "citation_only" if is_ci
                else "bib_parsed"
            ),
        })

    return queue


def load_ingest_queue(skill_dir: Path) -> list[dict[str, Any]]:
    """Load existing ingest queue from state file."""
    queue_path = skill_dir / "state" / "ingest_queue.json"
    data = load_json(queue_path)
    return data.get("queue", [])


def save_ingest_queue(skill_dir: Path, queue: list[dict[str, Any]]) -> None:
    """Save ingest queue to state file."""
    queue_path = skill_dir / "state" / "ingest_queue.json"
    save_json(queue_path, {
        "version": "1.0.0",
        "last_updated": __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc).isoformat(),
        "queue": queue,
    })


# ---------------------------------------------------------------------------
# Missing metadata / unknown types
# ---------------------------------------------------------------------------

def detect_unknown_types(
    bib_entries: dict[str, dict[str, Any]],
    diff: dict[str, Any],
) -> list[dict[str, Any]]:
    known_types = {
        "article", "thesis", "book", "conference_paper",
        "newspaper_article", "online", "standard", "book_chapter",
    }
    unknown: list[dict[str, Any]] = []
    for cite_key in diff.get("added", []):
        entry = bib_entries.get(cite_key, {})
        st = entry.get("source_type", "")
        if st not in known_types:
            unknown.append({
                "citation_key": cite_key,
                "source_type": st,
                "title": entry.get("title", ""),
            })
    return unknown


def detect_missing_metadata(
    bib_entries: dict[str, dict[str, Any]],
    diff: dict[str, Any],
) -> list[dict[str, Any]]:
    missing: list[dict[str, Any]] = []
    for cite_key in diff.get("added", []):
        entry = bib_entries.get(cite_key, {})
        missing_fields: list[str] = []
        if not entry.get("title"):
            missing_fields.append("title")
        if not entry.get("authors"):
            missing_fields.append("authors")
        if not entry.get("year"):
            missing_fields.append("year")
        if missing_fields:
            missing.append({
                "citation_key": cite_key,
                "missing": missing_fields,
                "title": entry.get("title", ""),
            })
    return missing


# ---------------------------------------------------------------------------
# Main sync runner
# ---------------------------------------------------------------------------

def run_sync(
    bib_path: Path,
    vault_root: Path,
    skill_dir: Path,
    mode: str = "dry-run",
    allow_delete: bool = False,
    confirm_renames: set[str] | None = None,
    confirmed_fields: dict[str, set[str]] | None = None,
    confirmed_new: set[str] | None = None,
    parse_existing: set[str] | None = None,
    with_mineru: bool = False,
) -> int:
    state_dir = skill_dir / "state"
    reports_dir = skill_dir / "reports"

    logger.info("=== Sync started: mode=%s, bib=%s ===", mode, bib_path)

    # 1. Parse BibTeX
    logger.info("Parsing BibTeX: %s", bib_path)
    bib_entries = parse_bibtex_file(bib_path)
    if not bib_entries:
        logger.error("No entries found in BibTeX file")
        return 1
    logger.info("Parsed %d BibTeX entries", len(bib_entries))

    # 2. Load previous snapshot
    snapshot_path = state_dir / "zotero_snapshot.json"
    old_snapshot = load_json(snapshot_path)

    # 3. Compute new snapshot
    new_snapshot = compute_snapshot(bib_entries, bib_path)

    # 4. Compare
    diff = compare_snapshots(old_snapshot, new_entries=bib_entries)
    logger.info(
        "Diff: +%d added, -%d removed, ~%d changed, =%d unchanged",
        len(diff["added"]), len(diff["removed"]),
        len(diff["changed"]), len(diff["unchanged"]),
    )

    # 5. Build file registry
    registry = build_file_registry(vault_root, bib_entries, skill_dir)

    # 6. Detect locked files
    locked = detect_locked_files(bib_entries, registry, vault_root)
    locked_keys: set[str] = {lf["citation_key"] for lf in locked}
    logger.info("Locked files (sync_lock: true): %d", len(locked_keys))

    # 6.5. Collection policy gate (dry-run observability only)
    collection_summary = None
    policy_preview = None
    policy_delta = None
    cp_result = None
    try:
        from collection_policy import (
            load_collection_config, build_collection_index,
            evaluate_collection_policy, build_collection_policy_summary,
        )
        from collection_index_cache import (
            load_cache, is_cache_valid, save_cache,
        )
        cp_config = load_collection_config(skill_dir)
        if cp_config.get("enabled", False):
            mb = cp_config.get("multi_bib", {})
            export_dir_str = mb.get("export_dir", "")
            if export_dir_str:
                export_dir = Path(export_dir_str)
                glob_pattern = mb.get("collection_glob", "library-*.bib")
                cache_path = state_dir / "collection_index_cache.json"

                # Try cache first
                cached = load_cache(cache_path)
                if cached and is_cache_valid(cached, export_dir, glob_pattern):
                    coll_index = cached.get("index", {})
                    logger.info(
                        "Collection index loaded from cache: %d keys, %d bib files",
                        len(coll_index), len(cached.get("bib_files", {})),
                    )
                else:
                    coll_index = build_collection_index(export_dir, cp_config)
                    logger.info(
                        "Collection index rebuilt from %d bib files",
                        len(list(export_dir.glob(glob_pattern))) if export_dir.exists() else 0,
                    )

                cp_result = evaluate_collection_policy(bib_entries, coll_index, cp_config)
                bib_files = list(export_dir.glob(glob_pattern)) if export_dir.exists() else []
                empty_count = sum(
                    1 for bf in bib_files
                    if _count_collection_bib_keys(bf) == 0
                )
                cp_result["index_stats"]["collection_files_scanned"] = len(bib_files)
                cp_result["index_stats"]["empty_collection_files"] = empty_count
                cp_result["index_stats"]["multi_bib_files_total"] = len(bib_files)
                collection_summary = build_collection_policy_summary(cp_result, cp_config)

                # Save cache if rebuilt or stale
                if cached is None or not is_cache_valid(cached, export_dir, glob_pattern):
                    save_cache(
                        cache_path, export_dir, glob_pattern,
                        coll_index, cp_result["index_stats"],
                    )

                logger.info(
                    "Collection policy: include=%d exclude=%d citation_only=%d unclassified=%d",
                    collection_summary["include_count"],
                    collection_summary["exclude_count"],
                    collection_summary["citation_only_count"],
                    collection_summary["unclassified_count"],
                )
    except Exception as e:
        logger.warning("Collection policy gate skipped: %s", e)

    # 7. Load path config: mappings + zotero storage dir
    from bibtex_parser import load_path_mappings as _load_pm
    pm = _load_pm(skill_dir)
    zotero_storage_dir = _load_zotero_storage_dir(skill_dir, pm)
    logger.info("Zotero storage dir: %s", zotero_storage_dir or "(not configured)")

    # Classify entries: source-candidates vs citation-only
    classif = classify_entries(bib_entries, pm, file_registry=registry)

    # 7.5. Policy-adjusted classification preview (dry-run only)
    policy_preview = None
    policy_delta = None
    if collection_summary is not None and cp_config.get("enabled", False):
        try:
            from collection_policy import (
                build_policy_adjusted_classification_preview,
                compare_baseline_vs_policy_preview,
                build_policy_adjusted_ingest_classification,
            )
            policy_preview = build_policy_adjusted_classification_preview(
                bib_entries, classif, cp_result, registry, cp_config,
            )
            policy_delta = compare_baseline_vs_policy_preview(classif, policy_preview)
            logger.info(
                "Policy preview: candidates=%d blocked=%d excluded_existing=%d",
                policy_preview["summary"]["source_candidates"],
                policy_preview["summary"]["blocked_valid_attachment"],
                policy_preview["summary"]["excluded_existing_sources"],
            )
        except Exception as e:
            logger.warning("Policy preview skipped: %s", e)

    # 7.6. Determine ingest classification (baseline vs policy-adjusted)
    # Phase 1B.5: policy can affect ingest eligibility in both dry-run and apply.
    # Apply path uses policy-adjusted classification when config flags permit.
    ingest_classif = classif  # default: baseline
    if collection_summary is not None \
            and cp_config.get("enabled", False) \
            and cp_config.get("affect_ingest_eligibility", False) \
            and policy_preview is not None:
        try:
            ingest_classif = build_policy_adjusted_ingest_classification(
                classif, policy_preview,
            )
            logger.info(
                "Ingest eligibility: using policy-adjusted classification "
                "(affect_ingest_eligibility=true)"
            )
        except Exception as e:
            logger.warning(
                "Policy-adjusted ingest classification failed, "
                "falling back to baseline: %s", e,
            )
            ingest_classif = classif

    # 8. Check MinerU limits for source candidates
    mineru_plan: list[dict[str, Any]] = []
    for sc in ingest_classif["source_candidates"]:
        filepath = Path(sc["attachment_path"])
        limits_ok = True
        limit_reason = ""
        size_mb = filepath.stat().st_size / (1024 * 1024) if filepath.exists() else 0
        if size_mb > 200:
            limits_ok = False
            limit_reason = f"File too large: {size_mb:.1f}MB > 200MB"
        if len(filepath.name) > 128:
            limits_ok = False
            limit_reason = f"Filename too long: {len(filepath.name)} > 128"
        mineru_plan.append({
            "citation_key": sc["citation_key"],
            "title": sc["title"],
            "file": sc["attachment_path"],
            "source_type": sc["source_type"],
            "limits_ok": limits_ok,
            "limit_reason": limit_reason,
            "status": "ready" if limits_ok else "blocked",
        })

    # 9. YAML change plan (skips locked)
    yaml_changes = build_yaml_change_plan(
        diff, bib_entries, registry, vault_root, locked_keys,
    )

    # 10. Rename plan (conservative, skips locked)
    rename_threshold = _load_rename_threshold(skill_dir)
    rename_plan = detect_rename_needs(
        yaml_changes, bib_entries, registry, vault_root, locked_keys,
        title_similarity_threshold=rename_threshold,
    )

    # 11. Orphaned sources + key-changed candidates
    only_in_bib_set: set[str] = set(diff.get("added", []))
    only_in_src_set: set[str] = {k for k in registry if not registry[k].get("markdown_path")}
    # Also find true orphaned: in sources but not in bib
    bib_key_set = set(bib_entries.keys())
    true_orphaned_keys = {k for k in registry if k not in bib_key_set and registry[k].get("markdown_path")}

    key_changed = detect_key_changed_candidates(
        bib_entries, registry, only_in_bib_set, true_orphaned_keys, vault_root,
    )
    # Remove key-changed from orphaned list
    kcc_orphan_keys = {k["orphan_key"] for k in key_changed}
    kcc_new_keys = {k["new_key"] for k in key_changed}

    orphaned: list[dict[str, Any]] = []
    for cite_key in sorted(true_orphaned_keys - kcc_orphan_keys):
        reg_entry = registry.get(cite_key, {})
        orphaned.append({
            "citation_key": cite_key,
            "markdown_path": reg_entry.get("markdown_path", "N/A"),
            "title": reg_entry.get("title", "N/A"),
            "last_seen": reg_entry.get("last_seen", ""),
        })

    # 12. Unknown types
    unknown_types = detect_unknown_types(bib_entries, diff)

    # 13. Missing metadata
    missing_metadata = detect_missing_metadata(bib_entries, diff)

    # 14. Part capacity (report only, no migration)
    part_status = get_part_capacity_status(vault_root, skill_dir)

    # 15. Ingest queue — only for new source candidates
    ingest_queue = build_ingest_queue_v2(diff, bib_entries, ingest_classif)
    if mode == "apply":
        save_ingest_queue(skill_dir, ingest_queue)

    # 15.5. Source file migration preview (dry-run only, no writes)
    migration_preview = None
    if zotero_storage_dir:
        migration_preview = _build_source_file_migration_preview(
            registry=registry,
            vault_root=vault_root,
            zotero_storage_dir=zotero_storage_dir,
            pm=pm,
        )
        logger.info(
            "Migration preview: total=%d convertible=%d already_portable=%d outside=%d",
            migration_preview.get("total_scanned", 0),
            migration_preview.get("convertible_absolute", 0),
            migration_preview.get("already_portable", 0),
            migration_preview.get("outside_zotero_storage", 0),
        )

    # 15.6. Basename / wikilink conflict detection (vault-wide, read-only)
    basename_conflicts = detect_basename_conflicts(registry, vault_root)
    actual_count = len(basename_conflicts.get("actual_stem_conflicts", {}))
    gen_count = len(basename_conflicts.get("generated_stem_conflicts", {}))
    if actual_count or gen_count:
        logger.info(
            "Basename conflicts: actual=%d generated=%d", actual_count, gen_count,
        )

    # 16. Git status
    git_status = check_git_clean(vault_root)

    # 17. Generate report
    report = generate_report_extended(
        diff=diff,
        bib_entries=bib_entries,
        registry=registry,
        classif=classif,
        mineru_plan=mineru_plan,
        part_status=part_status,
        yaml_changes=yaml_changes,
        rename_plan=rename_plan,
        orphaned=orphaned,
        unknown_types=unknown_types,
        missing_metadata=missing_metadata,
        locked_files=locked,
        ingest_queue=ingest_queue,
        key_changed=key_changed,
        collection_summary=collection_summary,
        policy_preview=policy_preview,
        policy_delta=policy_delta,
        migration_preview=migration_preview,
        basename_conflicts=basename_conflicts,
        mode=mode,
        bib_path=str(bib_path),
        git_status=git_status,
    )

    # 18. Save report
    report_path = save_report(report, reports_dir, mode)
    logger.info("Report: %s", report_path)

    # 19. Apply changes (if mode == 'apply')
    if mode == "apply":
        if not git_status.get("clean", True):
            logger.error("Git working tree is NOT clean.")
            print("\nERROR: Git working tree is not clean. Cannot apply.\n")
            print(git_status.get("changes", ""))
            return 1

        if not report_path.exists():
            logger.error("No report generated — refusing to apply")
            return 1

        mineru_requested = with_mineru and bool((confirmed_new or set()) | (parse_existing or set()))
        if mineru_requested:
            from mineru_client import MinerUClient, LOCAL_TOKEN_PATH
            client = MinerUClient(vault_root=vault_root)
            if not client.has_token:
                logger.error("MINERU_API_TOKEN not set; cannot run MinerU parsing")
                print("\nERROR: MinerU token is not configured. Cannot run MinerU parsing.\n")
                print(f"Set MINERU_API_TOKEN or put the token in: {vault_root / LOCAL_TOKEN_PATH}\n")
                return 1

        applied = _apply_changes(
            diff=diff,
            bib_entries=bib_entries,
            registry=registry,
            vault_root=vault_root,
            skill_dir=skill_dir,
            yaml_changes=yaml_changes,
            rename_plan=rename_plan,
            orphaned=orphaned,
            allow_delete=allow_delete,
            confirm_renames=confirm_renames or set(),
            confirmed_fields=confirmed_fields or {},
            confirmed_new=confirmed_new or set(),
            parse_existing=parse_existing or set(),
            with_mineru=with_mineru,
            mineru_plan=mineru_plan,
            locked_keys=locked_keys,
            zotero_storage_dir=zotero_storage_dir,
            path_mappings=pm,
        )

        # Save updated snapshot
        save_json(snapshot_path, new_snapshot)

        # Save file registry
        registry_path = state_dir / "file_registry.json"
        save_json(registry_path, {
            "version": "1.0.0",
            "last_updated": new_snapshot.get("last_sync", ""),
            "total_registered": len(registry),
            "entries": registry,
        })

        # Save classification state
        skipped_path = state_dir / "skipped_no_pdf.json"
        save_json(skipped_path, {
            "version": "1.1.0",
            "last_updated": new_snapshot.get("last_sync", ""),
            "citation_only_count": len(classif["citation_only_entries"]),
            "invalid_attachment_count": len(classif["invalid_attachment_entries"]),
            "missing_attachment_count": len(classif["missing_attachment_source_expected"]),
        })

        # Append history
        append_sync_history(state_dir / "sync_history.jsonl", {
            "mode": mode,
            "bib_path": str(bib_path),
            "added_count": len(diff["added"]),
            "changed_count": len(diff["changed"]),
            "deleted_count": len(diff["removed"]),
            "created_md_count": applied.get("created_md", 0),
            "updated_yaml_count": applied.get("updated_yaml", 0),
            "renamed_count": applied.get("renamed", 0),
            "quarantined_count": applied.get("quarantined", 0),
            "mineru_success_count": applied.get("mineru_success", 0),
            "mineru_failed_count": applied.get("mineru_failed", 0),
            "locked_skipped_count": len(locked_keys),
        })

        # Save summary to index
        save_summary_to_index(report, vault_root)
        logger.info("=== Sync applied ===")

    print_report_summary(
        diff, yaml_changes, orphaned, classif, mineru_plan,
        rename_plan, locked, ingest_queue, key_changed, registry, mode,
    )

    return 0


# ---------------------------------------------------------------------------
# Source file migration preview  (dry-run only, read-only)
# ---------------------------------------------------------------------------

def _build_source_file_migration_preview(
    registry: dict[str, dict[str, Any]],
    vault_root: Path,
    zotero_storage_dir: str,
    pm: list[dict[str, str]] | None,
) -> dict[str, Any]:
    """Build a migration preview for YAML ``source_file`` values.

    Reads the ``source_file`` frontmatter from every existing source
    Markdown registered in *registry* and classifies it:

    * ``already_portable`` — already uses ``${ZOTERO_STORAGE_DIR}/...``
    * ``convertible_absolute`` — absolute path under ``zotero_storage_dir``
    * ``outside_zotero_storage`` — absolute path NOT under the storage root
    * ``missing_or_empty`` — empty or whitespace-only
    * ``invalid_or_unresolvable`` — path present but can't be parsed

    **Does not modify any files.**
    """
    from yaml_normalizer import read_frontmatter

    stats = {
        "total_scanned": 0,
        "already_portable": 0,
        "convertible_absolute": 0,
        "outside_zotero_storage": 0,
        "missing_or_empty": 0,
        "invalid_or_unresolvable": 0,
        "examples": [],  # list of (citation_key, old, new)
    }

    max_examples = 10

    for cite_key, entry in sorted(registry.items()):
        md_rel = entry.get("markdown_path", "")
        if not md_rel:
            continue
        md_path = vault_root / md_rel
        if not md_path.exists():
            continue

        stats["total_scanned"] += 1

        fm = read_frontmatter(md_path)
        if fm is None:
            stats["invalid_or_unresolvable"] += 1
            continue

        sf_val = fm.get("source_file", "")
        if not sf_val or not str(sf_val).strip():
            stats["missing_or_empty"] += 1
            continue

        portable, category = make_portable_from_source_path(
            str(sf_val), zotero_storage_dir, pm,
        )

        if category == "already_portable":
            stats["already_portable"] += 1
        elif category == "convertible" and portable:
            stats["convertible_absolute"] += 1
            if len(stats["examples"]) < max_examples:
                old_display = str(sf_val)[:100]
                stats["examples"].append((cite_key, old_display, portable))
        elif category == "outside_zotero_storage":
            stats["outside_zotero_storage"] += 1
            if len(stats["examples"]) < max_examples:
                stats["examples"].append(
                    (cite_key, f"(outside) {str(sf_val)[:90]}", "N/A"),
                )
        else:
            stats["invalid_or_unresolvable"] += 1

    return stats


def _make_portable_sf(
    raw_file_field: str,
    zotero_storage_dir: str | None,
    path_mappings: list[dict[str, str]] | None,
) -> str:
    """Convert a raw BibTeX ``file`` field to portable format for YAML.

    Returns the portable string, or the original *raw_file_field* unchanged
    when conversion is not possible (no storage dir configured, or path
    outside Zotero storage).
    """
    if not zotero_storage_dir or not raw_file_field:
        return raw_file_field
    portable = make_portable_from_bibtex_file(
        raw_file_field, zotero_storage_dir, path_mappings,
    )
    return portable if portable else raw_file_field


# ---------------------------------------------------------------------------
# Apply changes (apply mode only)
# ---------------------------------------------------------------------------

def _apply_changes(
    diff: dict[str, Any],
    bib_entries: dict[str, dict[str, Any]],
    registry: dict[str, dict[str, Any]],
    vault_root: Path,
    skill_dir: Path,
    yaml_changes: list[dict[str, Any]],
    rename_plan: list[dict[str, Any]],
    orphaned: list[dict[str, Any]],
    allow_delete: bool,
    confirm_renames: set[str],
    confirmed_fields: dict[str, set[str]],
    confirmed_new: set[str],
    parse_existing: set[str],
    with_mineru: bool,
    mineru_plan: list[dict[str, Any]],
    locked_keys: set[str],
    zotero_storage_dir: str | None = None,
    path_mappings: list[dict[str, str]] | None = None,
) -> dict[str, int]:
    """Apply the sync plan. Only called in --apply mode.

    WARNING: This modifies files on disk.
    """
    from yaml_normalizer import apply_yaml_changes

    applied: dict[str, int] = {
        "created_md": 0, "updated_yaml": 0, "renamed": 0,
        "quarantined": 0, "mineru_success": 0, "mineru_failed": 0,
    }

    # 1. Apply YAML changes (only confirmed, skip locked)
    for yc in yaml_changes:
        cite_key = yc["citation_key"]
        if cite_key in locked_keys:
            continue
        confirmed = confirmed_fields.get(cite_key, set())
        if not confirmed:
            continue
        md_rel_path = yc.get("markdown_path", "")
        if not md_rel_path:
            continue
        apply_yaml_changes(
            vault_root / md_rel_path,
            yc["changes"],
            confirmed,
        )
        applied["updated_yaml"] += 1

    # 2. Apply renames (only explicitly confirmed)
    for rp in rename_plan:
        cite_key = rp["citation_key"]
        if cite_key not in confirm_renames:
            continue
        if cite_key in locked_keys:
            continue
        old_path = vault_root / rp["old_path"]
        new_path = old_path.parent / rp["new_name"]
        if old_path.exists() and not new_path.exists():
            old_path.rename(new_path)
            applied["renamed"] += 1
            logger.info("Renamed: %s → %s", old_path.name, rp["new_name"])

    # 3. Quarantine orphaned sources (only with --allow-delete)
    if allow_delete and orphaned:
        from datetime import datetime
        date_str = datetime.now().strftime("%Y-%m-%d")
        quarantine_dir = skill_dir / "quarantine" / date_str
        quarantine_dir.mkdir(parents=True, exist_ok=True)
        for orphan in orphaned:
            md_rel = orphan.get("markdown_path", "")
            if not md_rel or md_rel == "N/A":
                continue
            src = vault_root / md_rel
            dst = quarantine_dir / src.name
            if src.exists():
                src.rename(dst)
                applied["quarantined"] += 1

    # 4. Create new markdowns (only confirmed)
    if confirmed_new:
        for cite_key in confirmed_new:
            if cite_key not in bib_entries:
                continue
            entry = bib_entries[cite_key]
            from datetime import datetime as dt, timezone
            now = dt.now(timezone.utc).isoformat()
            metadata: dict[str, Any] = {
                "id": entry.get("id", ""),
                "citation_key": cite_key,
                "title": entry.get("title", ""),
                "authors": entry.get("authors", []),
                "year": entry.get("year", ""),
                "date": entry.get("date", ""),
                "language": entry.get("language", ""),
                "source_type": entry.get("source_type", ""),
                "paper_type": "",
                "topics": [],
                "keywords": entry.get("keywords", []),
                "discipline": "",
                "methodology": "",
                "venue": entry.get("venue", ""),
                "publisher": entry.get("publisher", ""),
                "institution": entry.get("institution", ""),
                "degree": entry.get("degree", ""),
                "doi": entry.get("doi", ""),
                "url": entry.get("url", ""),
                "zotero_key": entry.get("zotero_key", ""),
                "source_file": _make_portable_sf(
                    entry.get("source_file", ""),
                    zotero_storage_dir,
                    path_mappings,
                ),
                "abstract": entry.get("abstract", ""),
                "importance": "",
                "reading_status": "unread",
                "relevance": "",
                "bibliography": entry.get("bibliography", {}),
                "created": now,
                "modified": now,
            }
            st = entry.get("source_type", "")
            target_dir, _ = get_target_folder_with_part(st, vault_root, skill_dir)
            filename = generate_filename(metadata)
            filename = resolve_filename_collision(
                filename, target_dir, cite_key,
                entry_id=metadata.get("id", ""),
                registry=registry,
                vault_root=vault_root,
            )
            body = f"\n# {entry.get('title', 'Untitled')}\n\n"
            body += "*No PDF content available. Use MinerU to parse the attached PDF.*\n"
            from yaml_normalizer import create_source_markdown
            filepath = target_dir / filename
            if create_source_markdown(metadata, body, filepath):
                applied["created_md"] += 1
                rel_path = filepath.relative_to(vault_root)
                registry[cite_key]["markdown_path"] = str(rel_path)

    if with_mineru:
        parse_keys = {k for k in (confirmed_new | parse_existing) if k in bib_entries}
        applied_mineru = _parse_with_mineru_and_update_sources(
            parse_keys=parse_keys,
            registry=registry,
            mineru_plan=mineru_plan,
            vault_root=vault_root,
            skill_dir=skill_dir,
        )
        applied["mineru_success"] += applied_mineru["success"]
        applied["mineru_failed"] += applied_mineru["failed"]

    return applied


def _parse_with_mineru_and_update_sources(
    parse_keys: set[str],
    registry: dict[str, dict[str, Any]],
    mineru_plan: list[dict[str, Any]],
    vault_root: Path,
    skill_dir: Path,
) -> dict[str, int]:
    """Run MinerU for selected citation keys and replace Markdown bodies."""
    if not parse_keys:
        return {"success": 0, "failed": 0}

    plan_by_key = {p.get("citation_key"): p for p in mineru_plan}
    file_to_key: dict[str, str] = {}
    files: list[Path] = []
    failed = 0

    for cite_key in sorted(parse_keys):
        plan = plan_by_key.get(cite_key)
        md_rel = registry.get(cite_key, {}).get("markdown_path", "")
        if not plan or not plan.get("limits_ok"):
            logger.error("MinerU plan not ready for %s: %s", cite_key, plan)
            failed += 1
            continue
        if not md_rel:
            logger.error("No markdown_path registered for %s", cite_key)
            failed += 1
            continue
        source_file = Path(plan.get("file", ""))
        if not source_file.exists():
            logger.error("Attachment not found for %s: %s", cite_key, source_file)
            failed += 1
            continue
        files.append(source_file)
        file_to_key[str(source_file)] = cite_key

    if not files:
        return {"success": 0, "failed": failed}

    from mineru_client import MinerUClient
    from link_cleaner import extract_body_from_full_md, clean_markdown_body
    from yaml_normalizer import read_frontmatter_ast, write_frontmatter_ast

    client = MinerUClient(vault_root=vault_root)
    output_dir = skill_dir / "mineru_results"
    checkpoint_dir = skill_dir / "state" / "mineru_checkpoints"
    results = client.batch_parse(
        files,
        output_dir=output_dir,
        checkpoint_dir=checkpoint_dir,
    )

    success_count = 0
    for item in results.get("success", []):
        cite_key = file_to_key.get(item.get("file", ""))
        if not cite_key:
            logger.error("MinerU result did not map to a citation key: %s", item)
            failed += 1
            continue
        md_rel = registry.get(cite_key, {}).get("markdown_path", "")
        md_path = vault_root / md_rel
        fm_ast, _old_body = read_frontmatter_ast(md_path)
        if fm_ast is None:
            logger.error("No frontmatter found while writing MinerU result: %s", md_path)
            failed += 1
            continue

        body = extract_body_from_full_md(item.get("md_content", ""))
        cleaned_body, _stats = clean_markdown_body(body)
        if not cleaned_body.strip():
            logger.error("MinerU produced empty Markdown body for %s", cite_key)
            failed += 1
            continue
        write_frontmatter_ast(md_path, fm_ast, "\n\n" + cleaned_body.strip() + "\n")
        success_count += 1
        logger.info("MinerU content written to %s", md_path)

    failed += len(results.get("failed", [])) + len(results.get("errors", []))
    return {"success": success_count, "failed": failed}


# ---------------------------------------------------------------------------
# Report generation (extended)
# ---------------------------------------------------------------------------

def generate_report_extended(
    diff: dict[str, Any],
    bib_entries: dict[str, dict[str, Any]],
    registry: dict[str, dict[str, Any]],
    classif: dict[str, Any],
    mineru_plan: list[dict[str, Any]],
    part_status: list[dict[str, Any]],
    yaml_changes: list[dict[str, Any]],
    rename_plan: list[dict[str, Any]],
    orphaned: list[dict[str, Any]],
    unknown_types: list[dict[str, Any]],
    missing_metadata: list[dict[str, Any]],
    locked_files: list[dict[str, Any]],
    ingest_queue: list[dict[str, Any]],
    key_changed: list[dict[str, Any]] | None = None,
    collection_summary: dict[str, Any] | None = None,
    policy_preview: dict[str, Any] | None = None,
    policy_delta: dict[str, Any] | None = None,
    migration_preview: dict[str, Any] | None = None,
    basename_conflicts: dict[str, Any] | None = None,
    mode: str = "dry-run",
    bib_path: str = "",
    git_status: dict[str, Any] | None = None,
) -> str:
    """Generate extended report with classification, locked files, ingest queue."""
    from mineru_client import load_mineru_token
    _mineru_token, mineru_token_source = load_mineru_token(Path.cwd())
    mineru_note = (
        f"MinerU token found: {mineru_token_source}"
        if _mineru_token
        else f"MinerU token NOT set. Put token in {mineru_token_source} or set MINERU_API_TOKEN."
    )

    # Use citation-only + invalid attachment as "skipped" for legacy report
    classif_data = classif or {}
    legacy_skipped = (
        classif_data.get("citation_only_entries", [])
        + classif_data.get("invalid_attachment_entries", [])
        + classif_data.get("missing_attachment_entries", [])
    )

    report = generate_report(
        diff=diff,
        bib_entries=bib_entries,
        registry=registry,
        skipped_pdf=legacy_skipped,
        mineru_plan=mineru_plan,
        part_status=part_status,
        yaml_changes=yaml_changes,
        rename_plan=rename_plan,
        orphaned=orphaned,
        unknown_types=unknown_types,
        missing_metadata=missing_metadata,
        mode=mode,
        bib_path=bib_path,
        git_status=git_status,
        extra_notes=[
            "Dry-run: no files were modified." if mode == "dry-run"
            else "Apply mode: changes were written.",
            mineru_note,
        ],
    )

    # --- Classification sections ---

    sc = classif_data.get("source_candidates", [])
    ci = classif_data.get("citation_only_entries", [])
    ia = classif_data.get("invalid_attachment_entries", [])
    es_ia = classif_data.get("existing_source_invalid_attachment", [])
    ms = classif_data.get("missing_attachment_source_expected", [])

    # Count new (unmatched) entries by category
    new_sc = [s for s in sc if not s.get("has_existing_source")]
    new_unmatched_total = len(new_sc) + len([x for x in ci if not any(
        x["citation_key"] == s["citation_key"] for s in sc)]) + len(ia)

    report += "\n## :bookmark_tabs: Entry Classification\n\n"
    report += f"- **New source candidates** (valid PDF/Word, no existing .md): **{len(new_sc)}**\n"
    report += f"- **New citation-only entries** (no valid attachment): **{len(ci)}**\n"
    report += f"- **New invalid attachment entries** (path broken): **{len(ia)}**\n"
    report += f"- **Existing source — invalid attachment** (info only): **{len(es_ia)}**\n"
    report += f"- **New unmatched BibTeX entries** (total): **{new_unmatched_total}**\n"
    report += "\n"

    # Source candidates table (only NEW ones without existing source)
    if new_sc:
        report += "### New Source Candidates\n\n"
        report += "Eligible for source markdown creation / MinerU.\n\n"
        report += "| Citation Key | Title | Type |\n"
        report += "|---|---|---|\n"
        for s in new_sc[:30]:
            report += f"| `{s['citation_key']}` | {s['title'][:45]} | {s['source_type']} |\n"
        if len(new_sc) > 30:
            report += f"| ... | ... {len(new_sc)-30} more | ... |\n"
        report += "\n"

    # Citation-only (default — not errors)
    if ci:
        report += "### Citation-Only Entries\n\n"
        report += "No valid PDF/Word attachment. Will NOT create source markdowns. Default classification, not an error.\n\n"
        report += f"Count: **{len(ci)}**\n\n"

    # Invalid attachment — new entries
    if ia:
        report += "### Invalid Attachment — New Entries\n\n"
        report += "File field present but path broken. Will NOT auto-create source.\n\n"
        for a in ia:
            report += f"- `{a['citation_key']}`: {a['title'][:60]}\n"
        report += "\n"

    # Existing source — invalid attachment (info only)
    if es_ia:
        report += "### Existing Source — Invalid Attachment (info only)\n\n"
        report += "These have existing source markdowns but the BibTeX attachment path is broken. Source is preserved.\n\n"
        for a in es_ia:
            report += f"- `{a['citation_key']}`: {a['title'][:60]}\n"
        report += "\n"

    # Missing attachment — source_expected
    if ms:
        report += "### Missing Attachment — Source Expected\n\n"
        report += "Existing source entries whose BibTeX file field is missing.\n\n"
        for a in ms:
            report += f"- `{a['citation_key']}`: {a['title'][:60]}\n"
        report += "\n"

    # Duplicate DOI classification
    dup = classif.get("duplicate_classification", {})
    for variant_type, label in [
        ("citation_variant", "Duplicate DOI — Citation Variant (OK)"),
        ("source_risk", "Duplicate DOI — Source Risk (needs review)"),
    ]:
        groups = dup.get(variant_type, [])
        if groups:
            report += f"### {label}\n\n"
            for g in groups:
                report += f"- DOI: `{g['doi']}` | source: `{g['source_candidate_keys']}` | citation-only: `{g['citation_only_keys']}`\n"
            report += "\n"

    # Collection policy gate (if enabled)
    if collection_summary and collection_summary.get("enabled"):
        report += "\n## :traffic_light: Collection Policy Gate (dry-run observability)\n\n"
        report += f"- Enabled: **true** (dry_run_only: **{collection_summary.get('dry_run_only', True)}**)\n"
        report += f"- Source: **{collection_summary.get('source', 'multi_bib')}**\n"
        report += f"- Collection files scanned: **{collection_summary.get('collection_files_scanned', 0)}**\n"
        report += f"- Empty collection files: **{collection_summary.get('empty_collection_files', 0)}**\n"
        report += f"- Keys in main .bib: **{collection_summary.get('keys_in_main_bib', 0)}**\n"
        report += f"- Keys in collection index: **{collection_summary.get('keys_in_collection_index', 0)}**\n"
        report += f"- Keys in collection NOT in main: **{collection_summary.get('keys_in_collection_not_in_main', 0)}**\n"
        report += f"- Keys only in main (no collection): **{collection_summary.get('keys_only_in_main_no_collection', 0)}**\n"
        report += f"- Keys in multiple collections: **{collection_summary.get('keys_in_multiple_collections', 0)}**\n"
        report += "\n### Policy Evaluation\n\n"
        report += f"- Would include: **{collection_summary.get('include_count', 0)}**\n"
        report += f"- Would exclude: **{collection_summary.get('exclude_count', 0)}**\n"
        report += f"- Would citation-only: **{collection_summary.get('citation_only_count', 0)}**\n"
        report += f"- Unclassified (default applied): **{collection_summary.get('unclassified_count', 0)}**\n"
        report += "\n:information_source: **Dry-run observability only.** Source classification is NOT modified. "
        report += "Collection policy gate does not change source_candidates / citation_only_entries / invalid_attachment_entries.\n"
        report += "\n"

    # Policy-adjusted classification preview
    if policy_preview and policy_delta:
        ps = policy_preview["summary"]
        report += "### Policy-Adjusted Classification Preview\n\n"
        report += "**Note:** Numbers below are internal classification counts "
        report += "(all entries, including existing matched sources with valid attachments). "
        report += "The Phase 1A metric `new_source_candidates_with_valid_attachment` "
        report += "refers to **new unmatched** entries only (currently 0).\n\n"
        report += "**Baseline classification (unchanged):**\n"
        report += f"- total_attachment_valid_entries (all, incl. existing): **{policy_delta['baseline_source_candidates']}**\n"
        report += f"- new_source_candidates_with_valid_attachment (unmatched only): **0**\n"
        report += "\n"
        report += "**Policy-adjusted preview:**\n"
        report += f"- policy_preview_attachment_valid_entries: **{ps['source_candidates']}**\n"
        report += f"- policy_preview_citation_only_entries: **{ps['citation_only']}**\n"
        report += f"- policy_preview_invalid_attachment_entries: **{ps['invalid_attachment']}**\n"
        report += f"- policy_blocked_valid_attachment_entries: **{ps['blocked_valid_attachment']}**\n"
        report += f"- existing_sources_excluded_by_collection_policy_review: **{ps['excluded_existing_sources']}**\n"
        report += "\n"
        report += "**Delta (baseline → policy preview):**\n"
        report += f"- attachment_valid_entries_blocked_by_policy: **{policy_delta['source_candidates_blocked_by_policy']}**\n"
        report += f"- attachment_valid_entries_removed_by_policy: **{policy_delta['source_candidates_removed_by_policy']}**\n"
        report += "\n"
        report += ":information_source: **Policy-adjusted classification can affect ingest eligibility** "
        report += "(including apply mode) when `affect_ingest_eligibility=true`. "
        report += "It does NOT drive YAML changes, source creation, renames, or MinerU.\n"
        report += "\n"

    # Key-changed candidates
    if key_changed:
        report += "\n## :key: Key-Changed Candidates (auto-detected)\n\n"
        report += "Orphaned sources that match new BibTeX entries by DOI/title/source_file. Likely the same paper with a different Zotero citation key.\n\n"
        for kc in key_changed:
            report += f"- `{kc['orphan_key']}` → `{kc['new_key']}` (sim={kc.get('similarity', 0):.2f}, evidence: {', '.join(kc.get('evidence', []))})\n"
            report += f"  - orphan: {kc.get('orphan_title', '')[:70]}\n"
            report += f"  - new:    {kc.get('new_title', '')[:70]}\n"
        report += "\n"

    # Append locked files section
    if locked_files:
        report += "\n## :lock: Locked Files (sync_lock: true)\n\n"
        report += "These files have `sync_lock: true` and were **skipped** from all modifications.\n\n"
        for lf in locked_files:
            report += f"- `{lf['citation_key']}` → `{lf['markdown_path']}` | {lf.get('title', 'N/A')}\n"
        report += "\n"

    # Append ingest queue summary
    if ingest_queue:
        report += "\n## :inbox_tray: Ingest Queue\n\n"
        stages: dict[str, int] = {}
        for iq in ingest_queue:
            stage = iq.get("ingest_stage", "unknown")
            stages[stage] = stages.get(stage, 0) + 1
        report += "| Stage | Count |\n|---|---|\n"
        for stage, count in sorted(stages.items()):
            report += f"| {stage} | {count} |\n"
        report += "\n"

    # Append part folder suggestion (no auto-migration)
    needs_migration = [ps for ps in part_status if ps.get("needs_migration")]
    if needs_migration:
        report += "\n## :warning: Part Migration Suggested (NOT executed)\n\n"
        report += "These folders exceed 1000 files. **Migration not performed automatically.**\n"
        report += "To organize into part folders, re-run with `--migrate-parts` after confirming.\n\n"
        for ps in needs_migration:
            report += f"- **{ps['source_type']}**: {ps['total_md']} files in `{ps['folder']}`\n"
        report += "\n"

    # ------------------------------------------------------------------
    # Source File Migration Preview
    # ------------------------------------------------------------------
    if migration_preview:
        mp = migration_preview
        report += "\n## :page_facing_up: Source File Migration Preview\n\n"
        report += ":information_source: Preview only. No source files were modified. "
        report += "Existing absolute paths are shown with their proposed portable "
        report += "equivalents. Use after confirmation to apply migration.\n\n"
        report += f"- Total source files scanned: **{mp.get('total_scanned', 0)}**\n"
        from source_file_paths import PORTABLE_VAR
        report += f"- Already portable (`{PORTABLE_VAR}/...`): **{mp.get('already_portable', 0)}**\n"
        report += f"- Convertible absolute paths: **{mp.get('convertible_absolute', 0)}**\n"
        report += f"- Outside Zotero storage (not convertible): **{mp.get('outside_zotero_storage', 0)}**\n"
        report += f"- Missing or empty source_file: **{mp.get('missing_or_empty', 0)}**\n"
        report += f"- Invalid or unresolvable: **{mp.get('invalid_or_unresolvable', 0)}**\n"
        report += "\n"

        examples = mp.get("examples", [])
        if examples:
            report += "### Convertible Examples (old → new)\n\n"
            report += "| # | Citation Key | Old | New |\n"
            report += "|---|---|---|---|\n"
            for i, ex in enumerate(examples, 1):
                ck, old, new = ex[0], ex[1], ex[2]
                old_short = str(old)[:75]
                new_short = str(new)[:75]
                report += f"| {i} | `{ck}` | `{old_short}` | `{new_short}` |\n"
            report += "\n"

    # ------------------------------------------------------------------
    # Basename / Wikilink Conflict Detection
    # ------------------------------------------------------------------
    if basename_conflicts:
        actual = basename_conflicts.get("actual_stem_conflicts", {})
        generated = basename_conflicts.get("generated_stem_conflicts", {})

        if actual or generated:
            report += "\n## :link: Basename / Wikilink Conflict Detection\n\n"
            report += ":information_source: Detection only. No files were renamed. "
            report += "Conflicts shown here may cause ambiguous Obsidian wikilinks if "
            report += "the same basename exists in different folders.\n\n"

        if actual:
            report += "### A. Actual Stem Conflicts\n\n"
            report += "Same markdown filename stem in `01_Sources/` (different citation keys).\n\n"
            a_count = sum(len(v) for v in actual.values())
            report += f"Count: **{len(actual)}** conflict groups across **{a_count}** files\n\n"
            report += "| Stem | Citation Keys | Paths |\n"
            report += "|------|--------------|-------|\n"
            for stem, entries in sorted(actual.items()):
                keys_str = ", ".join(f"`{e['citation_key']}`" for e in entries[:5])
                paths_str = ", ".join(f"`{e['current_path']}`" for e in entries[:3])
                if len(entries) > 5:
                    keys_str += f" ... +{len(entries)-5}"
                report += f"| {stem[:50]} | {keys_str} | {paths_str[:60]} |\n"
            report += "\n"

        if generated:
            report += "### B. Potential Generated-Name Conflicts\n\n"
            report += "Default generated filename would collide if recreated from BibTeX metadata.\n\n"
            g_count = sum(len(v) for v in generated.values())
            report += f"Count: **{len(generated)}** conflict groups across **{g_count}** entries\n\n"
            report += "| Default Stem | Citation Keys |\n"
            report += "|-------------|---------------|\n"
            for stem, entries in sorted(generated.items()):
                keys_str = ", ".join(f"`{e['citation_key']}`" for e in entries[:5])
                if len(entries) > 5:
                    keys_str += f" ... +{len(entries)-5}"
                report += f"| {stem[:60]} | {keys_str} |\n"
            report += "\n"

    return report


# ---------------------------------------------------------------------------
# CLI output
# ---------------------------------------------------------------------------

def print_report_summary(
    diff: dict[str, Any],
    yaml_changes: list[dict[str, Any]],
    orphaned: list[dict[str, Any]],
    classif: dict[str, Any],
    mineru_plan: list[dict[str, Any]],
    rename_plan: list[dict[str, Any]],
    locked: list[dict[str, Any]],
    ingest_queue: list[dict[str, Any]],
    key_changed: list[dict[str, Any]] | None = None,
    registry: dict[str, dict[str, Any]] | None = None,
    mode: str = "dry-run",
) -> None:
    sc = classif.get("source_candidates", [])
    ci = classif.get("citation_only_entries", [])
    ia = classif.get("invalid_attachment_entries", [])
    dup = classif.get("duplicate_classification", {})
    new_unmatched = len(ci) + len(ia) + len([s for s in sc if not s.get("has_existing_source")])
    print()
    print("=" * 70)
    print(f"  Zotero → Source Sync: {mode.upper()}")
    print("=" * 70)
    total = (len(diff.get("added", [])) + len(diff.get("changed", []))
             + len(diff.get("unchanged", [])) + len(diff.get("removed", [])))
    print(f"  BibTeX entries:          {total}")
    matched_src = sum(1 for v in (registry or {}).values() if v.get("markdown_path"))
    print(f"  Matched existing sources:{matched_src}")
    new_sc_count = len([s for s in sc if not s.get("has_existing_source")])
    print(f"  New unmatched BibTeX:    {new_unmatched}")
    print(f"    new_source_candidates_with_valid_attachment: {new_sc_count}")
    print(f"    new_citation_only_entries:                   {len(ci)}")
    print(f"    new_invalid_attachment_entries:              {len(ia)}")
    print(f"  :key: Key-changed:       {len(key_changed) if key_changed else 0}")
    print(f"  Orphaned sources:        {len(orphaned)}")
    print(f"  :lock: Locked files:     {len(locked)}")
    print(f"  YAML changes needed:     {len(yaml_changes)}")
    print(f"  Planned renames:         {len(rename_plan)}")
    print(f"  MinerU ready:            {sum(1 for m in mineru_plan if m.get('limits_ok'))}")
    print("=" * 70)
    if mode == "dry-run":
        print("  :warning: DRY-RUN — no files were modified.")
        print("  Use --apply to apply changes after review.")
    print()


# ---------------------------------------------------------------------------
# Parse-only mode
# ---------------------------------------------------------------------------

def run_parse_only(bib_path: Path, vault_root: Path, skill_dir: Path) -> int:
    """Parse-only mode: read .bib, generate diagnostic report, no side effects.

    Does NOT:
      - Scan 01_Sources
      - Write state/zotero_snapshot.json
      - Write file_registry.json
      - Generate sync plan
      - Modify YAML
      - Rename files
      - Call MinerU
    """
    reports_dir = skill_dir / "reports"

    logger.info("=== Parse-only mode: %s ===", bib_path)

    raw_entries, failed_entries = parse_bibtex_file_raw(bib_path)

    if not raw_entries and not failed_entries:
        logger.error("No entries found and no parse errors — file may be empty or unreadable")
        return 1

    # Load path mappings for file validation
    mappings = load_path_mappings(skill_dir)

    # Generate diagnostic report
    report = generate_parse_diagnostic(bib_path, raw_entries, failed_entries, mappings)

    # Save report
    from datetime import datetime as dt
    from datetime import timezone
    now = dt.now(timezone.utc)
    filename = now.strftime("%Y-%m-%d_%H%M") + "_bib_parse_report.md"
    report_path = reports_dir / filename
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(report, encoding="utf-8")
    logger.info("Parse diagnostic saved to: %s", report_path)

    # Print summary to stdout
    ids_present = [e.get("ID", "") for e in raw_entries if e.get("ID")]
    dois = [e.get("doi", "").strip() for e in raw_entries if e.get("doi", "").strip()]
    titles = [e.get("title", "").strip() for e in raw_entries if e.get("title", "").strip()]

    print()
    print("=" * 60)
    print("  BibTeX Parse Diagnostic")
    print("=" * 60)
    print(f"  File:             {bib_path.name}")
    print(f"  Total entries:    {len(raw_entries) + len(failed_entries)}")
    print(f"  Parsed OK:        {len(raw_entries)}")
    print(f"  Parse failures:   {len(failed_entries)}")
    print(f"  Missing keys:     {len(raw_entries) - len(ids_present)}")
    print(f"  Missing DOI:      {len(raw_entries) - len(dois)}")
    print(f"  Missing title:    {len(raw_entries) - len(titles)}")
    print(f"  Duplicate keys:   {sum(1 for i in set(ids_present) if ids_present.count(i) > 1)}")
    print(f"  Duplicate DOI:    {sum(1 for d in set(dois) if dois.count(d) > 1)}")
    print("=" * 60)
    print(f"  Full report: {report_path}")
    print()

    if failed_entries:
        return 2  # Warning exit code
    return 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(
        description="Zotero-BibTeX → Source Markdown Sync",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python sync_sources.py --bib library.bib --parse-only
  python sync_sources.py --bib library.bib --dry-run
  python sync_sources.py --bib library.bib --apply
  python sync_sources.py --bib library.bib --apply --confirm-new citationKey
  python sync_sources.py --bib library.bib --apply --parse-existing citationKey --with-mineru
  python sync_sources.py --bib library.bib --apply --allow-delete

Environment:
  MINERU_API_TOKEN    MinerU API token for PDF parsing
        """,
    )
    parser.add_argument("--bib", required=True, type=Path, help="Path to Zotero .bib file")
    parser.add_argument("--parse-only", action="store_true", default=False,
                        help="Parse .bib only, generate diagnostic report, no side effects")
    parser.add_argument("--dry-run", action="store_true", default=True,
                        help="Dry-run mode (default, skipped if --parse-only)")
    parser.add_argument("--apply", action="store_true", default=False,
                        help="Apply changes (requires clean git working tree)")
    parser.add_argument("--allow-delete", action="store_true", default=False,
                        help="Allow quarantine of orphaned sources")
    parser.add_argument("--confirm-new", action="append", default=[],
                        help="Confirm creation of a new source Markdown for this citation key")
    parser.add_argument("--parse-existing", action="append", default=[],
                        help="Run MinerU for an existing source Markdown with this citation key")
    parser.add_argument("--with-mineru", action="store_true", default=False,
                        help="Run MinerU for --confirm-new/--parse-existing keys and write parsed body")
    parser.add_argument("--vault", type=Path, default=None,
                        help="Vault root path (auto-detected if not specified)")
    parser.add_argument("--verbose", "-v", action="store_true", default=False,
                        help="Verbose logging")

    args = parser.parse_args()
    setup_logging(args.verbose)

    vault_root = args.vault.resolve() if args.vault else VAULT_ROOT
    skill_dir = SKILL_DIR
    bib_path = args.bib.resolve() if not args.bib.is_absolute() else args.bib

    # Parse-only mode: no side effects, diagnostic only
    if args.parse_only:
        return run_parse_only(bib_path, vault_root, skill_dir)

    mode = "apply" if args.apply else "dry-run"
    return run_sync(
        bib_path=bib_path,
        vault_root=vault_root,
        skill_dir=skill_dir,
        mode=mode,
        allow_delete=args.allow_delete,
        confirmed_new=set(args.confirm_new),
        parse_existing=set(args.parse_existing),
        with_mineru=args.with_mineru,
    )


if __name__ == "__main__":
    sys.exit(main())
