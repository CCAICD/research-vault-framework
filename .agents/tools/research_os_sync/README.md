# Research OS Sync — Zotero-BibTeX → Source Markdown

Hidden sync tool for Obsidian Research OS vault. v1.4.0

## Quick Start

```bash
# Parse-only diagnostic (safe, no side effects)
python .agents/tools/research_os_sync/scripts/sync_sources.py --bib path/to/library.bib --parse-only

# Dry-run (default, safe)
python .agents/tools/research_os_sync/scripts/sync_sources.py --bib path/to/library.bib --dry-run

# Apply (after confirming the report)
python .agents/tools/research_os_sync/scripts/sync_sources.py --bib path/to/library.bib --apply

# Create a confirmed new source Markdown
python .agents/tools/research_os_sync/scripts/sync_sources.py --bib path/to/library.bib --apply --confirm-new citationKey

# Parse an existing source with MinerU and write the body back
python .agents/tools/research_os_sync/scripts/sync_sources.py --bib path/to/library.bib --apply --parse-existing citationKey --with-mineru
```

Or trigger via natural language in any agent that reads `AGENTS.md`:
- "更新一下文库" / "同步一下文献库" / "检查 Zotero 更新"

## Architecture (v1.4.0)

```
.agents/tools/research_os_sync/
├── README.md
├── sync_config.yaml          # Configuration
├── scripts/
│   ├── sync_sources.py       # Main orchestrator
│   ├── bibtex_parser.py      # .bib parsing + stable metadata hash
│   ├── yaml_normalizer.py    # ruamel.yaml AST-level YAML ops
│   ├── link_cleaner.py       # Markdown body cleaning
│   ├── mineru_client.py      # MinerU API v4 (backoff + checkpoint)
│   ├── file_router.py        # File routing, naming & collision guards
│   ├── report_writer.py      # Report generation
│   ├── source_file_paths.py  # Portable Zotero path conversion (1B.6)
│   ├── collection_policy.py         # Collection policy gate (1B.2a-2c)
│   ├── collection_index_cache.py    # Collection index cache (1B.2d)
│   └── source_lifecycle.py          # Deactivation/quarantine/revive
├── tests/
│   ├── test_source_file_paths.py    # Path conversion tests
│   └── test_filename_collision.py  # Collision guard tests
├── state/
│   ├── zotero_snapshot.json   # Previous sync state
│   ├── file_registry.json     # citation_key → markdown_path
│   ├── skipped_no_pdf.json    # Entry attachment classification state
│   ├── sync_history.jsonl     # Audit trail
│   └── ingest_queue.json      # New entries ingest tracker
├── reports/                   # Generated reports
└── quarantine/                # Orphaned source quarantine
```

## Entry Classification

| Category | Definition | Creates Source? | Enters MinerU? |
|---|---|---|---|
| `new_source_candidates_with_valid_attachment` | Valid PDF/Word attachment exists | Yes | Yes |
| `new_citation_only_entries` | No valid attachment (default) | No | No |
| `new_invalid_attachment_entries` | File field present but path broken | No | No |
| `new_unmatched_bib_entries` | Sum of all three above | — | — |

- **citation-only is NOT an error.** It means the entry exists in BibTeX for citation purposes.
- **invalid attachment is diagnostic only.** Fix the path before re-classifying.
- Only `new_source_candidates_with_valid_attachment` enter the ingest queue / MinerU pipeline.

## Key Migration Detection

When a citation_key disappears from BibTeX (orphaned) and a new key appears, the tool auto-detects `key_changed_candidate` pairs using:

| Signal | Weight |
|--------|--------|
| DOI exact match | Strong — single signal triggers |
| Normalized title similarity ≥ 0.8 | Medium |
| Normalized URL match | Medium |
| Source file / attachment filename similarity | Medium |
| Zotero storage key similarity | Weak |
| Title + author + year combined similarity | Medium |

**Trigger rule:** DOI exact match OR ≥ 2 medium signals.

**Default recommendation:** source repair / key migration to existing source `.md`.
**Never by default:** create new source markdown, modify body, rename file, move file, call MinerU, reparse PDF.

