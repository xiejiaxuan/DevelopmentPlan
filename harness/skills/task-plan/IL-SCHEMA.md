# task-plan IL Schema

This file describes the current IL contract only. Historical `cleanup`,
`insights`, and `synthesize` agent steps are deprecated.

## Current Flow

The task-plan flow has three layers:

- Input layer: scripts parse source documents into structured IR.
- IL layer: one sub-agent reads `il-input.json` and writes `requirement.facts.json`.
- Output layer: the main session writes `synthesized.json` and runs `materialize`.

Only `extract_requirement_facts` uses a sub-agent. `extract`, `check-il`,
`write-json`, and `materialize` are script-only main-session steps.

## IL Input

The IL sub-agent reads only `il-input.json`.

Allowed top-level fields:

- `schema_version`: `task-plan.il-input.v1`
- `source_summary`
- `structured_requirement`
- `template_catalog`
- `facts_schema`
- `project_profile`
- `rules`

Forbidden input content:

- `raw_requirement`
- `structured_requirement.raw_text`
- original docx/xmind/cloud document content
- `agent-context.json` long text
- `requirement.ir.json` with raw text

`structured_requirement` may contain outline nodes, atomic requirements,
sections, document info items, stage candidates, variable candidates, entities,
glossary, and open questions. These are structured evidence for facts
extraction.

## IL Output

The IL sub-agent writes exactly one formal output file:

- `requirement.facts.json`

## `requirement.facts.json`

Schema version: `task-plan.il.facts.v1`

Required top-level fields:

- `source_summary`
- `fact_index`
- `selected_templates`
- `open_reference_gaps`

Forbidden top-level fields:

- `cleanup`
- `noise_removed`
- `clean_sections`
- `normalized_requirements`
- `insights`
- `diagnostics`
- `il_timing`

## `fact_index`

`fact_index` contains only facts that affect delivery scope, risk, ownership, or
verification.

Supported fields:

- `requirements`
- `states`
- `variables`
- `redpoints`
- `legacy_touchpoints`
- `ui_units`
- `feature_units`
- `protocols`
- `configs`

Do not generate exhaustive state machines, variable lifecycle tables, protocol
tables, or config tables unless the source requires them for delivery review.

## `selected_templates`

`selected_templates` is the only dynamic planning template list consumed by
Step2.

Each item should include:

- `template_id`
- `template_type`
- `name`
- `goal`
- `summary`
- `scope_refs`
- relevant refs such as `ui_refs`, `state_refs`, `variable_refs`,
  `legacy_refs`, `protocol_refs`, `config_refs`
- `required_file_roles`
- `file_name_hints`
- `risks`
- `questions`
- `acceptance_hints`

Allowed template types:

- `ui_flow`
- `state_logic`
- `protocol`
- `config`
- `legacy_touchpoint`
- `verification`
- `mixed`

## Marker Policy

IL JSON must not contain display inference markers:

- `[AI推测]`
- `AI推测`
- `AI猜测`
- `pending-review:`

`pending-review` is allowed only as a machine-readable status value, such as
`change_status: pending-review` in later synthesized output.

The final HTML/Markdown output layer is responsible for adding `[AI推测]` to
displayed inferred gaps.

## Encoding Policy

All JSON must be UTF-8 without BOM.

Use `task-plan write-json` or Python UTF-8 writers. Do not use PowerShell
`Set-Content` or `Out-File` to write JSON artifacts.
