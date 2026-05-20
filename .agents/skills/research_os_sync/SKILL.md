---
name: research_os_sync
description: >-
  Synchronize Zotero BibTeX exports to Obsidian source Markdown files. Parses
  .bib, diffs against 01_Sources/, detects new/deleted/changed entries,
  generates sync plan with YAML change reports, MinerU PDF parsing candidates,
  ingest queue, and part-folder capacity. Supports rename freeze, manual lock
  (sync_lock: true), and stable metadata hashing. Use when user says
  "更新一下文库", "同步一下文献库", "更新知识库source", "检查Zotero更新", or any similar
  request to sync the literature library from Zotero.
---

# Research OS Sync — v1.4.0

## Core Rules (NEVER VIOLATE)

1. **Default: dry-run**. Always `--dry-run` first. Never apply without explicit user confirmation.
2. **YAML changes require per-field confirmation**. Show old→new for each field. User may approve selectively.
3. **Never auto-overwrite human fields**: `topics`, `paper_type`, `discipline`, `methodology`, `importance`, `relevance`.
4. **Rename freeze**: Only rename on first-author/year/semantic-title changes. Never for capitalization or formatting. Renames require separate confirmation.
5. **Manual lock**: If `sync_lock: true` in YAML frontmatter, skip ALL modifications to that file (YAML updates, renames, moves).
6. **Never auto-delete**: Orphaned sources are marked only. `--allow-delete` moves to quarantine.
7. **Git clean required for apply**.
8. **MinerU only after confirmation**.
9. **No migrate-to-parts auto-execution** — report capacity only, suggest migration.
10. **Collection policy gate**: Currently dry-run observability only. All collections default to `include`. See `sync_config.yaml` collection_policy section.

## Implementation Location

The agent-neutral skill contract lives here: `.agents/skills/research_os_sync/SKILL.md`.

The current executable implementation lives at `.agents/tools/research_os_sync/`.

## Workflow

### Step 0: Parse-only diagnostic (first time or new .bib)

Before first dry-run on a new or unfamiliar .bib:

```bash
python .agents/tools/research_os_sync/scripts/sync_sources.py --bib "<path>" --parse-only
```

This validates the .bib without touching 01_Sources or any state. Review the diagnostic report for:
- Parse failures / malformed entries
- Missing citation keys / duplicate keys
- Missing titles/authors/years
- Entry type and source type distribution

### Step 1: Locate .bib file
Ask user for path. Common: `D:\BaiduSyncdisk\zotero\*.bib`

### Step 2: Run dry-run
```bash
cd <vault_root>
python .agents/tools/research_os_sync/scripts/sync_sources.py --bib "<path>" --dry-run
```

### Step 2.5: Collection Policy Gate (optional)

If `collection_policy.enabled: true`, the dry-run report includes:
- Collection index summary (keys across collections, coverage)
- Policy-adjusted classification preview
- Policy-adjusted ingest eligibility preview (if `affect_ingest_eligibility: true`)

The policy does NOT change classification or ingest in apply mode. It is preview-only until production enablement.

See `.agents/tools/research_os_sync/sync_config.yaml` section `collection_policy`.

### Step 3: Present report
Read `.agents/tools/research_os_sync/reports/` and summarize:
1. **Summary counts**: new, removed, changed, unchanged, locked
2. **:lock: Locked files** (sync_lock: true) — skipped from all changes
3. **:warning: YAML changes** — per-file, per-field old→new
4. **Planned renames** — only major changes; cosmetic changes frozen
5. **Orphaned sources**
6. **Skipped (no PDF)**
7. **MinerU candidates**
8. **Ingest queue** — new entries staged for processing
9. **Part folder capacity** (suggest migration, don't execute)

### Step 4: Request confirmation
- Which YAML fields to apply per file?
- Approve renames? (separate confirmation per rename)
- Create new markdowns? (with or without MinerU)
- Quarantine orphaned sources? (`--allow-delete`)
- **Never auto-migrate parts** — only suggest

### Step 5: Apply
```bash
python .agents/tools/research_os_sync/scripts/sync_sources.py --bib "<path>" --apply [--allow-delete]
```

For new source creation and MinerU parsing, use explicit confirmation:

```bash
# Create a new source Markdown for one reviewed candidate
python .agents/tools/research_os_sync/scripts/sync_sources.py --bib "<path>" --apply --confirm-new "<citation_key>"

# Parse/fill an existing source Markdown with MinerU
python .agents/tools/research_os_sync/scripts/sync_sources.py --bib "<path>" --apply --parse-existing "<citation_key>" --with-mineru

# Create and parse a new source in one confirmed operation
python .agents/tools/research_os_sync/scripts/sync_sources.py --bib "<path>" --apply --confirm-new "<citation_key>" --with-mineru
```

### Step 6: Post-apply
- Point to `.agents/tools/research_os_sync/reports/source_sync_report_latest.md`

## YAML Precision (ruamel.yaml)
- Uses ruamel.yaml RoundTrip mode for AST-level updates
- Preserves formatting, multiline, comments, field order
- No regex-based frontmatter replacement

## Metadata Hash
- Only includes sync-relevant BibTeX fields
- Authors/keywords canonicalized (trim, lowercase, sorted)
- Excludes human fields (topics, importance, etc.)

## Ingest Queue
New entries tracked through stages: bib_parsed → pdf_validated → queued_for_mineru → mineru_completed → markdown_created. State at `.agents/tools/research_os_sync/state/ingest_queue.json`.

## Entry Classification

- **source_candidate** = valid PDF/Word attachment exists. Eligible for MinerU + source creation.
- **citation-only** = no valid attachment. Default classification. NOT an error. No source created.
- **invalid attachment** = file field present but path broken. Diagnostic only.
- Only `new_source_candidates_with_valid_attachment` enter ingest_queue / MinerU.

## Key-Changed Candidate Detection

When a citation_key disappears from BibTeX (orphaned) AND a new key appears with:
- Matching DOI, OR
- Title similarity > 0.8, OR
- Same Zotero storage directory

→ Auto-flagged as `key_changed_candidate`. Treat as key migration, not orphan + new source.
For re-created Zotero entries: apply key migration + metadata refresh to the existing source `.md`.

## Collection Policy Gate (Phase 1B.2c)

Uses Better BibLaTeX multi-bib export (`library-*.bib` files) to determine per-entry sync eligibility via Zotero collection membership.

- **Default:** `collection_policy.enabled = false` — no impact on pipeline
- **Data source:** Collection .bib filenames → `citation_key → [collection_path]` index
- **Phase 1B.2b:** Policy-adjusted classification preview in dry-run report
  - Baseline `classify_entries()` unchanged (`new_sc=0, ci=77, ia=2`)
  - Preview shows policy impact without changing classification
- **Phase 1B.2c:** Policy-adjusted ingest eligibility preview (`a03f3b0`)
  - New config field: `affect_ingest_eligibility: false` (default off)
  - When `enabled=true` AND `affect_ingest_eligibility=true`: ingest queue uses policy-adjusted classification
  - Does NOT drive apply, MinerU, or source creation
  - Apply path always uses baseline classification
- **Safety:** Never creates sources, deletes sources, calls MinerU, or auto-applies
- **Not yet:** Apply behavior, rules persistence to `sync_config.yaml`

## MinerU
- Token: `MINERU_API_TOKEN` environment variable
- Serial processing by default (max 3 concurrent)
- Exponential backoff + checkpoint resume
