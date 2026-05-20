"""
YAML Normalizer for Zotero-BibTeX → Source Markdown Sync.

Handles reading, writing, and diffing YAML frontmatter in Obsidian
Markdown source files using ruamel.yaml for AST-level precision.
Never overwrites human-maintained fields.

Key design:
  - Uses ruamel.yaml RoundTripLoader/Dumper to preserve formatting
  - Updates fields via the YAML AST (CommentedMap), not regex
  - Preserves field order, multiline strings, comments, and block style
  - Only touches fields explicitly in the change plan
"""

import copy
import logging
import re
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap
from ruamel.yaml.scalarstring import LiteralScalarString

logger = logging.getLogger(__name__)

# Fields that must never be auto-overwritten
HUMAN_MAINTAINED_FIELDS: set[str] = {
    "topics",
    "paper_type",
    "discipline",
    "methodology",
    "importance",
    "relevance",
}

# Fields that can be updated from BibTeX
# NOTE: zotero_key is NOT updatable from BibTeX (BibTeX parser doesn't extract it)
# NOTE: source_file is NOT updatable from BibTeX (format differs from YAML source_file)
UPDATABLE_FIELDS: set[str] = {
    "title", "authors", "year", "date", "language", "source_type",
    "keywords", "venue", "publisher", "institution", "degree",
    "doi", "url", "abstract", "bibliography",
}

# Fields EXCLUDED from YAML change plan (always differ, false positives)
EXCLUDED_FROM_DIFF: set[str] = {
    "zotero_key",    # BibTeX parser doesn't extract; YAML has manual values
    "source_file",   # BibTeX file field format != YAML source_file
    "id",            # Derived field, not from BibTeX
    "created", "modified",  # Timestamps
}

# Stable YAML field order (must match the spec exactly)
YAML_FIELD_ORDER: list[str] = [
    "id", "citation_key", "title", "authors", "year", "date", "language",
    "source_type", "paper_type", "topics", "keywords", "discipline",
    "methodology", "venue", "publisher", "institution", "degree",
    "doi", "url", "zotero_key", "source_file", "abstract",
    "importance", "reading_status", "relevance", "bibliography",
    "created", "modified",
]

# Frontmatter delimiter pattern
FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.DOTALL)

# ruamel.yaml instance configured for round-trip preservation
_yaml_rt: YAML | None = None


def _get_yaml() -> YAML:
    """Get or create a ruamel.yaml round-trip instance."""
    global _yaml_rt
    if _yaml_rt is None:
        _yaml_rt = YAML()
        _yaml_rt.preserve_quotes = True
        _yaml_rt.width = 4096  # prevent line wrapping
        _yaml_rt.indent(mapping=2, sequence=4, offset=2)
    return _yaml_rt


def read_frontmatter(filepath: Path) -> dict[str, Any] | None:
    """Read YAML frontmatter from a Markdown file using ruamel.yaml.

    Returns a plain dict (CommentedMap converted), or None if no frontmatter.
    """
    if not filepath.exists():
        return None

    try:
        content = filepath.read_text(encoding="utf-8", errors="replace")
    except Exception as e:
        logger.warning("Cannot read %s: %s", filepath, e)
        return None

    match = FRONTMATTER_RE.match(content)
    if not match:
        return None

    yaml_str = match.group(1)
    try:
        yaml = _get_yaml()
        data = yaml.load(yaml_str)
        if data is None:
            return {}
        # Convert to plain dict for safe handling
        return _to_plain(data)
    except Exception as e:
        logger.warning("YAML parse error in %s: %s", filepath, e)
        return None


