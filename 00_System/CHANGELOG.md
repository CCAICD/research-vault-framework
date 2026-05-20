# 00_System Changelog

Record meaningful changes to schemas, taxonomies, templates, extraction specs, writing specs, and rules.

| Date | Changed Files | Reason | Impact Scope | Pilot Feedback |
|---|---|---|---|---|
| 2026-05-18 | Initial `00_System/` scaffold | Establish draft rule layer for the rebuilt knowledge base | Rules, schemas, taxonomies, templates, extraction specs | No |
| 2026-05-18 | `README.md`, `vault_manifest.yaml`, `CHANGELOG.md` | Mark `00_System/` as draft/evolving during early pilot | System governance | Yes |
| 2026-05-18 | `schemas/paper_note.schema.yaml` | Remove `note_id` — redundant with `source_id` (1:1 mapping); `id` is stable and derivative of `citation_key` | Paper note schema, `02_Paper_Notes/` generation | Yes (P01) |
| 2026-05-18 | `schemas/paper_note.schema.yaml`, `templates/paper_note_template.md`, `taxonomies/topics.yaml`, `taxonomies/materials.yaml`, `taxonomies/methodologies.yaml` (new) | Remove `signal_types` field; add `研究方法` and `分析的参数` fields; narrow topics to `AE` + `信号特征`; rename `coal` → `冲击倾向性煤`; rename `acoustic_emission` → `AE`; create `methodologies.yaml` with initial values; add taxonomy ref for `methods` | Paper note schema, template, taxonomies | Yes (P01) |

