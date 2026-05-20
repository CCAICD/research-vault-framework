# Extract Claims Prompt

Extract atomic evidence claims from a source note or paper note.

Required inputs:

- Source note or paper note
- `00_System/schemas/claim.schema.yaml`
- `00_System/templates/claim_template.md`
- `00_System/extraction_specs/claim_extraction_spec.md`

Output:

- Claim files under `03_Evidence_Claims/`

Rules:

- One file per atomic claim.
- Keep claims source-backed and traceable.
- Do not merge unrelated findings.
- Use `needs_check` for missing source location.

