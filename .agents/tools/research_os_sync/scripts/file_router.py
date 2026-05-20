"""
File Router for Zotero-BibTeX → Source Markdown Sync.

Determines target directory and filename for source markdown files.
Handles part folder routing when directories exceed 1000 files.
"""

import logging
import re
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# Source type to folder mapping
SOURCE_TYPE_ROUTES: dict[str, str] = {
    "article": "01_Sources/01_papers",
    "thesis": "01_Sources/02_theses",
    "book": "01_Sources/03_books",
    "conference_paper": "01_Sources/04_conference_papers",
    "newspaper_article": "01_Sources/05_newspaper",
    "online": "01_Sources/06_online",
    "standard": "01_Sources/07_standards",
    "book_chapter": "01_Sources/08_book_chapters",
}

# Part folder settings
MAX_FILES_PER_PART = 1000
PART_PREFIX = "part_"
PART_DIGITS = 3

# ILLEGAL_FILENAME_CHARS = set(r'<>:"/\|?*')
ILLEGAL_FILENAME_RE = re.compile(r'[<>:"/\\|?*]')


# ---------------------------------------------------------------------------
# Config-driven routing helpers
# ---------------------------------------------------------------------------

def _load_routing_config(skill_dir=None):
    """Load routing config from sync_config.yaml. Returns hardcoded defaults
    when skill_dir is None or config is unavailable."""
    defaults = {
        "source_type_routes": dict(SOURCE_TYPE_ROUTES),
        "sources_root": "01_Sources",
        "max_files_per_part": MAX_FILES_PER_PART,
        "part_prefix": PART_PREFIX,
        "part_digits": PART_DIGITS,
    }
    if skill_dir is None:
        return defaults
    try:
        from ruamel.yaml import YAML  # type: ignore[import-untyped]
        yaml_loader = YAML()
        config_path = skill_dir / "sync_config.yaml"
        if config_path.exists():
            with open(config_path, "r", encoding="utf-8") as f:
                config = yaml_loader.load(f)
            if config:
                defaults["source_type_routes"] = config.get(
                    "source_type_routes", defaults["source_type_routes"])
                defaults["sources_root"] = config.get(
                    "paths", {}).get("sources_root", defaults["sources_root"])
                pr = config.get("part_rules", {})
                defaults["max_files_per_part"] = pr.get(
                    "max_files_per_part", defaults["max_files_per_part"])
                defaults["part_prefix"] = pr.get(
                    "part_prefix", defaults["part_prefix"])
                defaults["part_digits"] = pr.get(
                    "part_digits", defaults["part_digits"])
    except Exception:
        logger.debug("Could not load routing config, using defaults")
    return defaults


def get_target_folder(
    source_type: str,
    vault_root: Path,
    skill_dir: Path | None = None,
) -> Path:
    """Get the target folder for a source type.

    For unknown source types, returns vault_root/sources_root/ directly
    as a temporary holding location.

    When skill_dir is provided, routes are loaded from sync_config.yaml.
    Otherwise hardcoded defaults are used.
    """
    cfg = _load_routing_config(skill_dir)
    routes = cfg["source_type_routes"]
    sources_root = cfg["sources_root"]
    if source_type in routes:
        return vault_root / routes[source_type]
    else:
        return vault_root / sources_root


