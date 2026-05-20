# Research OS Sync — Project Handoff

**Last updated:** 2026-05-18 (Phase 1B.6 final verification & closure)

## 0. Purpose

This file is the **long-term recovery entry point** for the Research OS / Zotero-BibTeX Sync project. Any new AI or Claude Code session that has lost chat context should read this file first, before taking any action on the vault, the sync tool, or the collection policy.

It records the current state, stable invariants, implemented features, safety rules, and recommended next steps. It is kept up to date as implementation progresses through Phase 1B and beyond.

**First-read protocol:** See §9.

---

## 1. Current State Snapshot

| Attribute | Value |
|-----------|-------|
| First apply date | 2026-05-15 |
| Current date | 2026-05-18 |
| Current phase | Phase 1B.6 — CLOSED / VERIFIED |
| First apply implementation commit | `b746a73` — `first_apply_success` |
| Implementation commit (portable paths + collision guards) | `1414d9d` — `feat: add portable Zotero source paths and filename collision guards` |
| Documentation follow-up commit | `a8190e4` — `docs: record portable paths and collision guards in handoff, readme, skill` |
| Closure tag | `phase-1b-portable-paths-collision-guards-2026-05-17` |
| First apply success commit | `b746a73` |
| Latest handoff verification | 2026-05-18 dry-run + 26/26 unittest (Anaconda Python) |
| Working tree | **NOT clean** — ~29 unrelated modified/untracked files in `01_Sources/`, plugins, config; sync scripts themselves are clean |
| Vault root | `D:\BaiduSyncdisk\obsidian_valut\research` |

### Numbered Paper Source Buckets (2026-05-15)

`01_Sources/01_papers/` has been split into numbered buckets (hard cap 500):

| Bucket | Files | Status |
|--------|:---:|------|
| `01_papers_0001/` | 500 | full |
| `01_papers_0002/` | 500 | full |
| `01_papers_0003/` | 90 | active (current routing target) |

- **Strategy:** append-only numbered buckets. When `0003` reaches 500, manually update `sync_config.yaml` → `article: "01_Sources/01_papers_0004"`.
- **Old `01_papers/`:** preserved empty, delete after at least one stable real-ingest cycle.
- **Wikilinks:** Obsidian basename wikilinks survive cross-bucket moves (verified 2026-05-15).
- **Migration commit:** `e3a556c`.

### Important Tags

```
phase-1a-stable-2026-05-12
phase-1b-2a-collection-observability-2026-05-12
phase-1b-2b-classification-preview-2026-05-12
phase-1b-all-include-strategy-2026-05-13
phase-1b-2c-ingest-eligibility-design-2026-05-13
phase-1b-2c-ingest-eligibility-implementation-2026-05-13
phase-1b-2c-closed-2026-05-13
phase-1b-source-lifecycle-design-2026-05-13
phase-1b-complete-2026-05-15
phase-1b-portable-paths-collision-guards-2026-05-17
```

---

## 2. Stable Baseline Metrics

These are the **Phase 1A stable invariants** that must never regress. Any sync run (dry-run or otherwise) should produce these values when `collection_policy.enabled = false`.

| Metric | Expected Value | Stability |
|--------|:---:|:---:|
| BibTeX total | **1,311** | Since Phase 1A |
| `01_Sources/` Markdown total | **1,233** | Post zhou ingest + bucket migration |
| Matched existing sources | **1,233** | Post zhou ingest + bucket migration |
| Scanned source markdowns | **1,233** | Verified 2026-05-15 across 3 buckets |
| Orphaned sources | **0** | Since Phase 1A |
| New unmatched BibTeX entries | **78** | Post zhou ingest |
| `new_source_candidates_with_valid_attachment` | **0** | Since Phase 1A |
| `new_citation_only_entries` | **76** | Post zhou ingest |
| `new_invalid_attachment_entries` | **2** | Since Phase 1A |
| Duplicate DOI citation variants | **6** | Since Phase 1A |
| Duplicate source risk | **0** | Since Phase 1A |
| Key-changed candidates | **0** | Since Phase 1A |
| YAML changes needed | **0** | Since Phase 1A |

