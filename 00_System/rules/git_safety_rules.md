# Git Safety Rules

Before large changes, inspect `git status`.

Do not revert or overwrite changes made by another user or agent unless the user explicitly requests it.

For large generated batches, commit or checkpoint after each validated phase:

1. System rules and schemas
2. Templates and taxonomies
3. Pilot paper notes
4. Pilot claims
5. Pilot data records

Never commit secrets, temporary caches, or large generated runtime artifacts.

