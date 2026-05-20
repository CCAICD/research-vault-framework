# 00_System

`00_System/` is the rule layer for this research vault.

It defines how the knowledge base is structured, what fields are allowed, what agents may edit, and how uncertain or extracted knowledge must be represented.

## Status

`00_System/` is currently in `draft / evolving` status.

During the early pilot phase, schemas, taxonomies, templates, extraction specs, and rules are expected to change as the workflow is tested on real sources.

Agents may modify `00_System/` only when the user explicitly asks for system-rule, schema, taxonomy, template, or workflow refinement.

Every meaningful change to `00_System/` should be recorded in `00_System/CHANGELOG.md` with:

- Date
- Changed files
- Reason
- Impact scope
- Whether the change came from pilot feedback

## Layer Model

- `01_Sources/` — original source layer. Body text is read-only. Zotero/BibTeX-owned YAML fields may be updated only by the sync tool.
- `02_Paper_Notes/` — one paper note per source item.
- `03_Evidence_Claims/` — atomic claims, findings, contradictions, and evidence items.
- `04_Concepts_Methods/` — concepts, methods, indicators, models, instruments.
- `05_Data_Records/` — structured experimental and observational data records.
- `06_Topic_Reviews/` — topic review workbenches.
- `07_Research_Questions_Ideas/` — research gaps, questions, hypotheses, and ideas.
- `08_Manuscripts/` — formal writing drafts.
- `90_Indexes_Dashboards/` — indexes, dashboards, Dataview/Bases pages.

## Agent Rules

All agents must read:

1. `AGENTS.md`
2. `.agents/README.md`
3. `00_System/rules/global_rules.md`
4. `00_System/rules/write_permission_rules.md`
5. The relevant schema/template before creating or modifying notes.

Canonical agent functionality lives under `.agents/`, not under agent-specific folders.
