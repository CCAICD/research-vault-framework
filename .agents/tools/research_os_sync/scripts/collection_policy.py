"""
Collection Policy Gate for Zotero-BibTeX → Source Markdown Sync.

Supports multi-bib (file-level) collection detection from BBT export.
Dry-run observability only — does NOT modify source classification.
"""

import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


def load_collection_config(skill_dir: Path) -> dict[str, Any]:
    """Load collection_policy config section from sync_config.yaml."""
    try:
        from ruamel.yaml import YAML
        yaml = YAML()
        config_path = skill_dir / "sync_config.yaml"
        if config_path.exists():
            with open(config_path, "r", encoding="utf-8") as f:
                config = yaml.load(f)
            return config.get("collection_policy", {}) if config else {}
    except Exception as e:
        logger.warning("Failed to load collection_policy config: %s", e)
    return {"enabled": False}


def build_collection_index(
    export_dir: Path,
    config: dict[str, Any],
) -> dict[str, list[str]]:
    """Build citation_key → collection_paths index from library-*.bib files.

    Scans export_dir for files matching collection_glob, parses each to
    extract citation keys, and infers collection paths from filenames.

    Args:
        export_dir: Directory containing library.bib and library-*.bib
        config: collection_policy.multi_bib config section

    Returns:
        dict mapping citation_key → list of collection paths
    """
    mb = config.get("multi_bib", {})
    glob_pattern = mb.get("collection_glob", "library-*.bib")
    prefix = mb.get("filename_prefix", "library-")
    sep = mb.get("filename_separator", "-")
    path_sep = mb.get("path_separator", " / ")
    include_empty = mb.get("include_empty_collections", False)

    if not export_dir.exists():
        logger.warning("Export directory not found: %s", export_dir)
        return {}

    bib_files = sorted(export_dir.glob(glob_pattern))
    logger.info("Scanning %d collection bib files in %s", len(bib_files), export_dir)

    index: dict[str, list[str]] = {}
    collection_stats: dict[str, int] = {}

    for bf in bib_files:
        collection_path = infer_collection_path_from_filename(
            bf.name, prefix, sep, path_sep,
        )
        try:
            from bibtex_parser import parse_bibtex_file
            entries = parse_bibtex_file(bf)
            keys = list(entries.keys())
            collection_stats[collection_path] = len(keys)

            if len(keys) == 0 and not include_empty:
                continue

            for key in keys:
                if key not in index:
                    index[key] = []
                index[key].append(collection_path)
        except Exception as e:
            logger.warning("Failed to parse collection bib %s: %s", bf.name, e)

    logger.info(
        "Collection index built: %d keys across %d collections",
        len(index), len(collection_stats),
    )
    return index


def infer_collection_path_from_filename(
    filename: str,
    prefix: str = "library-",
    sep: str = "-",
    path_sep: str = " / ",
) -> str:
    """Infer collection path from Better BibLaTeX multi-bib filename.

    'library-岩石力学.bib' → '岩石力学'
    'library-岩石力学-单轴压缩.bib' → '岩石力学 / 单轴压缩'
    """
    stem = filename
    if stem.endswith(".bib"):
        stem = stem[:-4]
    if stem.startswith(prefix):
        stem = stem[len(prefix):]
    parts = stem.split(sep)
    return path_sep.join(parts)


