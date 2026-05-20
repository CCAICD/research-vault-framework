# Write Permission Rules

## Default Write Permissions

Agents may create or modify files in:

- `.agents/`
- `02_Paper_Notes/`
- `03_Evidence_Claims/`
- `04_Concepts_Methods/`
- `05_Data_Records/`
- `06_Topic_Reviews/`
- `07_Research_Questions_Ideas/`
- `90_Indexes_Dashboards/`

Agents may modify `08_Manuscripts/` only when the user explicitly asks for writing or editing manuscripts.

Agents may modify `00_System/` only when the user explicitly asks to change system rules, schemas, templates, taxonomies, extraction specs, writing specs, or validation rules.

During the early pilot phase, `00_System/` is intentionally evolving. When agents modify it, they should record meaningful changes in `00_System/CHANGELOG.md`.

Agents must not modify `01_Sources/` body text by default.

## Deletion Rules

Agents must not delete source notes, manuscript drafts, or human-written notes unless the user explicitly requests deletion.

For generated notes, prefer moving to `99_Archive/` over deletion.

## Secrets

Do not write secrets into tracked files.

Use environment variables or explicitly gitignored secret paths.