**Critical distinction:** The 78 "new unmatched BibTeX entries" are NOT new source candidates. They break down as 76 citation-only (no valid attachment) + 2 invalid attachment. Only entries with valid PDF/Word attachments are source candidates, and currently there are 0 new ones.

### Post-Apply Verification (2026-05-15)
All invariants verified after first `--apply`: 1311/1232/79/0/77/2 — zero regression.

---

### Current Dry-Run Verification (2026-05-15 11:35 Asia/Shanghai)
Dry-run with the current production policy posture verified:

- BibTeX entries: 1,311
- Matched existing sources: 1,232
- New unmatched BibTeX entries: 79
- `new_source_candidates_with_valid_attachment`: 0
- `new_citation_only_entries`: 77
- `new_invalid_attachment_entries`: 2
- Key-changed candidates: 0
- Orphaned sources: 0
- YAML changes needed: 0
- Planned renames: 0
- Report: `.agents/tools/research_os_sync/reports/2026-05-15_0336_sync_report.md`

### Current Apply + MinerU Verification (2026-05-15 16:19 Asia/Shanghai)
One newly attached PDF was processed end-to-end:

- Citation key: `zhouBrazilianSplittingCrack2026`
- New source Markdown created: `01_Sources/01_papers/Zhou 2026 - Brazilian Splitting Crack Propagation Characteristics and Micro-Mechanism in Center Cracked.md`
- MinerU parse/write-back succeeded: `mineru_success_count=1`, `mineru_failed_count=0`
- Final sync shape: matched sources 1,233; new unmatched BibTeX 78; new source candidates 0; citation-only 76; invalid attachments 2
- Latest report: `.agents/tools/research_os_sync/reports/source_sync_report_latest.md`

---

## 3. Implemented Features

### Phase 1A — Stable Baseline

- BibTeX parsing, diff computation, file registry
- Entry classification: source candidates vs citation-only vs invalid-attachment
- YAML change plan, rename plan, orphan detection
- MinerU integration (gated behind `MINERU_API_TOKEN`)
- Dry-run report generation
- Apply path with safety gates (git clean, confirmations)

### Phase 1B.2a — Collection Observability

- Multi-bib collection index from 39 `library-*.bib` files
- `citation_key → [collection_path, ...]` mapping
- Collection policy gate dry-run observability in report

### Phase 1B.2b — Policy-Adjusted Classification Preview

- `build_policy_adjusted_classification_preview()` — policy labels applied to classification
- `compare_baseline_vs_policy_preview()` — delta computation
- Preview does NOT drive ingest queue, YAML plan, apply, MinerU, or source creation
- Baseline `classify_entries()` completely unchanged

### Phase 1B.2c — Policy-Adjusted Ingest Eligibility Preview (`a03f3b0`)

- New config field: `affect_ingest_eligibility: false` (default)
- `build_policy_adjusted_ingest_classification()` — merges policy preview entries with baseline attachment metadata
- `ingest_classif` variable in `run_sync()` — switches between baseline and policy-adjusted
- **Dry-run can use policy-adjusted ingest eligibility only when:**
  - `collection_policy.enabled = true` AND
  - `collection_policy.affect_ingest_eligibility = true` AND
  - `mode != "apply"`
- Historical 1B.2c safety behavior: apply path used baseline classification. Superseded by Phase 1B.5 production behavior.
- All 7 tests passed, zero regressions

### Phase 1B.2d — Collection Index Cache (2026-05-15)
- `collection_index_cache.py` — sha256-based manifest, auto-invalidates on bib file change
- Integrated into `run_sync()` Step 6.5 — cache-first, rebuild on miss
- Verified: second run loads 694 keys from cache, skips 39 bib parses

### Phase 1B.3 — Documentation Update (2026-05-15)
- SKILL.md v1.2.0: collection policy workflows, state files, architecture tree
- README.md v1.2.0: updated scripts tree, 1B.2d cache, safety rules

### Phase 1B.5 — Production Enablement (2026-05-15)
- Removed `mode != "apply"` restriction — policy now affects ingest in apply mode
- `sync_config.yaml`: `dry_run_only` flag configurable
- First `--apply` executed successfully: zero file modifications, all invariants stable