def evaluate_collection_policy(
    bib_entries: dict[str, dict[str, Any]],
    collection_index: dict[str, list[str]],
    config: dict[str, Any],
) -> dict[str, Any]:
    """Evaluate collection policy rules against all BibTeX entries.

    Returns a dict with:
      - per_entry_labels: {citation_key: policy_label}
      - summary: aggregate counts
      - index_stats: coverage stats about the collection index

    Does NOT modify bib_entries or any classification state.
    """
    precedence = config.get("precedence", ["exclude", "include", "citation_only", "default"])
    include_rules = config.get("include_if_any", [])
    exclude_rules = config.get("exclude_if_any", [])
    citation_rules = config.get("citation_only_if_any", [])
    default_label = config.get("default_for_unclassified", "citation_only")

    labels: dict[str, str] = {}
    counts: dict[str, int] = {
        "include": 0, "exclude": 0, "citation_only": 0,
        "unclassified": 0,
    }

    for cite_key in bib_entries:
        paths = collection_index.get(cite_key, [])

        if not paths:
            labels[cite_key] = default_label
            counts["unclassified"] += 1
            continue

        matched_label = default_label
        for rule_label in precedence:
            rules = {
                "include": include_rules,
                "exclude": exclude_rules,
                "citation_only": citation_rules,
            }.get(rule_label, [])

            if _matches_any_path(paths, rules):
                matched_label = rule_label
                break

        labels[cite_key] = matched_label
        counts[matched_label] = counts.get(matched_label, 0) + 1

    # Index stats
    all_indexed = set(collection_index.keys())
    all_bib = set(bib_entries.keys())

    index_stats = {
        "collection_files_scanned": 0,  # filled by caller
        "empty_collection_files": 0,    # filled by caller
        "keys_in_main_bib": len(all_bib),
        "keys_in_collection_index": len(all_indexed),
        "keys_in_collection_not_in_main": len(all_indexed - all_bib),
        "keys_only_in_main_no_collection": len(all_bib - all_indexed),
        "keys_in_multiple_collections": sum(
            1 for paths in collection_index.values() if len(paths) >= 2
        ),
        "multi_bib_files_total": 0,     # filled by caller
    }

    return {
        "per_entry_labels": labels,
        "summary": counts,
        "index_stats": index_stats,
    }


def _matches_any_path(paths: list[str], rules: list[str]) -> bool:
    """Check if any collection path matches any rule pattern.

    Simple glob: '岩石力学/**' matches '岩石力学' and '岩石力学 / 单轴压缩'.
    """
    if not rules:
        return False

    for path in paths:
        for rule in rules:
            if _path_matches_rule(path, rule):
                return True
    return False


def _path_matches_rule(path: str, rule: str) -> bool:
    """Check if a collection path matches a policy rule pattern.

    Supports:
      - Exact match: '岩石力学' matches '岩石力学'
      - Glob '**': '岩石力学/**' matches '岩石力学 / 单轴压缩'
      - Case-insensitive
    """
    import re

    path_norm = path.strip().casefold()
    rule_norm = rule.strip().casefold()

    if rule_norm.endswith("/**"):
        prefix = rule_norm[:-3]
        return path_norm == prefix or path_norm.startswith(prefix + " / ")

    if "**" in rule_norm or "*" in rule_norm:
        # Convert glob to regex
        pattern = re.escape(rule_norm).replace(r"\*\*", ".*").replace(r"\*", "[^/]*")
        return bool(re.match(f"^{pattern}$", path_norm))

    return path_norm == rule_norm