def get_target_folder_with_part(
    source_type: str,
    vault_root: Path,
    skill_dir: Path | None = None,
) -> tuple[Path, str | None]:
    """Get target folder, handling part subdirectories.

    Returns (target_path, part_folder_name_or_None).
    If the folder has part subdirectories, returns the best part folder
    to place a new file into.

    Strategy:
    - Scan for existing part_NNN folders
    - Find the first part with < max_files_per_part .md files
    - If no part folders exist and file count >= max_files_per_part,
      suggest creating part_001
    - If part folders exist but all are full, create next part

    When skill_dir is provided, part rules are read from sync_config.yaml.
    """
    cfg = _load_routing_config(skill_dir)
    max_files = cfg["max_files_per_part"]
    pfx = cfg["part_prefix"]
    digits = cfg["part_digits"]

    base_folder = get_target_folder(source_type, vault_root, skill_dir)

    if not base_folder.exists():
        base_folder.mkdir(parents=True, exist_ok=True)
        return base_folder, None

    # Check if part folders exist
    part_folders = sorted([
        d for d in base_folder.iterdir()
        if d.is_dir() and d.name.startswith(pfx)
    ])

    if not part_folders:
        # No part folders yet — count .md files in base
        md_files = list(base_folder.glob("*.md"))
        if len(md_files) >= max_files:
            # Need to create parts — but we don't auto-migrate
            # For now, suggest and place in base with warning
            logger.warning(
                "%s has %d .md files (>= %d). Consider --migrate-parts.",
                base_folder, len(md_files), max_files,
            )
        return base_folder, None

    # Find the first non-full part
    for part_dir in part_folders:
        md_count = len(list(part_dir.glob("*.md")))
        if md_count < max_files:
            return part_dir, part_dir.name

    # All parts full — create next
    last_num = int(part_folders[-1].name.replace(pfx, ""))
    next_num = last_num + 1
    next_part_name = f"{pfx}{next_num:0{digits}d}"
    next_part = base_folder / next_part_name
    logger.info("Creating new part folder: %s", next_part)
    return next_part, next_part_name


def get_part_capacity_status(
    vault_root: Path,
    skill_dir: Path | None = None,
) -> list[dict[str, Any]]:
    """Get capacity status for all source type folders.

    Returns list of dicts with keys:
        source_type, folder, total_md, part_count, parts_status

    When skill_dir is provided, routes and part rules are read from
    sync_config.yaml.
    """
    cfg = _load_routing_config(skill_dir)
    routes = cfg["source_type_routes"]
    max_files = cfg["max_files_per_part"]
    pfx = cfg["part_prefix"]

    status: list[dict[str, Any]] = []

    for source_type, rel_path in routes.items():
        folder = vault_root / rel_path
        if not folder.exists():
            status.append({
                "source_type": source_type,
                "folder": rel_path,
                "total_md": 0,
                "part_count": 0,
                "needs_migration": False,
            })
            continue

        # Check for part folders
        part_folders = sorted([
            d for d in folder.iterdir()
            if d.is_dir() and d.name.startswith(pfx)
        ])

        if part_folders:
            parts_status = []
            total = 0
            for pd_path in part_folders:
                count = len(list(pd_path.glob("*.md")))
                total += count
                parts_status.append({
                    "name": pd_path.name,
                    "count": count,
                    "full": count >= max_files,
                })
            status.append({
                "source_type": source_type,
                "folder": rel_path,
                "total_md": total,
                "part_count": len(part_folders),
                "parts_status": parts_status,
                "needs_migration": False,
            })
        else:
            md_files = list(folder.glob("*.md"))
            total = len(md_files)
            status.append({
                "source_type": source_type,
                "folder": rel_path,
                "total_md": total,
                "part_count": 0,
                "needs_migration": total >= max_files,
            })

    return status


