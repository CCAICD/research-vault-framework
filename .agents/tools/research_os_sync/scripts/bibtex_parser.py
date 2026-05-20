"""
BibTeX Parser for Zotero-BibTeX → Source Markdown Sync.

Uses bibtexparser (mature library) for robust .bib parsing, handling:
  - Nested braces, LaTeX escapes, multiline fields, complex file fields
  - Zotero Better BibTeX (BBT) extended fields and date formats
  - Post-processing for LaTeX brace stripping and normalization
"""

import hashlib
import json
import logging
import re
from pathlib import Path
from typing import Any

import bibtexparser
from bibtexparser.bparser import BibTexParser
from bibtexparser.customization import homogenize_latex_encoding

logger = logging.getLogger(__name__)

# BibTeX entry type → source_type mapping
ENTRY_TYPE_MAP: dict[str, str] = {
    "article": "article",
    "thesis": "thesis",
    "phdthesis": "thesis",
    "mastersthesis": "thesis",
    "mathesis": "thesis",
    "book": "book",
    "inproceedings": "conference_paper",
    "conference": "conference_paper",
    "standard": "standard",
    "online": "online",
    "incollection": "book_chapter",
    "inbook": "book_chapter",
    "proceedings": "book",
    "techreport": "article",
    "unpublished": "article",
    "misc": "online",
}

DEGREE_MAP: dict[str, str] = {
    "phdthesis": "phd",
    "mastersthesis": "master",
    "mathesis": "master",
    "phd": "phd",
    "master": "master",
    "doctor of philosophy": "phd",
    # Chinese theses
    "博士学位论文": "phd",
    "硕士学位论文": "master",
    "博士": "phd",
    "硕士": "master",
}

# Metadata hash fields (sync-relevant, canonicalized)
METADATA_HASH_FIELDS: list[str] = [
    "title", "authors", "year", "date", "doi", "url", "abstract",
    "keywords", "venue", "publisher", "institution", "degree", "bibliography",
]


# ---------------------------------------------------------------------------
# LaTeX brace cleaning
# ---------------------------------------------------------------------------

_LATEX_BRACE_RE = re.compile(r"\{([^{}]+?)\}")

def _clean_latex_braces(text: str) -> str:
    """Strip LaTeX protective braces from text.

    {Word} → Word
    {Multiple words} → Multiple words
    Handles nested braces via iterative application.
    """
    if not text:
        return text
    prev = None
    while prev != text:
        prev = text
        text = _LATEX_BRACE_RE.sub(r"\1", text)
    return text


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def parse_bibtex_file(bib_path: Path) -> dict[str, dict[str, Any]]:
    """Parse a BibTeX file using bibtexparser and normalize entries.

    Returns dict of citation_key → normalized entry.
    Handles Zotero Better BibTeX exports robustly.
    """
    if not bib_path.exists():
        logger.error("BibTeX file not found: %s", bib_path)
        return {}

    try:
        raw_content = bib_path.read_text(encoding="utf-8", errors="replace")
    except Exception as e:
        logger.error("Cannot read BibTeX file %s: %s", bib_path, e)
        return {}

    # Parse with bibtexparser — NO LaTeX customization to preserve file paths
    parser = BibTexParser(common_strings=True)
    parser.ignore_nonstandard_types = False

    try:
        bib_db = bibtexparser.loads(raw_content, parser=parser)
    except Exception as e:
        logger.error("bibtexparser failed to parse %s: %s", bib_path, e)
        return {}

    entries: dict[str, dict[str, Any]] = {}
    for raw_entry in bib_db.entries:
        cite_key = raw_entry.get("ID", "")
        if not cite_key:
            logger.warning("Skipping BibTeX entry without citation key")
            continue

        try:
            normalized = _normalize_entry(raw_entry)
            entries[cite_key] = normalized
        except Exception as e:
            logger.warning("Failed to normalize entry %s: %s", cite_key, e)

    logger.info("Parsed %d BibTeX entries from %s", len(entries), bib_path)
    return entries