### MinerU Production Repair (2026-05-15)
- Added explicit CLI confirmations:
  - `--confirm-new <citation_key>` creates a new source Markdown.
  - `--parse-existing <citation_key> --with-mineru` parses an existing source with MinerU and writes the parsed body back.
- Added local ignored token file support:
  - Env first: `MINERU_API_TOKEN`
  - Fallback file: `.agents/tools/research_os_sync/secrets/mineru_api_token.txt`
- Fixed MinerU batch result parsing per official API docs:
  - Batch result endpoint returns `data.extract_result`, not `data.files`.
  - States include `waiting-file`, `pending`, `running`, `converting`, `done`, `failed`.
- Fixed checkpoint behavior:
  - Only successful files are marked completed.
  - `state/mineru_checkpoints/` is ignored runtime state.
- Confirmed successful parse/write-back for `zhouBrazilianSplittingCrack2026`.

### Source Lifecycle Module
- `source_lifecycle.py` — deactivation detection, quarantine index, revive candidate matching
- Code ready; activated when collection policy generates `exclude` labels

### Infrastructure
- `.gitignore` — excludes runtime state files (ingest_queue, zotero_snapshot, sync_history, file_registry, skipped_no_pdf)

---

## 4. Current Config Truth

The persistent `sync_config.yaml` at `.agents/tools/research_os_sync/sync_config.yaml` currently contains:

```yaml
collection_policy:
  enabled: true                    # production policy posture
  dry_run_only: false
  affect_ingest_eligibility: true

  include_if_any:
    - "**"                         # all-include persisted
  exclude_if_any: []
  citation_only_if_any: []

  default_for_unclassified: "include"   # persisted
```

**Critical facts:**

- All-include rules PERSISTED and validated
- First `--apply` executed 2026-05-15 with zero side effects
- Production config tested: enabled=true, affect_ingest_eligibility=true, dry_run_only=false → dry-run passed all checks
- Current config remains production policy posture: enabled=true, affect_ingest_eligibility=true, dry_run_only=false
- Dry-run on 2026-05-15 11:35 Asia/Shanghai passed all baseline checks with zero planned changes
- Do not assume the older "safe default reset" note is current

---

## 5. Collection Policy Strategy

### Final Strategy Decision (2026-05-13)

**All current Zotero collections are conceptually `include`.** This was decided and persisted 2026-05-15 to `sync_config.yaml`.

### Rationale

- User will later significantly simplify Zotero classification
- Zotero collections will become **coarse routing only**: `include` / `citation_only` / `exclude`
- Fine-grained knowledge classification belongs in Research OS metadata: topics, keywords, cards, ideas, etc.
- Currently all collections default to include; user may later designate specific collections as exclude or citation_only

### Precedence (decided and implemented in code)

```
exclude > include > citation_only > default
```

- Exclude is hard exclusion, always wins
- Include wins over citation_only
- Default applied when no rule matches

### Future

- If user designates a specific collection as `exclude`, entries belonging to it are excluded regardless of other include memberships
- If a collection is `citation_only` but entry also belongs to an include collection, include wins (unless also excluded)

---

## 6. Design-Only / Not Implemented Yet

| Item | Status | Reference |
|------|:---:|------|
| Collection policy apply behavior | ✅ Implemented | `PHASE_1B_PLAN.md` §15 |
| Source creation based on collection policy | :x: Not implemented | — |
| YAML modification based on collection policy | :x: Not implemented | — |
| `sync_config.yaml` all-include rules persistence | ✅ Persisted 2026-05-15 | This file §4 |
| Source lifecycle | ✅ Module created (code ready, trigger pending) | `SOURCE_LIFECYCLE_POLICY_DRAFT.md` |
| MinerU reparse lifecycle | ✅ Framework ready | — |
| Hidden excluded source folder (`.research_os_excluded_sources/`) | ✅ Module created | `SOURCE_LIFECYCLE_POLICY_DRAFT.md` |
| Phase 1B.2d state/cache optimization | ✅ Implemented | `PHASE_1B_PLAN.md` §15 |
| Phase 1B.3 docs/skill workflow update | ✅ Completed | `PHASE_1B_PLAN.md` §15 |
| Phase 1B.5 production enablement (`dry_run_only: false`) | ✅ Completed + applied | `PHASE_1B_PLAN.md` §15 |