## Key Features

### YAML Precision
- Uses **ruamel.yaml** (RoundTrip mode) for AST-level field updates
- Preserves formatting, multiline, comments, and field order

### Stable Metadata Hash
- Only sync-relevant BibTeX fields included
- Authors/keywords **canonicalized** (trim, lowercase, sorted)
- Human fields excluded from hash

### Rename Freeze
- Only renames on: first author change, year change, or title semantic change
- Never renames for capitalization, author formatting, or minor corrections

### Manual Lock
- Set `sync_lock: true` in YAML frontmatter to freeze a file
- Locked files: no YAML updates, no renames, no moves

### MinerU Resilience
- Serial processing by default (max 3 concurrent)
- Exponential backoff + checkpoint resume
- Explicit execution only: use `--with-mineru` with `--confirm-new` or `--parse-existing`
- Batch result parsing follows MinerU API v4: `/api/v4/extract-results/batch/{batch_id}` returns `data.extract_result`

### Collection Policy Gate (Phase 1B.2d — policy-adjusted ingest eligibility preview)

Uses Better BibLaTeX multi-bib export to determine sync eligibility via Zotero collections.

- **Data source:** `library-*.bib` files (39 collection files)
- **Index:** `citation_key → [collection_path, ...]` from filenames
- **Default:** `collection_policy.enabled = false` — pipeline unchanged
- **Phase 1B.2b:** Policy-adjusted classification preview in dry-run report
  - Baseline `classify_entries()` unchanged: `new_sc=0, ci=77, ia=2`
  - Preview does NOT drive ingest queue, YAML plan, apply, MinerU, or source creation
- **Phase 1B.2c:** Policy-adjusted ingest eligibility preview (`a03f3b0`)
  - New config field: `affect_ingest_eligibility: false` (default)
  - When `enabled=true` AND `affect_ingest_eligibility=true`: ingest queue uses policy-adjusted classification
  - Phase 1B.5 production behavior: policy can affect ingest eligibility in apply mode
  - `sync_config.yaml` rules are currently persisted to all-include (`include_if_any: ["**"]`)
- **Phase 1B.2d:** Collection index cache (`collection_index_cache.json`) — sha256-based manifest, auto-invalidates on bib file change. Avoids re-parsing 39 library-*.bib files every run.
- **Not yet implemented:**
  - Collection-policy-driven source lifecycle apply behavior
  - Source creation/YAML modification directly from collection labels

## Paper Source Buckets

`01_Sources/01_papers/` is split into numbered buckets (hard cap 500 files each):

| Bucket | Files | Status |
|--------|:---:|------|
| `01_papers_0001/` | 500 | full |
| `01_papers_0002/` | 500 | full |
| `01_papers_0003/` | 90 | active (current routing) |

- **Strategy:** append-only numbered buckets. When `0003` reaches 500, update `sync_config.yaml` → `article: "01_Sources/01_papers_0004"`.
- **Wikilinks:** Obsidian basename `[[note]]` links survive cross-bucket moves (verified 2026-05-15).
- Old empty `01_papers/` preserved as placeholder.

## Safety

- **Dry-run by default**
- **YAML changes require per-field confirmation**
- **Human fields never auto-overwritten**
- **Git clean required** for apply
- **Deletions → quarantine** — never permanent
- **Collection policy dry-run first** - policy-affected apply requires explicit user confirmation after report review

## MinerU

Token lookup order:
1. `MINERU_API_TOKEN` environment variable
2. Local ignored file: `.agents/tools/research_os_sync/secrets/mineru_api_token.txt`
3. Legacy fallback file: `.claude/research_os_sync/secrets/mineru_api_token.txt`

If MinerU parsing is requested and no token is found, the sync command fails with a prompt pointing to the local token file. Never commit the token file.

Operational notes:
- `--apply` alone does not call MinerU.
- `--confirm-new <key>` creates the source Markdown; add `--with-mineru` to parse immediately.
- `--parse-existing <key> --with-mineru` reparses/fills an existing source Markdown.
- Runtime outputs are ignored: `mineru_results/`, `state/mineru_checkpoints/`, and `secrets/`.
