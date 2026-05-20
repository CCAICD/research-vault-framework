# Uncertainty Rules

The knowledge base should distinguish evidence from interpretation.

## Required Markers

Use these values consistently:

- `confirmed` — directly supported by the source.
- `inferred` — inferred from source context; explanation required.
- `needs_check` — uncertain and requires verification.
- `unknown` — not available in the source.
- `not_applicable` — not relevant to the record.

## Data Extraction

When extracting experimental data:

- Preserve original units when available.
- If a value is estimated from a figure, mark `extraction_method: estimated_from_figure`.
- If a value is not explicitly stated, do not invent it.
- If multiple values are reported, preserve the condition that each value belongs to.

## Writing

When writing summaries or reviews:

- Do not present inferred relationships as source conclusions.
- Mark contradictions and unresolved disagreements explicitly.
- Keep speculative research ideas separate from evidence claims.