def _to_plain(obj: Any) -> Any:
    """Recursively convert ruamel.yaml types to plain Python types."""
    if isinstance(obj, CommentedMap):
        return {k: _to_plain(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_to_plain(v) for v in obj]
    if isinstance(obj, LiteralScalarString):
        return str(obj)
    return obj


def read_frontmatter_ast(filepath: Path) -> tuple[CommentedMap | None, str]:
    """Read YAML frontmatter as ruamel.yaml AST + body text.

    Returns (CommentedMap, body_str) or (None, full_content) on failure.
    The AST preserves all formatting, comments, and structure.
    """
    if not filepath.exists():
        return None, ""

    try:
        content = filepath.read_text(encoding="utf-8", errors="replace")
    except Exception as e:
        logger.warning("Cannot read %s: %s", filepath, e)
        return None, content

    match = FRONTMATTER_RE.match(content)
    if not match:
        return None, content

    yaml_str = match.group(1)
    body = content[match.end():]

    try:
        yaml = _get_yaml()
        data = yaml.load(yaml_str)
        if data is None:
            # Empty frontmatter
            data = CommentedMap()
        if not isinstance(data, CommentedMap):
            logger.warning("YAML root is not a mapping in %s", filepath)
            return None, content
        return data, body
    except Exception as e:
        logger.warning("YAML parse error in %s: %s", filepath, e)
        return None, content


def write_frontmatter_ast(filepath: Path, fm: CommentedMap, body: str) -> bool:
    """Write updated YAML frontmatter + body back to file.

    Uses ruamel.yaml to emit the frontmatter, preserving formatting.
    """
    try:
        yaml = _get_yaml()
        from io import StringIO
        buf = StringIO()
        yaml.dump(fm, buf)
        yaml_str = buf.getvalue().rstrip("\n")

        new_content = f"---\n{yaml_str}\n---\n{body}"
        filepath.write_text(new_content, encoding="utf-8", errors="replace")
        return True
    except Exception as e:
        logger.error("Failed to write %s: %s", filepath, e)
        return False


def format_yaml_frontmatter(metadata: dict[str, Any]) -> str:
    """Format metadata dict as YAML frontmatter string using ruamel.yaml.

    For new markdown creation only (not for updating existing files).
    Preserves field order from YAML_FIELD_ORDER.
    """
    yaml = _get_yaml()

    # Build a CommentedMap in the correct field order
    cm = CommentedMap()
    for field in YAML_FIELD_ORDER:
        if field not in metadata:
            continue
        value = metadata[field]
        cm[field] = _to_yaml_value(value)

    from io import StringIO
    buf = StringIO()
    yaml.dump(cm, buf)
    yaml_str = buf.getvalue().rstrip("\n")

    return f"---\n{yaml_str}\n---\n"


def _to_yaml_value(value: Any) -> Any:
    """Convert Python value to ruamel.yaml-compatible value."""
    if value is None:
        return ""
    if isinstance(value, str) and "\n" in value:
        return LiteralScalarString(value)
    if isinstance(value, dict):
        inner = CommentedMap()
        for k, v in value.items():
            inner[k] = _to_yaml_value(v)
        return inner
    if isinstance(value, list):
        return [_to_yaml_value(v) for v in value]
    return value


def _is_effectively_empty(value: Any) -> bool:
    """Check if a value is effectively empty (None, '', [], {})."""
    if value is None:
        return True
    if isinstance(value, str) and value.strip() == "":
        return True
    if isinstance(value, (list, dict)) and len(value) == 0:
        return True
    return False


# ---------------------------------------------------------------------------
# Field-specific canonical comparison
# ---------------------------------------------------------------------------

def _name_word_set(name: str) -> frozenset:
    """Extract the word set from an author name for format-agnostic comparison.

    'Dimitrios G. Aggelis' → {'aggelis', 'dimitrios', 'g'}
    'Aggelis, Dimitrios G.' → {'aggelis', 'dimitrios', 'g'}
    '张三' → {'张三'} (Chinese names kept as-is)
    """
    # Split on commas (BibTeX "Last, First" format) and/or spaces
    parts: list[str] = []
    for chunk in name.split(","):
        for word in chunk.split():
            w = word.strip().casefold().rstrip(".")
            if w:
                parts.append(w)

    # If name is purely CJK (no ASCII letters), keep it whole
    has_ascii = any(c.isascii() and c.isalpha() for c in name)
    if not has_ascii and len(parts) <= 1:
        # Pure Chinese/Japanese/Korean name — keep as single unit
        return frozenset([name.casefold().strip()])

    return frozenset(parts)


def _canonical_authors(value: Any) -> tuple[frozenset, ...]:
    """Parse authors into a canonical sorted tuple of word-set fingerprints.

    Each author name is converted to a frozenset of its word components.
    This makes 'Dimitrios G. Aggelis' and 'Aggelis, Dimitrios G.' identical,
    since both have word set {aggelis, dimitrios, g}.

    Handles:
      - BibTeX ' and ' separator
      - Chinese commas / semicolons
      - List format from YAML
      - "First Last" vs "Last, First" vs "Last First" ordering

    Returns a stable sorted tuple of frozensets.
    """
    if _is_effectively_empty(value):
        return ()

    raw_list: list[str] = []

    if isinstance(value, list):
        raw_list = [str(v).strip() for v in value if v and str(v).strip()]
    elif isinstance(value, str):
        if " and " in value:
            raw_list = [n.strip() for n in value.split(" and ")]
        else:
            raw_list = [n.strip() for n in re.split(r'[,，、;；]+', value)]
    else:
        return ()

    fingerprints: list[frozenset] = []
    for name in raw_list:
        if not name:
            continue
        fp = _name_word_set(name)
        if fp and len(fp) > 0:
            fingerprints.append(fp)

    return tuple(sorted(fingerprints, key=lambda fs: sorted(fs)))


def _canonical_title(value: Any) -> str:
    """Normalize title: collapse spaces, casefold, trim."""
    if _is_effectively_empty(value):
        return ""
    s = str(value)
    s = _re_collapse_spaces.sub(" ", s)
    return s.strip().casefold()


def _canonical_abstract(value: Any) -> str:
    """Normalize abstract: collapse ALL whitespace (incl newlines), casefold."""
    if _is_effectively_empty(value):
        return ""
    s = str(value)
    # Collapse all whitespace sequences to single space
    s = _re_collapse_whitespace.sub(" ", s)
    return s.strip().casefold()


def _canonical_keywords(value: Any) -> tuple[str, ...]:
    """Normalize keywords: trim each, collapse spaces, casefold, sorted (ignore order)."""
    if _is_effectively_empty(value):
        return ()

    kws: list[str] = []
    if isinstance(value, list):
        for k in value:
            kw = _re_collapse_whitespace.sub(" ", str(k).strip()).casefold()
            if kw:
                kws.append(kw)
    elif isinstance(value, str):
        for k in value.split(","):
            kw = _re_collapse_whitespace.sub(" ", k.strip()).casefold()
            if kw:
                kws.append(kw)

    return tuple(sorted(kws))


def _canonical_doi(value: Any) -> str:
    """Normalize DOI: lowercase, strip https://doi.org/ prefix, trim."""
    if _is_effectively_empty(value):
        return ""
    s = str(value).strip().casefold()
    # Strip URL prefixes
    for prefix in ("https://doi.org/", "http://doi.org/",
                   "https://dx.doi.org/", "http://dx.doi.org/",
                   "doi:", "doi/"):
        if s.startswith(prefix):
            s = s[len(prefix):]
            break
    return s.strip()


def _canonical_url(value: Any) -> str:
    """Normalize URL: trim, strip trailing slash."""
    if _is_effectively_empty(value):
        return ""
    s = str(value).strip()
    return s.rstrip("/")


def _canonical_issn(value: Any) -> str:
    """Normalize ISSN: digits only, strip hyphens."""
    if _is_effectively_empty(value):
        return ""
    s = str(value).strip()
    # Remove hyphens
    s = s.replace("-", "")
    # Keep only digits + X
    import re as _re2
    s = "".join(c for c in s if c.isdigit() or c.upper() == "X")
    return s


# Compiled regex
_re_collapse_spaces = re.compile(r"[ \t]+")
_re_collapse_whitespace = re.compile(r"\s+")


# ---------------------------------------------------------------------------
# Smart field comparison
# ---------------------------------------------------------------------------

# Fields with special canonical comparison (not simple normalize)
CANONICAL_COMPARATORS: dict[str, callable] = {
    "authors": _canonical_authors,
    "title": _canonical_title,
    "abstract": _canonical_abstract,
    "keywords": _canonical_keywords,
    "doi": _canonical_doi,
    "url": _canonical_url,
}


def _canonical_compare(field: str, old_val: Any, new_val: Any) -> bool:
    """Compare two values for a specific field using canonical normalization.

    Returns True if values are effectively equal (no real diff).
    """
    comparator = CANONICAL_COMPARATORS.get(field)
    if comparator:
        old_canon = comparator(old_val)
        new_canon = comparator(new_val)
        return old_canon == new_canon

    # Bibliography: compare dicts with ISSN normalization for issn field
    if field == "bibliography":
        return _canonical_bibliography_compare(old_val, new_val)

    # Default: simple normalized comparison
    old_norm = _simple_normalize(old_val)
    new_norm = _simple_normalize(new_val)
    return old_norm == new_norm


def _canonical_bibliography_compare(old_val: Any, new_val: Any) -> bool:
    """Compare bibliography dicts with field-specific normalization.

    ISSN fields are normalized to digits-only for comparison.
    Empty/missing sub-fields are treated as equivalent.
    """
    old_dict = old_val if isinstance(old_val, dict) else {}
    new_dict = new_val if isinstance(new_val, dict) else {}
    if not isinstance(old_val, dict) or not isinstance(new_val, dict):
        return _simple_normalize(old_val) == _simple_normalize(new_val)

    # Collect all keys
    all_keys = set(old_dict.keys()) | set(new_dict.keys())
    for key in all_keys:
        ov = old_dict.get(key)
        nv = new_dict.get(key)

        # Both empty → skip
        if _is_effectively_empty(ov) and _is_effectively_empty(nv):
            continue
        # BibTeX empty, YAML has value → skip (preserve YAML)
        if _is_effectively_empty(nv) and not _is_effectively_empty(ov):
            continue
        # YAML empty, BibTeX provides → real diff
        if _is_effectively_empty(ov) and not _is_effectively_empty(nv):
            return False

        # ISSN normalization
        if key == "issn":
            if _canonical_issn(ov) != _canonical_issn(nv):
                return False
        elif key == "isbn":
            if str(ov).strip().replace("-", "") != str(nv).strip().replace("-", ""):
                return False
        else:
            # Simple casefold comparison with whitespace collapse
            ov_norm = _re_collapse_whitespace.sub(" ", str(ov).strip()).casefold()
            nv_norm = _re_collapse_whitespace.sub(" ", str(nv).strip()).casefold()
            if ov_norm != nv_norm:
                return False

    return True


def _simple_normalize(value: Any) -> Any:
    """Simple normalization for fields without special comparators."""
    if _is_effectively_empty(value):
        return None
    if isinstance(value, list):
        return sorted([str(v).strip().casefold() for v in value if v])
    if isinstance(value, dict):
        return {
            str(k).strip().casefold(): str(v).strip().casefold()
            for k, v in sorted(value.items())
            if v and not _is_effectively_empty(v)
        }
    return str(value).strip().casefold()


def _is_effectively_equal(old_val: Any, new_val: Any) -> bool:
    """Check if two values are effectively equal for diff purposes.

    Rules:
      - None == '' == [] == {} (all effectively empty)
      - Only flag a diff when BibTeX has a MEANINGFUL value that differs
      - If BibTeX is empty/missing, NEVER flag as a diff (don't overwrite YAML with empty)
      - If both are non-empty and normalize to different values → real diff
    """
    old_empty = _is_effectively_empty(old_val)
    new_empty = _is_effectively_empty(new_val)

    if old_empty and new_empty:
        return True
    if new_empty and not old_empty:
        return True  # BibTeX empty, preserve YAML
    if old_empty and not new_empty:
        return False  # BibTeX provides new value

    # Both non-empty — use simple normalized comparison
    old_norm = _simple_normalize(old_val)
    new_norm = _simple_normalize(new_val)
    return old_norm == new_norm


# ---------------------------------------------------------------------------
# Public diff API
# ---------------------------------------------------------------------------

def compute_field_diff(
    old_metadata: dict[str, Any],
    new_bibtex_entry: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    """Compute differences between existing source YAML and new BibTeX entry.

    Uses field-specific canonical comparison (authors, title, abstract,
    keywords, doi, url) to exclude formatting-only diffs.
    Only real semantic differences are returned.

    Returns: {field_name: {"old": old_val, "new": new_val}}
    """
    changes: dict[str, dict[str, Any]] = {}

    for field in UPDATABLE_FIELDS:
        if field in EXCLUDED_FROM_DIFF:
            continue

        old_val = old_metadata.get(field)
        new_val = new_bibtex_entry.get(field)

        if _is_effectively_equal(old_val, new_val):
            continue

        # Field-specific canonical comparison
        if _canonical_compare(field, old_val, new_val):
            continue  # Formatting-only difference, not a real change

        # Real semantic difference
        changes[field] = {"old": old_val, "new": new_val}

    return changes


def compute_field_diff_with_ignored(
    old_metadata: dict[str, Any],
    new_bibtex_entry: dict[str, Any],
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Compute diffs, with separate tracking of formatting-only ignored changes.

    Returns: (real_changes, ignored_format_only)
      - real_changes: genuine semantic differences requiring review
      - ignored_format_only: differences that are formatting-only and excluded
    """
    real_changes: dict[str, dict[str, Any]] = {}
    ignored: dict[str, dict[str, Any]] = {}

    for field in UPDATABLE_FIELDS:
        if field in EXCLUDED_FROM_DIFF:
            continue

        old_val = old_metadata.get(field)
        new_val = new_bibtex_entry.get(field)

        if _is_effectively_equal(old_val, new_val):
            continue

        if _canonical_compare(field, old_val, new_val):
            # Formatting-only difference
            ignored[field] = {"old": old_val, "new": new_val}
        else:
            # Real semantic difference
            real_changes[field] = {"old": old_val, "new": new_val}

    return real_changes, ignored


def apply_yaml_changes(
    filepath: Path,
    changes: dict[str, dict[str, Any]],
    confirmed_fields: set[str] | None = None,
) -> bool:
    """Apply confirmed YAML changes to a source markdown file.

    Uses ruamel.yaml AST for precise field updates — never touches other fields,
    comments, formatting, or the body text.

    Args:
        filepath: Path to the .md file
        changes: Field changes from compute_field_diff
        confirmed_fields: Set of field names to apply; if None, apply all

    Returns:
        True if changes were applied successfully
    """
    if not filepath.exists():
        logger.error("File not found for YAML update: %s", filepath)
        return False

    # Read AST
    fm_ast, body = read_frontmatter_ast(filepath)
    if fm_ast is None:
        logger.error("No frontmatter found in: %s", filepath)
        return False

    # Determine which fields to apply
    fields_to_apply = (
        set(changes.keys())
        if confirmed_fields is None
        else set(changes.keys()) & confirmed_fields
    )
    fields_to_apply -= HUMAN_MAINTAINED_FIELDS

    applied_count = 0

    for field in fields_to_apply:
        if field not in changes:
            continue
        new_value = changes[field]["new"]

        # Convert new value to ruamel.yaml-compatible
        yaml_value = _to_yaml_value(new_value)

        # Update the AST in-place — preserves field position, comments, formatting
        if field in fm_ast:
            fm_ast[field] = yaml_value
        else:
            # Insert new field in correct position
            _insert_field_in_order(fm_ast, field, yaml_value)

        applied_count += 1

    if applied_count == 0:
        return True  # Nothing to apply

    # Write back with preserved body
    success = write_frontmatter_ast(filepath, fm_ast, body)
    if success:
        logger.info(
            "Applied YAML changes to %s: %s",
            filepath.name, sorted(fields_to_apply),
        )
    return success


def _insert_field_in_order(
    fm: CommentedMap,
    field: str,
    value: Any,
) -> None:
    """Insert a field into the CommentedMap in the correct position according to YAML_FIELD_ORDER."""
    # Find where this field should go
    target_idx = YAML_FIELD_ORDER.index(field) if field in YAML_FIELD_ORDER else len(YAML_FIELD_ORDER)

    # Build list of existing keys and find insertion point
    existing_keys = list(fm.keys())
    insert_idx = 0
    for i, existing_key in enumerate(existing_keys):
        existing_idx = (
            YAML_FIELD_ORDER.index(existing_key)
            if existing_key in YAML_FIELD_ORDER
            else len(YAML_FIELD_ORDER)
        )
        if existing_idx < target_idx:
            insert_idx = i + 1
        else:
            break

    # ruamel.yaml CommentedMap supports insert
    fm.insert(insert_idx, field, value)


def create_source_markdown(
    metadata: dict[str, Any],
    body: str,
    filepath: Path,
) -> bool:
    """Create a new source Markdown file with YAML frontmatter and body.

    Args:
        metadata: Complete metadata dict following the YAML schema
        body: Markdown body text (from MinerU or empty)
        filepath: Target file path

    Returns:
        True if created successfully
    """
    defaults: dict[str, Any] = {
        "paper_type": "",
        "topics": [],
        "keywords": [],
        "discipline": "",
        "methodology": "",
        "importance": "",
        "reading_status": "unread",
        "relevance": "",
    }

    for field, default in defaults.items():
        if field not in metadata or metadata[field] is None:
            metadata[field] = default

    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).isoformat()
    if "created" not in metadata:
        metadata["created"] = now
    metadata["modified"] = now

    frontmatter = format_yaml_frontmatter(metadata)
    content = frontmatter + "\n" + body

    filepath.parent.mkdir(parents=True, exist_ok=True)
    filepath.write_text(content, encoding="utf-8", errors="replace")
    logger.info("Created source markdown: %s", filepath.name)
    return True


def get_frontmatter_body(content: str) -> tuple[str, str]:
    """Split markdown content into (frontmatter_yaml_str, body)."""
    match = FRONTMATTER_RE.match(content)
    if not match:
        return "", content
    return match.group(1), content[match.end():]


def has_manual_lock(filepath: Path) -> bool:
    """Check if a source file has sync_lock: true in its YAML frontmatter."""
    fm = read_frontmatter(filepath)
    if fm is None:
        return False
    lock = fm.get("sync_lock", False)
    if isinstance(lock, str):
        return lock.lower() in ("true", "yes", "1")
    return bool(lock)
