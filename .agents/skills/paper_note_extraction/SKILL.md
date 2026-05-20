---
name: paper_note_extraction
description: >-
  Create source-traceable paper notes from 01_Sources into 02_Paper_Notes using
  the current 00_System schema, template, taxonomy, and extraction spec. Use
  during the pilot phase to test and refine the paper-note layer.
---

# Paper Note Extraction

## Purpose

Create one paper note from one source note without modifying the source.

Input layer:

`01_Sources/`

Output layer:

`02_Paper_Notes/`

## Required Reading

Before extracting:

1. `00_System/rules/global_rules.md`
2. `00_System/rules/source_layer_rules.md`
3. `00_System/rules/write_permission_rules.md`
4. `00_System/rules/uncertainty_rules.md`
5. `00_System/schemas/paper_note.schema.yaml`
6. `00_System/templates/paper_note_template.md`
7. `00_System/extraction_specs/paper_note_extraction_spec.md`
8. `00_System/pilot_sources.md`

## Rules

- Do not modify `01_Sources/` body text.
- Do not overwrite source YAML fields.
- Do not invent data, page numbers, experimental conditions, or claims.
- Use `needs_check` for uncertain source locations or questionable extraction.
- Use `unknown` when the source does not provide a value.
- Preserve traceability with `source_id`, `citation_key`, and `source_link`.
- Set `note_status: ai_generated` unless a human has reviewed the note.
- During pilot, create only the requested notes. Do not batch the full library.

## Output Location

Mirror the source category where practical:

```text
02_Paper_Notes/
├── 01_papers_0001/
├── 01_papers_0002/
├── 01_papers_0003/
├── 02_theses/
├── 03_books/
└── ...
```

If the target folder does not exist, create it.

## Filename

Use the source note basename when possible:

```text
<source note basename>.md
```

If a filename collision occurs, append the citation key:

```text
<source note basename> [<citation_key>].md
```

## Workflow

1. Read the selected source note.
2. Extract source identifiers from YAML: `id`, `citation_key`, `title`, `year`, `source_type`.
3. Determine output folder under `02_Paper_Notes/`.
4. Create a note using `00_System/templates/paper_note_template.md`.
5. Fill only source-supported sections.
6. Mark uncertain fields with `needs_check`, `unknown`, or `not_applicable`.
7. Add links back to the source note.
8. Report what was created and what still needs human review.

## Pilot Feedback

After creating pilot notes, check whether any of these need changes:

- `00_System/schemas/paper_note.schema.yaml`
- `00_System/templates/paper_note_template.md`
- `00_System/taxonomies/*.yaml`
- `00_System/extraction_specs/paper_note_extraction_spec.md`

If the user asks to update `00_System/`, record meaningful changes in `00_System/CHANGELOG.md`.

