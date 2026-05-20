# Research Vault Framework

**A layered, agent-native framework for turning academic papers into structured, traceable research knowledge.**

This is not a note-taking tool. It is a **knowledge engineering pipeline** — from raw literature to atomic evidence claims, structured data records, and ultimately to manuscript-ready synthesis — all powered by AI agents that follow explicit schemas, rules, and traceability contracts.

---

## Architecture

```
01_Sources/        Raw literature notes (read-only body, sync-managed metadata)
     ↓
02_Paper_Notes/    Structured paper summaries (one per source)
     ↓
03_Evidence_Claims/  Atomic evidence items (one claim per file, traceable to source)
     ↓
04_Concepts_Methods/  Domain concepts, methods, models, indicators, instruments
     ↓
05_Data_Records/   Structured experimental/observational records
     ↓
06_Topic_Reviews/  Synthesis workbenches
     ↓
07_Research_Questions/  Gaps, hypotheses, research ideas
08_Manuscripts/    Formal writing drafts
```

Every artifact in every layer must be traceable back to its source. No knowledge is orphaned.

---

## Key Features

| Feature | Description |
|---|---|
| **Source sync** | Automated bib-to-markdown pipeline with incremental diff, YAML-level change tracking, and selective apply |
| **AI extraction** | Agent reads a source → produces a structured paper note → extracts claims and data records — all governed by explicit schema contracts |
| **No-fabrication guarantee** | Strict rules against inventing data, page numbers, or conclusions. Uncertainty markers (`needs_check`, `unknown`) are required when values are not directly stated |
| **Write permission model** | Each layer has explicit write rules. Source body is read-only. Human YAML fields are never auto-overwritten. System rules require user request |
| **Batch safety** | Default dry-run on all operations. Batch changes require declaring target scope and expected file count before execution |
| **Multi-agent workspace** | `.agents/` is the canonical shared workspace for all AI agents — skills, tools, prompts, workflows, memory, and state live here, not in agent-specific directories |

---

## Getting Started

### Prerequisites

- [Obsidian](https://obsidian.md/) (recommended for browsing the vault)
- Python 3.10+ (for the sync tool)
- A reference manager exporting BibTeX (e.g., Zotero)
- An AI coding agent that can follow `AGENTS.md` and `.agents/agent_entry.md`

### Quick Start

1. **Clone or copy** this framework into your research workspace
2. **Replace example taxonomies** in `00_System/taxonomies/` with your domain's categories
3. **Configure source sync**: edit `.agents/tools/research_os_sync/sync_config.yaml` to point to your BibTeX export
4. **Sync your library**: run the sync tool (dry-run first) to import your sources into `01_Sources/`
5. **Extract knowledge**: use the paper note extraction workflow to create structured notes from your sources

See `.agents/workflows/new_source_ingestion.md` for a detailed walkthrough.

---

## Project Status

This framework is in **early pilot** phase. Schemas, taxonomies, templates, and rules are actively evolving as the pipeline is tested on real literature.

---

## License

[MIT](LICENSE)

