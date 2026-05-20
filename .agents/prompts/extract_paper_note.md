# Extract Paper Note Prompt

Create a paper note from one source note.

Required inputs:

- Source note from `01_Sources/`
- `00_System/schemas/paper_note.schema.yaml`
- `00_System/templates/paper_note_template.md`
- `00_System/extraction_specs/paper_note_extraction_spec.md`

Output:

- One Markdown file under `02_Paper_Notes/`

Rules:

- Do not modify the source note.
- Use `needs_check` for uncertain fields.
- Do not invent data, page numbers, or experimental conditions.
- Preserve traceability through `citation_key`, `source_id`, and `source_link`.