def generate_filename(
    metadata: dict[str, Any],
) -> str:
    """Generate a standardized filename: AuthorYear - Short Title.md

    Rules:
    - Author: first author's surname
    - Year: from metadata year
    - Short Title: first 6-10 words from title
    - Max 120 chars
    - Remove illegal filename chars
    - If duplicate possible, append citation_key
    """
    # Extract first author surname
    authors = metadata.get("authors", [])
    if authors and isinstance(authors, list) and len(authors) > 0:
        first_author = authors[0]
        # Get surname (last word in "First Last" or first in "Last, First")
        if "," in first_author:
            author_surname = first_author.split(",")[0].strip()
        else:
            parts = first_author.split()
            author_surname = parts[-1] if parts else "Unknown"
    else:
        author_surname = "Unknown"

    # Year
    year = str(metadata.get("year", "")).strip()
    if not year:
        year = "UnknownYear"

    # Short title (first 6-10 words)
    title = metadata.get("title", "Untitled")
    words = title.split()
    short_words = words[:10]
    short_title = " ".join(short_words)

    # Build filename
    filename = f"{author_surname} {year} - {short_title}"

    # Remove illegal characters
    filename = ILLEGAL_FILENAME_RE.sub("", filename)

    # Replace multiple spaces
    filename = re.sub(r"\s+", " ", filename).strip()

    # Truncate to max length (leave room for .md)
    max_base = 120 - 3  # for .md
    if len(filename) > max_base:
        # Try shortening the title portion
        overhead = len(f"{author_surname} {year} - ")
        max_title_len = max_base - overhead
        if max_title_len > 0:
            short_words = words[:8]
            short_title = " ".join(short_words)
            while len(short_title) > max_title_len and short_words:
                short_words.pop()
                short_title = " ".join(short_words)
            filename = f"{author_surname} {year} - {short_title}"
            filename = ILLEGAL_FILENAME_RE.sub("", filename)
            filename = re.sub(r"\s+", " ", filename).strip()
        # Still too long — hard truncate
        if len(filename) > max_base:
            filename = filename[:max_base].strip()

    return f"{filename}.md"


class FilenameCollisionError(Exception):
    """Raised when a filename collision cannot be resolved deterministically."""
    pass


# Characters unsafe in filenames (Windows + general)
_FILENAME_SAFE_RE = re.compile(r'[<>:"/\\|?*\[\]]')