def parse_bibtex_file_raw(bib_path: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Parse BibTeX, returning (successful_raw_entries, failed_entries).

    Used for diagnostic/parse-only mode. Returns the raw bibtexparser
    entries alongside any parse failures.
    """
    if not bib_path.exists():
        logger.error("BibTeX file not found: %s", bib_path)
        return [], [{"key": "FILE_NOT_FOUND", "error": str(bib_path)}]

    try:
        raw_content = bib_path.read_text(encoding="utf-8", errors="replace")
    except Exception as e:
        return [], [{"key": "READ_ERROR", "error": str(e)}]

    # Parse with bibtexparser — NO LaTeX customization to preserve file paths
    parser = BibTexParser(common_strings=True)
    parser.ignore_nonstandard_types = False

    try:
        bib_db = bibtexparser.loads(raw_content, parser=parser)
    except Exception as e:
        logger.error("bibtexparser failed: %s", e)
        return [], [{"key": "PARSE_ERROR", "error": str(e)}]

    return list(bib_db.entries), []


def generate_parse_diagnostic(
    bib_path: Path,
    raw_entries: list[dict[str, Any]],
    failed_entries: list[dict[str, Any]],
    path_mappings: list[dict[str, str]] | None = None,
) -> str:
    """Generate a parse diagnostic report from raw BibTeX entries.

    Returns Markdown report string.
    """
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    total = len(raw_entries) + len(failed_entries)

    lines: list[str] = []
    _h(lines, 1, "BibTeX Parse Diagnostic Report")
    _h(lines, 2, f"{now}")
    _line(lines)
    lines.append(f"**BibTeX file:** `{bib_path}`")
    lines.append(f"**Total entries:** {total}")
    lines.append(f"**Successfully parsed:** {len(raw_entries)}")
    lines.append(f"**Failed to parse:** {len(failed_entries)}")
    _line(lines)

    # ---- Quick stats ----
    ids = [e.get("ID", "") for e in raw_entries]
    ids_present = [i for i in ids if i]
    dois = [_clean_latex_braces(e.get("doi", "").strip()) for e in raw_entries]
    dois_present = [d for d in dois if d]
    titles = [_clean_latex_braces(e.get("title", "").strip()) for e in raw_entries]
    titles_present = [t for t in titles if t]
    authors = [e.get("author", "").strip() for e in raw_entries]
    authors_present = [a for a in authors if a]
    years = [_extract_year(e.get("date", e.get("year", ""))) for e in raw_entries]
    years_present = [y for y in years if y]
    files = [e.get("file", "").strip() for e in raw_entries]
    files_present = [f for f in files if f]

    # Citation key stats
    _h(lines, 2, "Citation Keys")
    lines.append(f"- Missing citation keys: **{len(raw_entries) - len(ids_present)}**")
    dup_ids = [i for i in ids_present if ids_present.count(i) > 1]
    if dup_ids:
        lines.append(f"- Duplicate citation keys: **{len(set(dup_ids))}**")
        for d in sorted(set(dup_ids)):
            lines.append(f"  - `{d}` ({ids_present.count(d)}x)")
    else:
        lines.append("- Duplicate citation keys: **0**")
    _line(lines)

    # DOI stats
    _h(lines, 2, "DOI")
    lines.append(f"- Missing DOI: **{len(raw_entries) - len(dois_present)}**")
    dup_dois = [d for d in dois_present if dois_present.count(d) > 1]
    if dup_dois:
        lines.append(f"- Duplicate DOI: **{len(set(dup_dois))}**")
        for d in sorted(set(dup_dois)):
            lines.append(f"  - `{d}` ({dois_present.count(d)}x)")
    else:
        lines.append("- Duplicate DOI: **0**")
    _line(lines)

    # Metadata completeness
    _h(lines, 2, "Metadata Completeness")
    lines.append(f"- Missing title: **{len(raw_entries) - len(titles_present)}**")
    lines.append(f"- Missing author: **{len(raw_entries) - len(authors_present)}**")
    lines.append(f"- Missing year/date: **{len(raw_entries) - len(years_present)}**")
    _line(lines)

    # File field stats
    _h(lines, 2, "File / PDF Attachment")
    lines.append(f"- Missing file field: **{len(raw_entries) - len(files_present)}**")
    file_invalid = 0
    file_valid = 0
    url_only = 0
    valid_samples: list[str] = []
    invalid_samples: list[dict[str, str]] = []

    for e in raw_entries:
        f = e.get("file", "").strip()
        if f:
            paths = _parse_zotero_file_field(f, path_mappings)
            has_any_valid = False
            for p in paths:
                resolved = p.get("resolved_path", p["path"])
                if Path(resolved).exists():
                    has_any_valid = True
                    if len(valid_samples) < 5:
                        valid_samples.append(
                            f"`{p['path'][:80]}` → `{resolved[:80]}`"
                        )
                    break
            if not has_any_valid:
                file_invalid += 1
                if len(invalid_samples) < 30:
                    invalid_samples.append({
                        "citation_key": e.get("ID", "?"),
                        "raw_file": f[:120],
                        "parsed_path": paths[0]["path"] if paths else "(empty)",
                        "resolved_path": paths[0].get("resolved_path", paths[0]["path"]) if paths else "(empty)",
                    })
            else:
                file_valid += 1
            has_url = any(p["path"].startswith("http") for p in paths)
            if has_url and not has_any_valid:
                url_only += 1
    lines.append(f"- File field present + path valid (after mapping): **{file_valid}**")
    lines.append(f"- File field present but path invalid: **{file_invalid}**")
    lines.append(f"- URL-only entries (no local file): **{url_only}**")
    if path_mappings:
        lines.append(f"- Path mappings applied: **{len(path_mappings)}** rule(s)")
    _line(lines)

    # Valid path samples
    if valid_samples:
        _h(lines, 3, "Valid Path Samples (after mapping)")
        for s in valid_samples:
            lines.append(f"- {s}")
        _line(lines)

    # Invalid path samples (if many)
    if invalid_samples and len(invalid_samples) >= 10:
        _h(lines, 3, f"Invalid Path Samples (first {len(invalid_samples)} of {file_invalid})")
        lines.append("| Citation Key | Raw File Field | Parsed Path | Resolved Path |")
        lines.append("|---|---|---|---|")
        for s in invalid_samples:
            lines.append(
                f"| `{s['citation_key']}` | `{s['raw_file'][:60]}` | "
                f"`{s['parsed_path'][:60]}` | `{s['resolved_path'][:60]}` |"
            )
        _line(lines)

    # Type distribution
    _h(lines, 2, "Entry Type Distribution")
    entrytype_counts: dict[str, int] = {}
    for e in raw_entries:
        et = e.get("ENTRYTYPE", "unknown").lower()
        entrytype_counts[et] = entrytype_counts.get(et, 0) + 1
    lines.append("| ENTRYTYPE | Count |")
    lines.append("|---|---|")
    for et, count in sorted(entrytype_counts.items(), key=lambda x: -x[1]):
        lines.append(f"| `{et}` | {count} |")
    _line(lines)

    # Source type distribution
    _h(lines, 2, "Source Type Distribution")
    st_counts: dict[str, int] = {}
    for e in raw_entries:
        et = e.get("ENTRYTYPE", "misc").lower()
        st = ENTRY_TYPE_MAP.get(et, "online")
        if et == "article" and e.get("entrysubtype", "").lower() == "newspaper":
            st = "newspaper_article"
        st_counts[st] = st_counts.get(st, 0) + 1
    lines.append("| Source Type | Count |")
    lines.append("|---|---|")
    for st, count in sorted(st_counts.items(), key=lambda x: -x[1]):
        lines.append(f"| `{st}` | {count} |")
    _line(lines)

    # Special mappings
    _h(lines, 2, "Special Entry Type Mappings")
    newspaper_count = sum(
        1 for e in raw_entries
        if e.get("ENTRYTYPE", "").lower() == "article"
        and e.get("entrysubtype", "").lower() == "newspaper"
    )
    inproceedings_count = sum(
        1 for e in raw_entries
        if e.get("ENTRYTYPE", "").lower() == "inproceedings"
    )
    incollection_count = sum(
        1 for e in raw_entries
        if e.get("ENTRYTYPE", "").lower() == "incollection"
    )
    lines.append(f"- Newspaper (`article` + `entrysubtype:newspaper`): **{newspaper_count}**")
    lines.append(f"- `inproceedings` → `conference_paper`: **{inproceedings_count}**")
    lines.append(f"- `incollection` → `book_chapter`: **{incollection_count}**")
    _line(lines)

    # Parse failures
    if failed_entries:
        _h(lines, 2, "Parse Failures")
        for fe in failed_entries:
            lines.append(f"- `{fe.get('key', '?')}` — {fe.get('error', 'Unknown error')}")
        _line(lines)

    # Footer
    lines.append("---")
    lines.append(f"*Diagnostic generated by research_os_sync at {now}*")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Entry normalization
# ---------------------------------------------------------------------------

def _normalize_entry(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize a raw bibtexparser entry into standard sync format."""
    entry_type = raw.get("ENTRYTYPE", "misc").lower()
    cite_key = raw.get("ID", "")

    # Map source type
    source_type = ENTRY_TYPE_MAP.get(entry_type, "online")
    if entry_type == "article" and raw.get("entrysubtype", "").lower() == "newspaper":
        source_type = "newspaper_article"

    # Date / year
    date_val = _clean_latex_braces(raw.get("date", ""))
    year = _extract_year(date_val) or _extract_year(raw.get("year", ""))

    # Authors
    authors = _parse_authors(raw.get("author", ""))

    # Title (strip LaTeX braces)
    title = _clean_latex_braces(raw.get("title", ""))

    # Venue
    venue = (
        _clean_latex_braces(raw.get("journaltitle", ""))
        or _clean_latex_braces(raw.get("journal", ""))
        or _clean_latex_braces(raw.get("eventtitle", ""))
        or _clean_latex_braces(raw.get("booktitle", ""))
    )

    # Degree
    degree_raw = raw.get("type", "").lower()
    degree = DEGREE_MAP.get(degree_raw, "")

    # Language
    language = raw.get("langid", "") or raw.get("language", "")

    # Abstract
    abstract = _clean_latex_braces(raw.get("abstract", ""))

    # Keywords
    keywords = _parse_keywords(raw.get("keywords", ""))

    # DOI / URL
    doi = _clean_latex_braces(raw.get("doi", ""))
    url = raw.get("url", "")

    # Source file
    source_file = raw.get("file", "")

    # Bibliography sub-fields
    bibliography: dict[str, str] = {}
    bib_field_map = [
        ("pages", "pages"), ("volume", "volume"), ("issue", "issue"),
        ("number", "number"), ("issn", "issn"), ("isbn", "isbn"),
        ("shortjournal", "shortjournal"), ("shorttitle", "shorttitle"),
        ("location", "location"), ("series", "series"), ("edition", "edition"),
        ("eventtitle", "eventtitle"), ("booktitle", "booktitle"),
        ("urldate", "urldate"),
    ]
    for bib_key, raw_key in bib_field_map:
        val = _clean_latex_braces(raw.get(raw_key, ""))
        if val:
            bibliography[bib_key] = val

    return {
        "id": _generate_id(cite_key),
        "citation_key": cite_key,
        "title": title,
        "authors": authors,
        "year": str(year) if year else "",
        "date": date_val,
        "language": language,
        "source_type": source_type,
        "venue": venue,
        "publisher": _clean_latex_braces(raw.get("publisher", "")),
        "institution": _clean_latex_braces(raw.get("institution", "")),
        "degree": degree,
        "doi": doi,
        "url": url,
        "zotero_key": "",
        "source_file": source_file,
        "abstract": abstract,
        "keywords": keywords,
        "bibliography": bibliography,
        "_raw_type": entry_type,
        "_raw": {k: v for k, v in raw.items() if not k.startswith("_")},
    }


# ---------------------------------------------------------------------------
# Helper functions (unchanged from v1.1.0)
# ---------------------------------------------------------------------------

def _extract_year(date_str: str) -> str:
    if not date_str:
        return ""
    m = re.search(r"(\d{4})", str(date_str))
    return m.group(1) if m else ""


def _parse_authors(author_str: str) -> list[str]:
    if not author_str:
        return []
    authors: list[str] = []
    for part in author_str.split(" and "):
        part = part.strip()
        if not part:
            continue
        part = re.sub(r"\s+", " ", part)
        part = part.replace("{", "").replace("}", "")
        authors.append(part.strip())
    return authors


def _parse_keywords(keywords_str: str) -> list[str]:
    if not keywords_str:
        return []
    parts = re.split(r"[,;]", keywords_str)
    return [p.strip() for p in parts if p.strip()]


def _generate_id(citation_key: str) -> str:
    if not citation_key:
        return ""
    id_val = citation_key.lower().replace(" ", "_")
    id_val = re.sub(r"[^a-z0-9_-]", "", id_val)
    return id_val


def load_path_mappings(skill_dir: Path) -> list[dict[str, str]]:
    """Load path_mappings from sync_config.yaml."""
    try:
        from ruamel.yaml import YAML
        yaml = YAML()
        config_path = skill_dir / "sync_config.yaml"
        if config_path.exists():
            with open(config_path, "r", encoding="utf-8") as f:
                config = yaml.load(f)
            if config and "path_mappings" in config:
                return [
                    {"from": m["from"], "to": m["to"]}
                    for m in config["path_mappings"]
                ]
    except Exception as e:
        logger.warning("Failed to load path_mappings: %s", e)
    return []


def _apply_path_mappings(path_str: str, mappings: list[dict[str, str]] | None) -> str:
    """Apply path remappings to a file path string.

    Each mapping: if path starts with 'from', replace prefix with 'to'.
    Case-insensitive on Windows; normalized separator comparison.
    """
    if not mappings or not path_str:
        return path_str

    result = path_str
    for m in mappings:
        src = m["from"].replace("\\", "/").rstrip("/").lower()
        dst = m["to"].replace("\\", "/").rstrip("/")
        normalized = result.replace("\\", "/")
        if normalized.lower().startswith(src):
            suffix = normalized[len(src):]
            result = dst + suffix
            result = result.replace("/", "\\") if "\\" in path_str else result
            break
    return result


def _parse_zotero_file_field(
    file_field: str,
    path_mappings: list[dict[str, str]] | None = None,
) -> list[dict[str, str]]:
    """Parse Zotero/Better BibTeX file field into list of {path, type, resolved_path}.

    BBT escapes used in file fields:
      \\;   = literal semicolon (path separator)
      \\    = literal backslash
      \\:   = literal colon (drive letter)
      :application/pdf = MIME type suffix

    We unescape then split on unescaped ; first.
    """
    results: list[dict[str, str]] = []
    if not file_field:
        return results

    # Step 1: Unescape BBT escapes
    # \; → literal semicolon placeholder, \\ → \, \: → :
    cleaned = file_field
    cleaned = cleaned.replace("\\\\", "\x00")  # \\ → placeholder
    cleaned = cleaned.replace("\\;", "\x01")   # \; → placeholder
    cleaned = cleaned.replace("\\:", ":")       # \: → :
    cleaned = cleaned.replace("\x00", "\\")     # restore backslash
    cleaned = cleaned.replace("\x01", ";")      # restore semicolon

    # Step 2: Split on ;
    parts = cleaned.split(";")

    # MIME type pattern at end
    _mime_re = re.compile(
        r':(application|text|image|audio|video)/[a-zA-Z0-9.+-]+$'
    )

    for part in parts:
        part = part.strip()
        if not part:
            continue

        mime_match = _mime_re.search(part)
        mime_type = mime_match.group(0).lstrip(":") if mime_match else ""
        path_part = part[:mime_match.start()] if mime_match else part

        # For BBT paired format (same path repeated with different escaping),
        # take the first version (usually single backslashes)
        if path_part.count(":") >= 2:
            # Windows drive letter + another colon — split on ".pdf:" boundary
            path_parts = re.split(r'(?<=\.pdf):(?=[A-Za-z]:)', path_part)
            if path_parts:
                path_part = path_parts[0]

        raw_path = path_part.strip()
        resolved = _apply_path_mappings(raw_path, path_mappings) if path_mappings else raw_path
        if raw_path:
            results.append({
                "path": raw_path,
                "resolved_path": resolved,
                "type": mime_type,
            })

    return results


# ---------------------------------------------------------------------------
# Metadata hash (unchanged from v1.1.0)
# ---------------------------------------------------------------------------

def _canonicalize_authors(authors: Any) -> list[str]:
    if not authors:
        return []
    if isinstance(authors, str):
        authors = [authors]
    return sorted(a.strip().lower() for a in authors if a and str(a).strip())


def _canonicalize_keywords(keywords: Any) -> list[str]:
    if not keywords:
        return []
    if isinstance(keywords, str):
        keywords = [k.strip() for k in keywords.split(",") if k.strip()]
    return sorted(str(k).strip().lower() for k in keywords if k and str(k).strip())


def _canonicalize_bibliography(bib: Any) -> dict[str, str]:
    if not bib or not isinstance(bib, dict):
        return {}
    return {
        str(k).strip().lower(): str(v).strip().lower()
        for k, v in sorted(bib.items()) if v
    }


def compute_metadata_hash(entry: dict[str, Any]) -> str:
    data: dict[str, Any] = {}
    for f in METADATA_HASH_FIELDS:
        val = entry.get(f)
        if val is None:
            continue
        if f == "authors":
            data[f] = _canonicalize_authors(val)
        elif f == "keywords":
            data[f] = _canonicalize_keywords(val)
        elif f == "bibliography":
            data[f] = _canonicalize_bibliography(val)
        else:
            data[f] = str(val).strip().lower()
    serialized = json.dumps(data, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def compute_bib_hash(entries: dict[str, dict[str, Any]]) -> str:
    keys = sorted(entries.keys())
    combined: dict[str, Any] = {}
    for k in keys:
        combined[k] = compute_metadata_hash(entries[k])
    serialized = json.dumps(combined, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def compute_snapshot(entries: dict[str, dict[str, Any]], bib_path: Path) -> dict[str, Any]:
    snapshot_entries: dict[str, dict[str, Any]] = {}
    for key, entry in entries.items():
        snapshot_entries[key] = {
            "id": entry.get("id", ""),
            "citation_key": key,
            "title": entry.get("title", ""),
            "authors": entry.get("authors", []),
            "year": entry.get("year", ""),
            "source_type": entry.get("source_type", ""),
            "metadata_hash": compute_metadata_hash(entry),
            "source_file": entry.get("source_file", ""),
            "doi": entry.get("doi", ""),
            "url": entry.get("url", ""),
        }
    return {
        "version": "1.0.0",
        "bib_path": str(bib_path),
        "bib_hash": compute_bib_hash(entries),
        "total_entries": len(entries),
        "entries": snapshot_entries,
    }


def compare_snapshots(
    old_snapshot: dict[str, Any],
    new_entries: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    old_entries: dict[str, Any] = old_snapshot.get("entries", {})
    old_keys = set(old_entries.keys())
    new_keys = set(new_entries.keys())
    added = new_keys - old_keys
    removed = old_keys - new_keys
    common = old_keys & new_keys
    changed: list[dict[str, Any]] = []
    unchanged: list[str] = []
    for key in sorted(common):
        new_hash = compute_metadata_hash(new_entries[key])
        old_hash = old_entries[key].get("metadata_hash", "")
        if new_hash != old_hash:
            field_changes = _compute_field_diff(old_entries[key], new_entries[key])
            changed.append({
                "citation_key": key,
                "old_hash": old_hash,
                "new_hash": new_hash,
                "field_changes": field_changes,
            })
        else:
            unchanged.append(key)
    return {
        "added": sorted(added),
        "removed": sorted(removed),
        "changed": changed,
        "unchanged": unchanged,
    }


def _compute_field_diff(
    old_entry: dict[str, Any],
    new_entry: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    comparable_fields = [
        "title", "authors", "year", "date", "source_type",
        "source_file", "doi", "url",
    ]
    changes: dict[str, dict[str, Any]] = {}
    for field in comparable_fields:
        old_val = old_entry.get(field)
        new_val = new_entry.get(field)
        if old_val != new_val:
            changes[field] = {"old": old_val, "new": new_val}
    return changes


# Helpers for report formatting

def _h(lines: list[str], level: int, text: str) -> None:
    lines.append(f"{'#' * level} {text}")
    lines.append("")


def _line(lines: list[str]) -> None:
    lines.append("")
