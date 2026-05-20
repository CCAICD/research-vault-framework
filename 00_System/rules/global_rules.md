# Global Rules

These rules apply to every agent and every workflow in this vault.

## Traceability

- Every claim, data record, summary, and writing fragment must be traceable to one or more source notes in `01_Sources/`.
- Use `citation_key`, `source_id`, and a wikilink whenever possible.
- If exact page, figure, table, or section location is unknown, write `needs_check` instead of inventing it.

## No Fabrication

Agents must not fabricate:

- Data values
- Units
- Page numbers
- DOI
- Experimental conditions
- Conclusions not supported by the source
- Taxonomy labels not present in `00_System/taxonomies/`

## Uncertainty

Use explicit uncertainty markers:

- `unknown` — the source does not provide the value.
- `needs_check` — the value may exist but requires human or source verification.
- `not_applicable` — the field does not apply to the record.

## Batch Changes

Before batch changes, state:

- Target directories
- Expected file count
- Fields or content to be changed
- Whether files will be created, modified, moved, or deleted

After batch changes, report:

- Files created
- Files modified
- Files skipped
- Validation results

