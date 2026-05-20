# Research Vault

01_Sources/ (papers, theses, books...) | .agents/ (agent skills, tools, memory, state)

## Agent-Neutral Workspace

`.agents/` is the canonical shared workspace for all coding/research agents in this vault.

Put agent-created shared assets here:

- `.agents/skills/` — reusable agent skills and workflows
- `.agents/tools/` — executable tools, scripts, tests, configs, and runtime docs
- `.agents/memory/` — durable cross-agent memory, decisions, conventions, and handoff notes
- `.agents/state/` — shared non-secret agent state that is safe to keep in the repo

Agent-specific directories such as `.claude/`, `.codex/`, `.deepseek/`, and `.claudian/`
are adapters only. Do not create the canonical version of a skill, tool, workflow, or
memory there. If an agent needs a private entrypoint, it should point back to `.agents/`.

Do not store secrets in `.agents/` unless the target path is explicitly gitignored.

## Required Reading

Before changing the vault, agents must read:

1. `.agents/agent_entry.md`
2. `00_System/README.md`
3. `00_System/rules/global_rules.md`
4. `00_System/rules/source_layer_rules.md`
5. `00_System/rules/write_permission_rules.md`
6. `00_System/rules/uncertainty_rules.md`

## Agent-Neutral Skill Registry

Canonical local skills live in `.agents/skills/`.

If an agent cannot auto-load repository-local skills, it must manually read the matching
`.agents/skills/<skill_name>/SKILL.md` file and follow it as the source of truth.

## Sync Trigger

When user says: "更新一下文库" / "同步一下文献库" / "更新知识库source" / "检查Zotero更新" / "根据bib更新文献库" / "sync sources"

→ **Trigger `research_os_sync` skill**.

Fallback if the skill is not auto-loaded: read `.agents/skills/research_os_sync/SKILL.md`.

Default: dry-run first, wait for confirmation, never auto-apply.
# Research Vault

01_Sources/ (papers, theses, books...) | .agents/ (agent skills, tools, memory, state)

## Agent-Neutral Workspace

`.agents/` is the canonical shared workspace for all coding/research agents in this vault.

Put agent-created shared assets here:

- `.agents/skills/` — reusable agent skills and workflows
- `.agents/tools/` — executable tools, scripts, tests, configs, and runtime docs
- `.agents/memory/` — durable cross-agent memory, decisions, conventions, and handoff notes
- `.agents/state/` — shared non-secret agent state that is safe to keep in the repo

Agent-specific directories such as `.claude/`, `.codex/`, `.deepseek/`, and `.claudian/`
are adapters only. Do not create the canonical version of a skill, tool, workflow, or
memory there. If an agent needs a private entrypoint, it should point back to `.agents/`.

Do not store secrets in `.agents/` unless the target path is explicitly gitignored.

## Required Reading

Before changing the vault, agents must read:

1. `.agents/agent_entry.md`
2. `00_System/README.md`
3. `00_System/rules/global_rules.md`
4. `00_System/rules/source_layer_rules.md`
5. `00_System/rules/write_permission_rules.md`
6. `00_System/rules/uncertainty_rules.md`

## Agent-Neutral Skill Registry

Canonical local skills live in `.agents/skills/`.

If an agent cannot auto-load repository-local skills, it must manually read the matching
`.agents/skills/<skill_name>/SKILL.md` file and follow it as the source of truth.

## Sync Trigger

When user requests to sync sources from a reference manager (Zotero, etc.):

→ **Trigger `research_os_sync` skill**.

Fallback if the skill is not auto-loaded: read `.agents/skills/research_os_sync/SKILL.md`.

Default: dry-run first, wait for confirmation, never auto-apply.