def _sanitize_filename_part(text: str) -> str:
    """Strip characters unsafe in filenames, collapse spaces."""
    text = _FILENAME_SAFE_RE.sub("", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _stem_conflicts(
    stem: str,
    citation_key: str,
    target_dir: Path,
    registry: dict[str, dict[str, Any]] | None,
    vault_root: Path | None,
) -> bool:
    """Return True if *stem* already exists (different citation_key)
    in the registry, on disk in the target directory, or anywhere under
    the vault's sources root.

    A file belonging to the same *citation_key* is **not** a conflict.
    """
    # 1. Registry check: same stem, different citation_key → conflict
    if registry:
        for r_key, r_entry in registry.items():
            r_path = r_entry.get("markdown_path", "")
            if not r_path:
                continue
            if Path(r_path).stem == stem and r_key != citation_key:
                return True

    # 2. Filesystem check: target_dir / filename exists on disk
    target_path = target_dir / f"{stem}.md"
    if target_path.exists():
        # Read YAML of existing file to determine its citation_key
        try:
            from yaml_normalizer import read_frontmatter
            fm = read_frontmatter(target_path)
            if fm:
                existing_ck = fm.get("citation_key", "") or fm.get("id", "")
                if existing_ck and existing_ck == citation_key:
                    # Same entry — not a conflict
                    pass
                else:
                    return True  # Different entry or unknown → conflict
            else:
                return True  # No frontmatter, can't determine → conflict
        except Exception:
            return True  # Can't read → treat as conflict

    # 3. Cross-bucket filesystem check: same stem anywhere in sources root
    if vault_root is not None:
        try:
            from yaml_normalizer import read_frontmatter
            import glob
            sources_root = vault_root / "01_Sources"
            if sources_root.exists():
                for candidate in sources_root.rglob(f"{stem}.md"):
                    # Skip the target_dir version we already checked
                    if candidate.parent == target_dir:
                        continue
                    fm = read_frontmatter(candidate)
                    if fm:
                        existing_ck = fm.get("citation_key", "") or fm.get("id", "")
                        if existing_ck and existing_ck == citation_key:
                            continue
                    return True
        except Exception:
            pass

    return False


def resolve_filename_collision(
    filename: str,
    target_dir: Path,
    citation_key: str,
    entry_id: str = "",
    registry: dict[str, dict[str, Any]] | None = None,
    vault_root: Path | None = None,
) -> str:
    """Resolve filename collision deterministically.

    Strategy (no random numbers, no run-order-dependent -2/-3):

    1. If no conflict → return *filename* unchanged.
    2. Otherwise → append `` [citation_key]``.
    3. If still conflicted → append `` [id]``.
    4. If still conflicted → raise :exc:`FilenameCollisionError`.

    A file belonging to the **same** *citation_key* is never treated as a
    conflict (can happen when re-creating a source Markdown).

    Parameters
    ----------
    filename:
        Default filename, e.g. ``"Heagy 2017 - A Framework.md"``.
    target_dir:
        Directory where the file will be written.
    citation_key:
        BibTeX citation key (e.g. ``heagyFrameworkSimulationInversion2017``).
    entry_id:
        Normalised entry id derived from the citation key (e.g.
        ``heagyframeworksimulationinversion2017``).
    registry:
        Full file registry (citation_key → {markdown_path, ...}) for
        cross-bucket stem conflict detection.
    vault_root:
        Vault root for filesystem-level cross-bucket check.

    Returns
    -------
    Resolved filename (with ``.md`` suffix).

    Raises
    ------
    FilenameCollisionError
        When all three naming strategies are exhausted.
    """
    stem = filename.rsplit(".md", 1)[0]
    safe_ck = _sanitize_filename_part(citation_key)
    safe_id = _sanitize_filename_part(entry_id) if entry_id else ""

    # Strategy 1: default name
    if not _stem_conflicts(stem, citation_key, target_dir, registry, vault_root):
        return filename

    # Strategy 2: append [citation_key]
    fb1_stem = f"{stem} [{safe_ck}]"
    fb1_name = f"{fb1_stem}.md"
    if not _stem_conflicts(fb1_stem, citation_key, target_dir, registry, vault_root):
        return fb1_name

    # Strategy 3: append [id]
    if safe_id:
        fb2_stem = f"{stem} [{safe_id}]"
        fb2_name = f"{fb2_stem}.md"
        if not _stem_conflicts(fb2_stem, citation_key, target_dir, registry, vault_root):
            return fb2_name

    raise FilenameCollisionError(
        f"Unable to resolve filename collision for stem={stem!r}, "
        f"citation_key={citation_key!r}, id={entry_id!r}. "
        f"All three strategies exhausted in {target_dir}."
    )


def scan_source_markdowns(
    vault_root: Path,
    skill_dir: Path | None = None,
) -> dict[str, dict[str, Any]]:
    """Scan all .md files in the sources root and extract YAML metadata.

    Returns dict of citation_key -> {path, metadata, ...}

    When skill_dir is provided, sources_root is read from sync_config.yaml.
    """
    # Support both direct execution and package import
    try:
        from .yaml_normalizer import read_frontmatter
    except ImportError:
        from yaml_normalizer import read_frontmatter  # type: ignore[no-redef]

    cfg = _load_routing_config(skill_dir)
    sources_root_name = cfg["sources_root"]
    sources_root = vault_root / sources_root_name
    if not sources_root.exists():
        return {}

    registry: dict[str, dict[str, Any]] = {}

    for md_file in sources_root.rglob("*.md"):
        fm = read_frontmatter(md_file)
        if not fm:
            continue

        # Get citation key from various possible fields
        cite_key = (
            fm.get("citation_key")
            or fm.get("id")
            or fm.get("zotero_key")
            or ""
        )

        rel_path = md_file.relative_to(vault_root)

        if cite_key:
            registry[cite_key] = {
                "citation_key": cite_key,
                "id": fm.get("id", ""),
                "markdown_path": str(rel_path),
                "source_type": fm.get("source_type", ""),
                "title": fm.get("title", ""),
                "year": fm.get("year", ""),
                "authors": fm.get("authors", []),
                "last_seen": fm.get("modified", ""),
                "metadata_hash": "",  # computed later
            }

    logger.info("Scanned %d source markdowns", len(registry))
    return registry


def build_file_registry(
    vault_root: Path,
    bib_entries: dict[str, dict[str, Any]],
    skill_dir: Path | None = None,
) -> dict[str, dict[str, Any]]:
    """Build complete file_registry by cross-referencing source markdowns
    with BibTeX entries.

    When skill_dir is provided, sources_root is read from sync_config.yaml.
    """
    existing = scan_source_markdowns(vault_root, skill_dir)
    registry: dict[str, dict[str, Any]] = {}

    # Merge BibTeX info into registry
    for cite_key, bib_entry in bib_entries.items():
        if cite_key in existing:
            entry = existing[cite_key].copy()
            entry["title"] = bib_entry.get("title", entry.get("title", ""))
            entry["year"] = bib_entry.get("year", entry.get("year", ""))
            entry["authors"] = bib_entry.get("authors", entry.get("authors", []))
            registry[cite_key] = entry
        else:
            # New entry — no markdown yet
            registry[cite_key] = {
                "citation_key": cite_key,
                "id": bib_entry.get("id", ""),
                "markdown_path": "",
                "source_type": bib_entry.get("source_type", ""),
                "title": bib_entry.get("title", ""),
                "year": bib_entry.get("year", ""),
                "authors": bib_entry.get("authors", []),
                "last_seen": "",
                "metadata_hash": "",
            }

    # Add orphaned entries (in sources but not in bib)
    for cite_key, entry in existing.items():
        if cite_key not in registry:
            entry["orphaned"] = True
            registry[cite_key] = entry

    return registry


# ---------------------------------------------------------------------------
# Basename conflict detection  (vault-wide, dry-run only)
# ---------------------------------------------------------------------------

def detect_basename_conflicts(
    registry: dict[str, dict[str, Any]],
    vault_root: Path,
) -> dict[str, Any]:
    """Detect existing and potential basename conflicts across all of
    ``01_Sources/``.

    Returns a dict with two keys:

    ``actual_stem_conflicts``
        Entries whose current Markdown filename stem is identical but whose
        ``citation_key`` differs.  This is a real Obsidian wikilink ambiguity
        **right now**.

    ``generated_stem_conflicts``
        Entries whose **default generated filename** (``Author Year - Title``)
        would collide if re-computed from BibTeX metadata.  These are not yet
        conflicts but would become conflicts if the rename-freeze threshold
        is met in the future.

    Each conflict group is ``{stem: [entry, ...]}`` where each entry dict
    contains ``citation_key``, ``current_path``, ``id``, ``title``.
    """
    from collections import defaultdict

    # --- A. Actual stem conflicts (from current filenames) ---
    stem_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for cite_key, entry in registry.items():
        md_path = entry.get("markdown_path", "")
        if not md_path:
            continue
        stem = Path(md_path).stem
        stem_groups[stem].append({
            "citation_key": cite_key,
            "current_path": md_path,
            "id": entry.get("id", ""),
            "title": str(entry.get("title", ""))[:70],
        })

    actual_conflicts: dict[str, list[dict[str, Any]]] = {}
    for stem, entries in stem_groups.items():
        keys = {e["citation_key"] for e in entries}
        if len(keys) > 1:
            actual_conflicts[stem] = entries

    # --- B. Generated-name potential conflicts ---
    gen_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for cite_key, entry in registry.items():
        if not entry.get("markdown_path"):
            # Only check entries that already have a source Markdown
            continue
        metadata = {
            "authors": entry.get("authors", []),
            "year": entry.get("year", ""),
            "title": entry.get("title", ""),
        }
        try:
            gen_name = generate_filename(metadata)
            gen_stem = gen_name.rsplit(".md", 1)[0]
        except Exception:
            continue
        gen_groups[gen_stem].append({
            "citation_key": cite_key,
            "current_path": entry.get("markdown_path", ""),
            "id": entry.get("id", ""),
            "title": str(entry.get("title", ""))[:70],
        })

    generated_conflicts: dict[str, list[dict[str, Any]]] = {}
    for stem, entries in gen_groups.items():
        keys = {e["citation_key"] for e in entries}
        if len(keys) > 1:
            generated_conflicts[stem] = entries

    return {
        "actual_stem_conflicts": actual_conflicts,
        "generated_stem_conflicts": generated_conflicts,
    }
