# Agent-Neutral Workspace

This directory is the shared workspace for all agents working in this vault.

## Rule

Create shared agent functionality, memory, state, and handoff material under `.agents/`.
Agent-specific directories are adapters only.

## Layout

- `skills/` — reusable skills and workflows. Each skill should live at `skills/<name>/SKILL.md`.
- `tools/` — executable tools, scripts, tests, configs, and implementation docs.
- `memory/` — durable cross-agent memory, decisions, conventions, and handoff notes.
- `state/` — shared non-secret state that is safe to keep in the repository.

## Agent-Specific Directories

Directories such as `.claude/`, `.codex/`, `.deepseek/`, and `.claudian/` may contain
small launchers, compatibility shims, or local settings. They must point back to `.agents/`
for canonical skills, tools, and memory.

## Secrets

Do not store secrets here unless the exact path is gitignored. Prefer environment variables
for tokens. Tool-specific secret paths must be documented in that tool's README.