---

## 7. Safety Rules

These are **hard prohibitions** — do not violate them unless explicitly instructed by the user after a thorough readiness inspection.

### NEVER (without explicit user instruction)

- Do NOT run `--apply` unless explicitly instructed and readiness inspection passed
- Do NOT call MinerU unless `--with-mineru` is explicitly requested and a fresh dry-run/apply target is understood
- Do NOT create source Markdowns
- Do NOT modify files in `01_Sources/`
- Do NOT modify YAML source frontmatter
- Do NOT modify `.bib` files
- Do NOT move, rename, or delete source files
- Do NOT implement quarantine, deactivation, or revive unless explicitly planned and confirmed
- Do NOT run policy-affected `--apply` without a fresh dry-run report and explicit user confirmation
- Do NOT assume handoff notes are fresher than `sync_config.yaml`; verify the file before action
- Do NOT modify `sync_config.yaml` for collection rules without explicit confirmation
- Do NOT assume `default_for_unclassified: "include"` is active without checking persistent config
- Do NOT paste or commit MinerU tokens; use `.agents/tools/research_os_sync/secrets/mineru_api_token.txt`

### ALWAYS

- Run `git status --short` before and after any operation
- Default to dry-run first, even for code changes
- Stage and commit separately from implementation
- Preserve baseline invariants: `new_sc=0, ci=77, ia=2`
- Keep `classif` (baseline) and `ingest_classif` (policy-adjusted) as separate variables
- Phase 1B.5 current behavior: verify `affect_ingest_eligibility`; policy can affect ingest eligibility in apply mode
- For MinerU, verify token source and use explicit keys: `--parse-existing <key> --with-mineru` or `--confirm-new <key> --with-mineru`

---

## 8. Phase 1B.2c Validation Results

**All tests passed 2026-05-13.** Implementation commit `a03f3b0`.

### Test Summary

| Test | Result |
|------|:---:|
| `enabled=false` baseline regression | ✅ |
| `enabled=true, affect_ingest_eligibility=false` 1B.2b regression | ✅ |
| `enabled=true, affect_ingest_eligibility=true` dry-run preview (all-include) | ✅ |
| Import smoke check | ✅ |
| Apply-path safety inspect | ✅ |
| `py_compile` | ✅ |
| `git diff --check` | ✅ |

### Test 3 All-Include Dry-Run Results

| Metric | Value |
|--------|:---:|
| Policy include | 694 |
| Policy exclude | 0 |
| Policy citation_only | 0 |
| Policy unclassified → include | 617 |
| `existing_sources_excluded_by_collection_policy_review` | 0 |
| `policy_blocked_valid_attachment_entries` | 0 |
| Delta: blocked_by_policy | 0 |
| Delta: added_by_policy | 0 |
| Delta: removed_by_policy | 0 |
| Baseline `new_sc=0, ci=77, ia=2` | ✅ Unchanged |

---

## 8. First Apply Results (2026-05-15)

Executive summary: `--apply` 完成但未产生文件变更（安全的首次应用）：

- Pased git clean check (all state files moved to .gitignore)
- Scan: 1,232 source markdowns
- 0 YAML changed, 0 renames
- 0 new source Markdowns created (new_sc=0)
- MinerU: not called (0 candidates)
- Classification and snapshot saved
- Report: `.agents/tools/research_os_sync/reports/source_sync_report_latest.md`

---

## 9. Recovery Protocol for a New Chat

When a new AI or Claude Code session starts without chat context, follow this **exact sequence**:

### Step 1: Situational Awareness

```bash
git status --short
git log --oneline -10
git tag --list "phase-1b*"
```

### Step 2: Read Core Documents

Read in this order:

1. `.agents/tools/research_os_sync/PROJECT_HANDOFF.md` (this file)
2. `.agents/tools/research_os_sync/README.md`
3. `.claude/skills/research_os_sync/SKILL.md`
4. `.agents/tools/research_os_sync/.gitignore` (state file exclusions)
5. `.agents/tools/research_os_sync/scripts/collection_index_cache.py`
6. `.agents/tools/research_os_sync/scripts/source_lifecycle.py`