def build_collection_policy_summary(
    result: dict[str, Any],
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a flat summary dict for use in reports and console output."""
    cfg = config or {}
    return {
        "enabled": True,
        "dry_run_only": cfg.get("dry_run_only", True),
        "source": "multi_bib",
        "include_count": result["summary"].get("include", 0),
        "exclude_count": result["summary"].get("exclude", 0),
        "citation_only_count": result["summary"].get("citation_only", 0),
        "unclassified_count": result["summary"].get("unclassified", 0),
        **result["index_stats"],
    }


# ---------------------------------------------------------------------------
# Phase 1B.2b: Policy-adjusted classification preview
# ---------------------------------------------------------------------------

def build_policy_adjusted_classification_preview(
    bib_entries: dict[str, dict[str, Any]],
    baseline_classif: dict[str, Any],
    policy_result: dict[str, Any],
    file_registry: dict[str, dict[str, Any]] | None,
    config: dict[str, Any],
) -> dict[str, Any]:
    """Build policy-adjusted classification preview WITHOUT modifying baseline.

    Rules:
      - include: allow normal attachment-based classification
      - exclude: force citation_only, even with valid attachment
      - citation_only: force citation_only, even with valid attachment
      - unclassified: follow default_for_unclassified (recommended: citation_only)
      - Invalid attachment diagnostic always takes precedence
      - Existing sources are NEVER downgraded

    Returns dict with preview classification lists and summary counts.
    """
    reg = file_registry or {}
    existing_source_keys = {k for k, v in reg.items() if v.get("markdown_path")}
    labels = policy_result.get("per_entry_labels", {})
    default_label = config.get("default_for_unclassified", "citation_only")

    preview_sc: list[dict[str, Any]] = []
    preview_ci: list[dict[str, Any]] = []
    preview_ia: list[dict[str, Any]] = []
    preview_blocked: list[dict[str, Any]] = []
    preview_excluded_existing: list[dict[str, Any]] = []

    baseline_sc_keys = {s["citation_key"] for s in baseline_classif.get("source_candidates", [])}
    baseline_ci_keys = {s["citation_key"] for s in baseline_classif.get("citation_only_entries", [])}
    baseline_ia_keys = {s["citation_key"] for s in baseline_classif.get("invalid_attachment_entries", [])}

    for cite_key, entry in bib_entries.items():
        label = labels.get(cite_key, default_label)
        is_sc = cite_key in baseline_sc_keys
        is_ia = cite_key in baseline_ia_keys
        is_existing = cite_key in existing_source_keys

        preview_entry = {
            "citation_key": cite_key,
            "title": entry.get("title", "")[:80],
            "source_type": entry.get("source_type", ""),
            "policy_label": label,
        }

        # Invalid attachment always takes precedence over policy
        if is_ia:
            preview_ia.append(preview_entry)
            continue

        # Existing source: never downgrade, but flag if excluded
        if is_existing:
            if label in ("exclude", "citation_only"):
                preview_excluded_existing.append(preview_entry)
            # Existing source stays as-is; don't reclassify
            if is_sc:
                preview_sc.append(preview_entry)
            continue

        # NEW entries: apply policy
        if label == "include":
            # Allow normal classification: source candidate only if valid attachment
            if is_sc:
                preview_sc.append(preview_entry)
            else:
                # No valid attachment, but include policy → still citation-only
                preview_ci.append({**preview_entry, "policy_note": "included_but_no_valid_attachment"})
        elif label in ("exclude", "citation_only"):
            # Block from source candidate regardless of attachment
            if is_sc:
                # Baseline said source candidate, policy blocks it
                preview_blocked.append({
                    **preview_entry,
                    "block_reason": f"policy_label={label}",
                    "has_valid_attachment": True,
                })
                preview_ci.append({**preview_entry, "policy_note": f"blocked_by_{label}"})
            else:
                preview_ci.append({**preview_entry, "policy_note": label})
        else:
            # unclassified → default rule
            if default_label == "include":
                if is_sc:
                    preview_sc.append(preview_entry)
                else:
                    preview_ci.append({**preview_entry, "policy_note": "unclassified_no_attachment"})
            else:
                # default is citation_only or exclude
                if is_sc:
                    preview_blocked.append({
                        **preview_entry,
                        "block_reason": f"unclassified_default={default_label}",
                        "has_valid_attachment": True,
                    })
                    preview_ci.append({**preview_entry, "policy_note": f"unclassified_default_{default_label}"})
                else:
                    preview_ci.append({**preview_entry, "policy_note": "unclassified"})

    return {
        "source_candidates": preview_sc,
        "citation_only_entries": preview_ci,
        "invalid_attachment_entries": preview_ia,
        "blocked_valid_attachment": preview_blocked,
        "excluded_existing_sources": preview_excluded_existing,
        "summary": {
            "source_candidates": len(preview_sc),
            "citation_only": len(preview_ci),
            "invalid_attachment": len(preview_ia),
            "blocked_valid_attachment": len(preview_blocked),
            "excluded_existing_sources": len(preview_excluded_existing),
        },
    }


def compare_baseline_vs_policy_preview(
    baseline_classif: dict[str, Any],
    policy_preview: dict[str, Any],
) -> dict[str, Any]:
    """Compute delta between baseline classification and policy-adjusted preview.

    Returns dict with added/blocked/unchanged counts.
    """
    baseline_sc = len(baseline_classif.get("source_candidates", []))
    preview_sc = policy_preview.get("summary", {}).get("source_candidates", 0)

    return {
        "source_candidates_blocked_by_policy": policy_preview.get("summary", {}).get("blocked_valid_attachment", 0),
        "source_candidates_added_by_policy": max(0, preview_sc - baseline_sc),
        "source_candidates_removed_by_policy": max(0, baseline_sc - preview_sc),
        "baseline_source_candidates": baseline_sc,
        "preview_source_candidates": preview_sc,
        "excluded_existing_sources": policy_preview.get("summary", {}).get("excluded_existing_sources", 0),
    }


# ---------------------------------------------------------------------------
# Phase 1B.2c: Policy-adjusted ingest classification (dry-run preview only)
# ---------------------------------------------------------------------------


def build_policy_adjusted_ingest_classification(
    baseline_classif: dict[str, Any],
    policy_preview: dict[str, Any],
) -> dict[str, Any]:
    """Build ingest-ready classification dict from policy-adjusted preview.

    Merges policy_preview's classification decisions (which entries are
    source_candidates vs citation_only) with baseline_classif's attachment
    metadata (attachment_path, has_existing_source, etc.).

    The policy_preview entries from build_policy_adjusted_classification_preview()
    contain: citation_key, title, source_type, policy_label, and optionally
    policy_note. They do NOT contain attachment_path or has_existing_source,
    which are needed by build_ingest_queue_v2() and the MinerU limits check.

    This function enriches the policy_preview lists with missing fields from
    the baseline classification, producing a dict suitable for consumption
    by build_ingest_queue_v2().

    Args:
        baseline_classif: Output of classify_entries() — has attachment metadata.
        policy_preview: Output of build_policy_adjusted_classification_preview().

    Returns:
        Dict with keys: source_candidates, citation_only_entries,
        invalid_attachment_entries, blocked_valid_attachment,
        excluded_existing_sources, policy_summary.
        Entry shape matches baseline_classif for ingest compatibility.

    Only for dry-run ingest eligibility preview. Never used in apply path.
    """
    # Build lookup: citation_key → baseline entry (has attachment_path, etc.)
    baseline_lookup: dict[str, dict[str, Any]] = {}
    for key in ("source_candidates", "citation_only_entries",
                 "invalid_attachment_entries"):
        for entry in baseline_classif.get(key, []):
            ck = entry.get("citation_key", "")
            if ck:
                baseline_lookup[ck] = entry

    def _enrich(
        preview_entries: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Enrich preview entries with baseline attachment metadata."""
        result: list[dict[str, Any]] = []
        for pe in preview_entries:
            ck = pe.get("citation_key", "")
            bl = baseline_lookup.get(ck, {})
            enriched: dict[str, Any] = dict(pe)
            # Merge baseline fields that ingest pipeline needs — safe fallback
            enriched.setdefault("attachment_path", bl.get("attachment_path", ""))
            enriched.setdefault("has_existing_source",
                                bl.get("has_existing_source", False))
            # Preserve any additional baseline fields not in preview
            for extra_key in ("authors", "year", "source_file",
                              "attachment_reason", "is_citation_only"):
                if extra_key not in enriched and extra_key in bl:
                    enriched[extra_key] = bl[extra_key]
            result.append(enriched)
        return result

    return {
        "source_candidates": _enrich(
            policy_preview.get("source_candidates", [])),
        "citation_only_entries": _enrich(
            policy_preview.get("citation_only_entries", [])),
        "invalid_attachment_entries": _enrich(
            policy_preview.get("invalid_attachment_entries", [])),
        # Carry through preview metadata for report use
        "blocked_valid_attachment":
            policy_preview.get("blocked_valid_attachment", []),
        "excluded_existing_sources":
            policy_preview.get("excluded_existing_sources", []),
        "policy_summary":
            policy_preview.get("summary", {}),
    }
