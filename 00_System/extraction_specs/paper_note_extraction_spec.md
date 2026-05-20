# Paper Note Extraction Spec

Use this spec when creating notes in `02_Paper_Notes/`.

## Inputs

- One source note from `01_Sources/`
- `00_System/schemas/paper_note.schema.yaml`
- `00_System/templates/paper_note_template.md`

## Output

Create one paper note in `02_Paper_Notes/`.

## Rules

- Do not modify the source note.
- Keep uncertain fields as `needs_check`.
- Do not invent source location details.
- Preserve terminology from the source where possible.
- Extract reusable data candidates, but create formal data records separately.