### Step 3: Understand Guardrails

- `CLAUDE.md` in vault root triggers the sync skill
- The sync trigger is: "更新一下文库" / "同步一下文献库" / "更新知识库source" / "检查Zotero更新" / "根据bib更新文献库" / "sync sources"
- Default: dry-run first, never auto-apply

### Step 4: First Action

**First action MUST be inspect-only, not implementation.** Do not write code, modify config, or run sync on first contact. Assess current state against this handoff document.

### Step 5: Verify Invariants

Before any code change or sync run, ensure:
- Working tree is clean, except `.deepseek/state/subagents.v1.json` may be ignored as unrelated DeepSeek TUI state
- Baseline metrics from §2 are verified
- No unexpected modified files outside known external tool state
- Current HEAD and tag state are checked against this handoff; older tag notes may be stale

---

## 10. Current Status & Next Steps

### Numbered Bucket Migration — Complete (2026-05-15)

1090 paper source markdowns split across 3 numbered buckets. All invariants verified post-migration.

### Phase 1B.6 — Portable Paths & Collision Guards — CLOSED (2026-05-18)

Phase 1B.6 is complete and verified.

- **Anaconda Python test run:** 26/26 passed.
- **Dry-run invariants** matched handoff expectations (1,311 bib / 1,233 matched / 78 unmatched / 0 new_sc / 76 ci / 2 ia — zero regression).
- **Portable `${ZOTERO_STORAGE_DIR}` source_file** handling is implemented (`source_file_paths.py`). New source Markdowns write portable format. Migration preview shows 1,233 convertible, 0 already portable. No bulk migration performed.
- **Deterministic source note filename collision guards** are implemented (`file_router.py`). Default → `[citation_key]` → `[id]` → `FilenameCollisionError`. Vault-wide conflict detection reports in dry-run.
- **Existing `01_Sources/` files and existing frontmatter** are not migrated or renamed.
- **`source_file` remains excluded from YAML diff noise** (`EXCLUDED_FROM_DIFF` in `yaml_normalizer.py`).

**:warning: Caution:** the working tree still contains ~29 unrelated uncommitted changes. **Do not run `--apply`** until these are committed, stashed, discarded, or explicitly accepted.

### Production Pipeline Ready

To run a full production sync in the future:
1. **First:** resolve working tree (commit, stash, or discard unrelated changes)
2. Verify current `sync_config.yaml`; as of 2026-05-15 it already has `enabled: true`, `affect_ingest_eligibility: true`, `dry_run_only: false`
3. Run dry-run first, review report
4. If clean: `--apply`

### When User Adds New PDFs to Zotero
- After exporting updated .bib: run dry-run → verify new source writes portable `source_file` → review new_source_candidates → confirm → apply + MinerU
- New source Markdown will automatically use portable `${ZOTERO_STORAGE_DIR}` path format.

### Old `source_file` Migration
- **Do NOT bulk-migrate** existing `source_file` values yet. Wait for at least one stable real Zotero-update cycle. Plan migration apply separately after confirmation.

### When `01_papers_0003` Reaches 500
- Edit `sync_config.yaml`: `article: "01_Sources/01_papers_0004"`
- Run dry-run → verify → commit

### Old `01_papers/` Cleanup
- Keep empty `01_papers/` directory for now
- Delete after at least one real-ingest cycle confirms stability

---

## 11. Phase 1B.6 — Portable Source Paths & Filename Collision Guards (2026-05-17)

**Implementation commit:** `1414d9d`

### Feature A: Portable `source_file` Paths

YAML frontmatter `source_file` now uses a portable template format for **newly created** source Markdowns:

```
${ZOTERO_STORAGE_DIR}/<zotero_storage_key>/<pdf_filename>
```

