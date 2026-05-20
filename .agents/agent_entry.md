# Agent Entry

This is the shared entrypoint for all agents working in this vault.

## Required Reading

Before making changes, read:

1. `AGENTS.md`
2. `.agents/README.md`
3. `00_System/README.md`
4. `00_System/rules/global_rules.md`
5. `00_System/rules/source_layer_rules.md`
6. `00_System/rules/write_permission_rules.md`
7. `00_System/rules/uncertainty_rules.md`

For a specific task, also read the relevant schema, template, extraction spec, prompt, or workflow.

## Canonical Locations

- Skills: `.agents/skills/`
- Tools and scripts: `.agents/tools/`
- Prompts: `.agents/prompts/`
- Workflows: `.agents/workflows/`
- Cross-agent memory: `.agents/memory/`
- Shared non-secret state: `.agents/state/`
- System rules: `00_System/`

Agent-specific folders such as `.claude/`, `.codex/`, `.deepseek/`, and `.claudian/` are adapters only.

## Source Layer

`01_Sources/` body text is read-only.

Only the `research_os_sync` tool may update Zotero/BibTeX-owned YAML fields. AI-generated summaries, claims, data records, and writing material must be written to downstream layers.

## Sync Sources

When the user asks to sync sources, use:

`.agents/skills/research_os_sync/SKILL.md`

The latest sync report is:

`.agents/tools/research_os_sync/reports/source_sync_report_latest.md`

## Paper Note Extraction

For pilot paper-note creation, use:

`.agents/skills/paper_note_extraction/SKILL.md`

Start with:

`.agents/workflows/first_three_paper_notes.md`
