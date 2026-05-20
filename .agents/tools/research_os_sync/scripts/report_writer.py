"""
Report Writer for Zotero-BibTeX → Source Markdown Sync.

Generates structured Markdown sync reports for both dry-run and apply modes.
"""

import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


def generate_report(
    diff: dict[str, Any],
    bib_entries: dict[str, dict[str, Any]],
    registry: dict[str, dict[str, Any]],
    skipped_pdf: list[dict[str, Any]],
    mineru_plan: list[dict[str, Any]],
    part_status: list[dict[str, Any]],
    yaml_changes: list[dict[str, Any]],
    rename_plan: list[dict[str, Any]],
    orphaned: list[dict[str, Any]],
    unknown_types: list[dict[str, Any]],
    missing_metadata: list[dict[str, Any]],
    mode: str,
    bib_path: str,
    git_status: dict[str, Any],
    extra_notes: list[str] | None = None,
) -> str:
    """Generate a full sync report in Markdown format.

    Returns the report content as a string.
    """
    now = datetime.now(timezone.utc)
    timestamp = now.strftime("%Y-%m-%d %H:%M UTC")

    lines: list[str] = []
    _h(lines, 1, f"Zotero → Source Sync Report")
    _h(lines, 2, f"{mode.upper()} — {timestamp}")

    _line(lines)
    lines.append(f"**BibTeX file:** `{bib_path}`")
    lines.append(f"**Mode:** `{mode}`")
    _line(lines)

    # Summary
    _h(lines, 2, "Summary")
    lines.append(f"- BibTeX entries: **{len(bib_entries)}**")
    lines.append(f"- Source markdowns: **{len(registry)}**")
    lines.append(f"- New entries: **{len(diff.get('added', []))}**")
    lines.append(f"- Removed from BibTeX: **{len(diff.get('removed', []))}**")
    lines.append(f"- Metadata changed: **{len(diff.get('changed', []))}**")
    lines.append(f"- Unchanged: **{len(diff.get('unchanged', []))}**")
    lines.append(f"- YAML changes needed: **{len(yaml_changes)}**")
    lines.append(f"- Files to rename: **{len(rename_plan)}**")
    lines.append(f"- Orphaned sources: **{len(orphaned)}**")
    lines.append(f"- Citation-only / no attachment: **{len(skipped_pdf)}**")
    lines.append(f"- MinerU candidates: **{len(mineru_plan)}**")
    _line(lines)

    # Git status
    _h(lines, 2, "Git Status")
    if git_status.get("clean"):
        lines.append(":white_check_mark: Working tree **clean** — safe to apply.")
    else:
        lines.append(":warning: Working tree **NOT clean** — commit or backup before apply!")
        if git_status.get("changes"):
            lines.append("```")
            lines.append(git_status["changes"])
            lines.append("```")
    # git diff --stat (if available)
    if git_status.get("diff_stat"):
        _h(lines, 3, "git diff --stat")
        lines.append("```")
        lines.append(git_status["diff_stat"])
        lines.append("```")
    _line(lines)

    # Part folder capacity
    _h(lines, 2, "Part Folder Capacity")
    _part_capacity_table(lines, part_status)
    _line(lines)

    # New entries
    if diff.get("added"):
        _h(lines, 2, "New Entries")
        lines.append(f"**{len(diff['added'])}** entries found in BibTeX but not in sources:")
        _line(lines)
        for cite_key in diff["added"]:
            entry = bib_entries.get(cite_key, {})
            title = entry.get("title", "N/A")
            source_type = entry.get("source_type", "unknown")
            has_pdf = bool(entry.get("source_file", ""))
            pdf_status = ":white_check_mark: has PDF" if has_pdf else ":x: no PDF"
            lines.append(f"- `{cite_key}` — **{title}** ({source_type}) {pdf_status}")
        _line(lines)

    # No PDF / mineru candidates
    if mineru_plan:
        _h(lines, 2, "MinerU Candidates")
        lines.append(f"**{len(mineru_plan)}** files ready for MinerU parsing:")
        _line(lines)
        for plan in mineru_plan:
            lines.append(f"- `{plan.get('citation_key', '?')}` → `{plan.get('file', '?')}`")
            if plan.get("limits_ok") is False:
                lines.append(f"  - :warning: Limit issue: {plan.get('limit_reason', '')}")
        _line(lines)

    if skipped_pdf:
        _h(lines, 2, "Citation-Only & Invalid Attachment Entries")
        lines.append(f"**{len(skipped_pdf)}** entries without valid PDF/Word attachment "
                      "(default: citation-only, not an error):")
        _line(lines)
        for sp in skipped_pdf:
            lines.append(
                f"- `{sp.get('citation_key', '?')}` — {sp.get('reason', '?')} "
                f"| title: {sp.get('title', 'N/A')}"
            )
        _line(lines)

    # Metadata changes
    if diff.get("changed"):
        _h(lines, 2, "Metadata Changes")
        lines.append(f"**{len(diff['changed'])}** entries have BibTeX metadata changes:")
        _line(lines)
        for change in diff["changed"]:
            cite_key = change["citation_key"]
            lines.append(f"### `{cite_key}`")
            _line(lines)
            for field, vals in change.get("field_changes", {}).items():
                old = _truncate(str(vals.get("old", "")))
                new = _truncate(str(vals.get("new", "")))
                lines.append(f"- **{field}**: `{old}` → `{new}`")
            _line(lines)

    # YAML change plan
    if yaml_changes:
        _h(lines, 2, ":warning: YAML Change Plan — REQUIRES CONFIRMATION")
        lines.append(f"**{len(yaml_changes)}** files need YAML updates. "
                      "These will NOT be applied until confirmed.")
        _line(lines)
        for yc in yaml_changes:
            cite_key = yc.get("citation_key", "?")
            filepath = yc.get("markdown_path", "?")
            lines.append(f"### `{cite_key}` → `{filepath}`")
            _line(lines)
            for field, vals in yc.get("changes", {}).items():
                old = _truncate(str(vals.get("old", "")))
                new = _truncate(str(vals.get("new", "")))
                lines.append(f"- **{field}**: `{old}` → `{new}`")
            _line(lines)

    # Rename plan
    if rename_plan:
        _h(lines, 2, "Planned Renames")
        for rp in rename_plan:
            lines.append(
                f"- `{rp.get('old_path', '?')}` → `{rp.get('new_path', '?')}` "
                f"| reason: {rp.get('reason', '?')}"
            )
        _line(lines)

    # Orphaned sources
    if orphaned:
        _h(lines, 2, "Orphaned Sources (not in BibTeX, no key-changed match)")
        lines.append("These source markdowns exist but their citation keys are "
                      "no longer in the BibTeX file and no key-changed candidate was detected:")
        _line(lines)
        for o in orphaned:
            lines.append(
                f"- `{o.get('citation_key', '?')}` → `{o.get('markdown_path', '?')}` "
                f"| {o.get('title', 'N/A')}"
            )
        lines.append("")
        lines.append(":warning: Use `--allow-delete` to move these to quarantine. "
                      "They will NOT be deleted unless explicitly authorized.")
        _line(lines)

    # Unknown source types
    if unknown_types:
        _h(lines, 2, "Unknown Source Types")
        for ut in unknown_types:
            lines.append(
                f"- `{ut.get('citation_key', '?')}` — type: `{ut.get('source_type', '?')}` "
                f"| will go to `01_Sources/` root"
            )
        _line(lines)

    # Missing metadata
    if missing_metadata:
        _h(lines, 2, "Missing Metadata")
        for mm in missing_metadata:
            lines.append(
                f"- `{mm.get('citation_key', '?')}` — missing: "
                f"{', '.join(mm.get('missing', []))}"
            )
        _line(lines)

    # Needs manual review
    _h(lines, 2, "Needs Manual Review")
    review_items: list[str] = []
    if yaml_changes:
        review_items.append(f"- :warning: **{len(yaml_changes)} YAML changes** need confirmation")
    if orphaned:
        review_items.append(f"- :grey_question: **{len(orphaned)} orphaned sources** — review before deletion")
    if skipped_pdf:
        review_items.append(f"- :grey_question: **{len(skipped_pdf)} entries without valid attachment** — default citation-only, review if any need source")
    if unknown_types:
        review_items.append(f"- :grey_question: **{len(unknown_types)} unknown source types** — manual classification needed")
    if rename_plan:
        review_items.append(f"- :warning: **{len(rename_plan)} planned renames** — review before applying")
    if not review_items:
        review_items.append("- :white_check_mark: Nothing needs manual review")
    lines.extend(review_items)
    _line(lines)

    # Extra notes
    if extra_notes:
        _h(lines, 2, "Notes")
        for note in extra_notes:
            lines.append(f"- {note}")
        _line(lines)

    # Footer
    lines.append("---")
    lines.append(f"*Report generated by research_os_sync v1.0.0 at {timestamp}*")

    return "\n".join(lines)