| Aspect | Detail |
|--------|--------|
| New module | `scripts/source_file_paths.py` — pure functions, no config reads |
| `make_portable_from_bibtex_file()` | Raw BibTeX `file` field → portable (for new source creation) |
| `make_portable_from_source_path()` | YAML `source_file` → portable (for migration preview) |
| `resolve_source_file()` | Portable or absolute → real absolute path (for file existence checks) |
| Config | `paths.zotero_storage_dir: "D:/BaiduSyncdisk/zotero/storage"` in `sync_config.yaml` |
| Fallback | If not configured, derives from `path_mappings[0].to` |
| Migration | **NOT automatic.** Dry-run report shows `Source File Migration Preview` section with counts and 10 old→new examples. No bulk modification of existing source Markdowns. |
| YAML diff | `source_file` already in `EXCLUDED_FROM_DIFF` — no noise from format differences |

### Feature B: Filename Collision Guards

Deterministic three-tier fallback for new source Markdown filenames:

1. **Default:** `Author Year - Title.md`
2. **Conflict (different `citation_key`):** `Author Year - Title [citation_key].md`
3. **Still conflicted:** `Author Year - Title [id].md`
4. **Still conflicted:** `FilenameCollisionError` (never random, never `-2`/`-3`)

| Aspect | Detail |
|--------|--------|
| Scope | **Vault-wide** — checks all buckets (`01_papers_0001`, `0002`, `0003`, all other source types) via registry + filesystem rglob |
| Same-key detection | Same stem + same `citation_key` → NOT a conflict (safe re-creation) |
| Detection functions | `detect_basename_conflicts()` — returns `actual_stem_conflicts` + `generated_stem_conflicts` |
| Report | Dry-run report shows `Basename / Wikilink Conflict Detection` section. No automatic rename of existing files. |
| Sanitization | Unsafe filename chars stripped from `[citation_key]` / `[id]` suffixes |

### New Tests

```
tests/
├── __init__.py
├── test_source_file_paths.py   # 16 tests (portable conversion, resolution, edge cases)
└── test_filename_collision.py  # 10 tests (collision fallback, vault-wide detection)
```

Run: `python -m unittest discover .agents/tools/research_os_sync/tests -v` — 26 tests, all pass.

### Dry-Run Invariants Verified (2026-05-17)

| Metric | Value |
|--------|:---:|
| BibTeX entries | 1,311 |
| Matched existing sources | 1,233 |
| New unmatched | 78 |
| `new_source_candidates` | 0 |
| `citation_only` | 76 |
| `invalid_attachment` | 2 |
| Key-changed | 0 |
| Orphaned | 0 |
| YAML changes | 0 |
| Migration preview: convertible | 1,233 |

### Phase 1B.6 Final Verification (2026-05-18)

Phase 1B.6 is complete and verified.

- **Anaconda Python test run:** 26/26 passed (`d:/anaconda3/python.exe -m unittest discover .agents/tools/research_os_sync/tests -v`).
- **Dry-run invariants** matched handoff expectations (1,311 bib / 1,233 matched / 78 unmatched / 0 new_sc / 76 ci / 2 ia — zero regression).
- **Portable `${ZOTERO_STORAGE_DIR}` source_file** handling is implemented (`scripts/source_file_paths.py`).
- **Deterministic source note filename collision guards** are implemented (`scripts/file_router.py`).
- **Existing `01_Sources/` files and existing frontmatter** are not migrated or renamed by any feature logic.
- **`source_file` remains excluded from YAML diff noise** (`EXCLUDED_FROM_DIFF` in `yaml_normalizer.py`).

**:warning: Caution:** the working tree still contains ~29 unrelated uncommitted changes (21 in `01_Sources/01_papers_0001/`, plus plugins and config files). Do not run `--apply` until these are committed, stashed, discarded, or explicitly accepted.

### Next Step

**Do NOT bulk-migrate existing `source_file` values yet.** Let the current version run through at least one stable real Zotero-update dry-run cycle. Plan migration apply separately after confirmation.

---

*Handoff file created 2026-05-13. Updated 2026-05-15 after Phase 1B complete + first apply. Refreshed 2026-05-15 after numbered bucket migration (commit `e3a556c`). Updated 2026-05-17 after portable paths + collision guards (commit `1414d9d`). Updated 2026-05-18 — Phase 1B.6 closure verification (commit `a8190e4`).*
