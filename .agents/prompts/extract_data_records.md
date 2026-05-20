# Extract Data Records Prompt

Extract structured experimental or observational records.

Required inputs:

- Source note or paper note
- `00_System/schemas/data_record.schema.yaml`
- `00_System/templates/data_record_template.md`
- `00_System/extraction_specs/data_record_extraction_spec.md`

Output:

- Data record files under `05_Data_Records/`

Rules:

- Preserve units and conditions.
- Do not invent missing values.
- Use `unknown` when a field is absent.
- Use `needs_check` when verification is required.