def save_report(
    report_content: str,
    reports_dir: Path,
    mode: str,
) -> Path:
    """Save report to the reports directory.

    Returns the path to the saved report.
    """
    now = datetime.now(timezone.utc)
    filename = now.strftime("%Y-%m-%d_%H%M") + f"_sync_report.md"
    filepath = reports_dir / filename

    filepath.parent.mkdir(parents=True, exist_ok=True)
    filepath.write_text(report_content, encoding="utf-8")

    logger.info("Report saved to: %s", filepath)
    return filepath


def save_summary_to_index(
    report_content: str,
    vault_root: Path,
) -> Path | None:
    """Save the latest sync report under the agent-neutral tool reports directory."""
    reports_dir = vault_root / ".agents" / "tools" / "research_os_sync" / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    index_file = reports_dir / "source_sync_report_latest.md"

    index_file.write_text(report_content, encoding="utf-8")
    logger.info("Latest report saved to: %s", index_file)
    return index_file


def append_sync_history(
    history_path: Path,
    record: dict[str, Any],
) -> None:
    """Append a sync record to the JSONL history file."""
    import json

    record["timestamp"] = datetime.now(timezone.utc).isoformat()

    history_path.parent.mkdir(parents=True, exist_ok=True)
    with open(history_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


# Helper functions

def _h(lines: list[str], level: int, text: str) -> None:
    """Add a heading."""
    lines.append(f"{'#' * level} {text}")
    lines.append("")


def _line(lines: list[str]) -> None:
    """Add a blank line."""
    lines.append("")


def _truncate(s: str, max_len: int = 80) -> str:
    """Truncate a string for display."""
    if len(s) <= max_len:
        return s
    return s[:max_len - 3] + "..."


def _part_capacity_table(lines: list[str], part_status: list[dict[str, Any]]) -> None:
    """Generate a part capacity table."""
    if not part_status:
        lines.append("*No source folders found.*")
        return

    lines.append("| Source Type | Folder | Files | Parts | Status |")
    lines.append("|---|---:|---:|---|")
    for ps in part_status:
        st = ps.get("source_type", "?")
        folder = ps.get("folder", "?")
        total = ps.get("total_md", 0)
        parts = ps.get("part_count", 0)
        needs_mig = ps.get("needs_migration", False)

        if needs_mig:
            status_text = ":warning: Needs part migration"
        elif parts > 0:
            full_parts = sum(
                1 for p in ps.get("parts_status", []) if p.get("full")
            )
            if full_parts == parts:
                status_text = ":white_check_mark: All parts full (next will be created)"
            else:
                status_text = f":white_check_mark: {parts - full_parts}/{parts} parts have capacity"
        else:
            status_text = ":white_check_mark: OK"

        lines.append(f"| {st} | {folder} | {total} | {parts} | {status_text} |")
