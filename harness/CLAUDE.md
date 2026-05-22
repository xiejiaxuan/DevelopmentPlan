# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Overview

ny-harness is a lightweight enterprise development harness that wires requirements, tasks, execution, and review into a tracked workflow. It is a **meta-development tool** — it coordinates sub-agents to analyze requirements and execute code changes in target projects, rather than being the target project itself.

## Install & Test

```bash
pip install -e .
```

```bash
# Run all tests
pytest

# Run a single skill's tests
pytest skills/task-manager/tests/
pytest skills/task-executor/tests/test_executor.py -q
pytest skills/requirement-map/tests/test_requirement_map.py -q

# Run with explicit python -m (avoids path issues on Windows)
python -m pytest skills/task-manager/tests/test_task_manager.py -q
```

## Core Architecture

Three active skills form the main pipeline:

```
requirement-map          task-manager              task-executor
(requirement analysis) → (state & permissions) → (sub-agent execution)
```

- **requirement-map** — Heuristic requirement analysis for documents (DOCX, XMind, text). Produces coarse-grained blocks with source excerpts, then per-block fine-grained analysis with HTML review reports. Agent-authored blocks (not script-sliced). Output to `output/<case>/`.
- **task-manager** — Persistent task/subtask state machine backed by SQLite (`~/.ny-harness/data/tasks.db`). Manages phases, permissions, groups, and history. Every task starts with a `requirement-review` gate and ends with a `delivery-test` gate. Code writing is only allowed in approved `code-develop` subtasks.
- **task-executor** — Receives approved work packages and delegates to sub-agents. Default mode is `package-develop-then-review`: one developer sub-agent processes all work items sequentially, then an independent checker sub-agent reviews everything. task-executor never directly creates or modifies task-manager subtasks.

## Supporting Skills

- **use-harness** — Auto-routing entry point. When a user describes development/repair/analysis work, this determines which skill to invoke. New requirement analysis defaults to `requirement-map`.
- **test-lua** — Headless Lua testing for Unity XLua projects via Python `lupa`. Validates require paths, syntax, and CS.* API calls against generated C# metadata without starting Unity.
- **test-unity** — Unity flow testing via MCP for Unity. YAML-driven step sequences for full player-path verification (login, scenes, UI interaction).
- **test-plan** — Generates structured test plans (unit + flow cases) with coverage mapping and quality gates. Consumed by `planning-pipeline`.
- **search-bug** — Root cause analysis from logs, stack traces, or bug descriptions. Evidence-based elimination rather than guess-patching.
- **planning-pipeline** — Merges task-plan designs with test-plan cases into delivery plans, then writes to task-manager. (Legacy integration path; new flow uses requirement-map's candidate subtask confirmation directly.)
- **task-plan** — Legacy requirement-to-plan pipeline (IL extraction → synthesize → HTML). Retained for compatibility; not the default for new analysis.
- **feature-plan** — **Archived/deprecated**. Token consumption and scheduling overhead proved unsustainable for full-document analysis. Code kept for historical reference.

## Key Design Rules

### Encoding Safety
- All JSON/Markdown/HTML must be UTF-8 no BOM.
- Never pipe Chinese text through PowerShell. Write to a UTF-8 file first, then have Python read it.
- Use `task-plan write-json` for normative JSON writes; avoid `Set-Content` / `Out-File` for JSON output.

### Permission System
Subtasks have typed permissions (defined in `tools/task_state.py`):
- `requirement-review` / `requirement-detail` / `delivery-test`: read-only for code, docs-write only
- `code-develop`: full code/test/config write
- `testing`: test-write only, no code changes

### Ticket Format
Tickets use `#NNNNN` format (e.g., `#31760`). Parent-child tickets use `#31593#31760` — stored as the last child number.

### Subtask Naming
Subtasks describe stable capability, not implementation gaps:
- Good: `社交入口与结婚页签`, `婚前主界面状态展示`
- Avoid: `修复 XXX`, `补齐 XXX`, `完善当前实现`

### Output Conventions
- requirement-map output goes to `output/<case>/` at repo root.
- task-plan output goes to `skills/task-plan/output/<case>/`.
- Never write requirement analysis artifacts into the target project's directory.

## Common CLI Patterns

```bash
# task-manager
python skills/task-manager/src/cli.py resolve-development-task "<objective>" --project <name> --ticket "#NNNNN"
python skills/task-manager/src/cli.py get <task_id>
python skills/task-manager/src/cli.py outline <task_id>
python skills/task-manager/src/cli.py search "#NNNNN"

# requirement-map
python skills/requirement-map/src/requirement_map/cli.py prepare-source --objective-file input/objective.txt --document-path path/to/doc.docx --output-dir output/<case>
python skills/requirement-map/src/requirement_map/cli.py materialize --source-index output/<case>/source.index.json --blocks-json output/<case>/agent-blocks.json --output-dir output/<case>
python skills/requirement-map/src/requirement_map/cli.py validate output/<case>

# task-plan (legacy)
python skills/task-plan/src/cli.py extract --objective-file ... --document-path ... --source-type document --output output/<case>/agent-context.json
python skills/task-plan/src/cli.py check-il output/<case>/agent-context.json output/<case>/il-input.json
python skills/task-plan/src/cli.py materialize --facts-json ... --synthesized-json ... --output-dir output/<case>
```

## Module Layout

Each skill is a self-contained package under `skills/<name>/`:
- `SKILL.md` — The skill definition loaded by the harness (YAML frontmatter + markdown instructions)
- `src/` — Python implementation
- `tests/` — pytest tests
- `references/` — Sub-agent prompt templates and data contracts (for executor, feature-plan)

Shared libraries live in `tools/`:
- `task_state.py` — Task/SubTask data models, status enums, permission presets, ticket validation
- `sqlite_client.py` — SQLite wrapper
- `config.py` — Configuration (data/log directories)
- `task_logger.py` — Structured logging
