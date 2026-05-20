# Source Layer Rules

`01_Sources/` is the original source layer.

## Read-Only Body

Agents must not edit the Markdown body of source notes in `01_Sources/`.

Allowed exceptions:

- The user explicitly asks for a manual repair to a specific source file.
- The `research_os_sync` tool performs a confirmed source creation or confirmed MinerU parse operation.

## YAML Ownership

Zotero/BibTeX-owned YAML fields may be updated only by the sync tool:

`title authors year date language source_type keywords venue publisher institution degree doi url abstract bibliography`

Human-maintained YAML fields must never be overwritten automatically:

`topics paper_type discipline methodology importance reading_status relevance sync_lock`

## Generated Knowledge

AI-generated summaries, claims, interpretations, data records, and writing material must not be written into `01_Sources/`.

Write them into:

- `02_Paper_Notes/`
- `03_Evidence_Claims/`
- `04_Concepts_Methods/`
- `05_Data_Records/`
- `06_Topic_Reviews/`
- `07_Research_Questions_Ideas/`
- `08_Manuscripts/`

