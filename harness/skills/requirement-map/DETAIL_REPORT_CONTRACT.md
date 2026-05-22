# requirement-map Detail Report Contract

This file defines the required output shape for single-block fine-grained analysis.

## Purpose

Detail analysis is for user review of a requirement block's implementation flow. It is not primarily a task-manager export. The agent should help the user understand how the requirement should be implemented, what the current project already has, what remains missing, and what needs confirmation.

Fine-grained analysis may discover that the original coarse block is too broad. In that case, keep the original `block_id` stable and declare extra derived blocks. Derived blocks are merged back into the overview so the homepage remains the navigation source of truth.

User-facing reports should identify blocks by a readable responsibility label, not by `block_id` alone. Render block names as `功能块-<title>` in HTML/Markdown and conversation summaries. Keep `block_id` stable for JSON, filenames, metadata, and technical cross references; when shown to users, present it only as secondary text such as `内部编号：block-001`.

## Required Analysis Order

For each functional subsection in the block, write in this order:

1. Target implementation approach
2. Current project progress
3. Gap checks
4. Suggested actions

The most important rule is that target implementation approach comes first. Do not start by summarizing existing code. Existing code is evidence for progress after the target approach is clear.

## Evidence Rules

- Requirement evidence must come from the target block file, especially its preserved source excerpt.
- Implementation evidence must come from real project code, config, protocol, prefab, asset, or resource files.
- Do not use previous analysis exports, scratch reports, generated review pages, or historical task plans as implementation evidence.
- If real project code is unavailable, stop with a clear missing-source report instead of inventing an implementation status.
- Treat rough impact files from overview as candidate hints only. Confirm file impact during detail analysis.

## User-Facing Report Shape

The HTML/Markdown report should contain:

- Conclusion
- Code evidence scope
- Requirement implementation and progress check
- Suggested execution order
- Open questions

Each functional subsection should display:

- Target implementation approach: requirement-driven target flow and responsibilities.
- Current project progress: real code paths and behavior already found.
- Gap checks: missing behavior, mismatches, risks, edge cases, protocol/config/resource uncertainties.
- Suggested actions: what to implement, verify, or confirm next.

## JSON Shape

When writing structured detail JSON, prefer this shape:

```json
{
  "schema_version": "requirement-map.block-detail.v1",
  "block_id": "block-002",
  "title": "Code skeleton and state transitions",
  "confirmed_responsibility": "Responsibility",
  "source_refs": ["P0001", "P0002"],
  "analysis_contract": {
    "format": "target_then_progress_gap_actions",
    "task_manager_write": "forbidden_until_user_confirms",
    "implementation_evidence": "real_project_code_only"
  },
  "analysis_sections": [
    {
      "title": "Functional subsection",
      "status": "partial|covered|missing|blocked|unknown",
      "source_refs": ["P0001-P0008"],
      "target_implementation": [],
      "current_progress": [],
      "gap_checks": [],
      "suggested_actions": [],
      "evidence_files": []
    }
  ],
  "derived_blocks": [
    {
      "block_id": "block-007-animation",
      "sort_id": "07.1",
      "display_order": 70.1,
      "title": "Wedding ceremony animation",
      "category": "flow",
      "responsibility": "A derived block split from block-007 during detail analysis.",
      "source_refs": ["P0100-P0120"],
      "impact_files": {"likely": [], "possible": [], "unknown_roles": []},
      "derive_reason": "The detail pass found an independently reviewable implementation flow."
    }
  ],
  "block_updates": [
    {
      "block_id": "block-001",
      "title": "Updated existing block title",
      "responsibility": "Updated responsibility after user feedback.",
      "source_refs": ["P0001-P0020"],
      "coarse_design": {"main_flow": [], "key_states": [], "data_dependencies": [], "implementation_notes": []},
      "source_summary": []
    }
  ],
  "execution_order": [],
  "open_questions": [
    {
      "type": "requirement-ambiguity|data-contract|flow-transition|scope-decision|resource-risk",
      "question": "What needs user confirmation?",
      "impact": "What implementation path, data structure, or task scope changes with this answer.",
      "recommendation": "The recommended default answer if the user skips or gives no answer.",
      "options": ["Optional alternative A", "Optional alternative B"],
      "related_sections": ["Section title"],
      "source_refs": ["P0001-P0008"]
    }
  ]
}
```

Keep `task_manager_patch` absent or advisory-only during user review. Only export to task-manager after explicit user confirmation.

## Confirmation Question Rules

After producing the initial fine-grained detail report, inspect `open_questions`.

- Use `open_questions` for issues that need user direction before task export: unclear requirements, ambiguous requirement text, key data structures, protocol ownership, full flow transitions, scope boundaries, resource/UI uncertainty, and product decisions.
- Each question should include an `impact` explaining what changes in implementation if the answer changes.
- Each question must include a `recommendation`. This is the default path if the user skips the question or does not answer it.
- After generating the first detail page, if `open_questions` is non-empty, first show the user the ordered list, then ask questions one by one in conversation.
- Ask only one confirmation question at a time unless the user asks for a batch.
- When asking, include the recommendation and say that skipping uses the recommendation.
- After each answer, update the detail report and immediately ask the next unanswered question. Do not stop after the first question unless the user explicitly pauses.
- If the host/session supports Plan mode and `request_user_input`, prefer using it for each confirmation question with choices for the recommended answer, skip/default, and a free-form custom answer.
- A skill cannot switch the host into Plan mode by itself. If Plan mode or `request_user_input` is unavailable, continue with text prompts that present the same choices.
- After the user answers or skips, update the detail report with the confirmed decision before exporting task-manager subtasks.
- Do not put these questions in task-manager by default.
- After all questions are answered or skipped, present a final task-manager candidate list in conversation. Do not write task-manager data yet.
- The final candidate list should be concise and reviewable by the user. For each subTask include stable title, target/objective, and confirmed requirement口径/constraints that affect implementation.
- The final candidate list should contain requirement capability tasks only by default. Do not append a separate review subTask unless the user explicitly wants review tracked in task-manager.
- Include an execution hint that approving the candidate list authorizes both task-manager export and immediate handoff to task-executor as one package with `execution_mode = package-develop-then-review`, unless the user explicitly says to write only and pause.
- Only proceed to task-manager export and executor handoff after the user explicitly approves this final candidate list.

## Task Export Rules

When exporting detail analysis into task-manager, generate requirement-stable development tasks, not current-gap repair tasks or mid-list confirmation tasks.

- Task titles should describe the requirement capability, for example `Social entry and marriage tab`, `Premarriage main page state display`, or `Heart-link teleport`.
- Avoid titles like `Fix ...`, `Patch ...`, `Complete missing ...`, or `Improve current ...` unless the subtask is explicitly a bugfix created from a failed delivery test.
- Current implementation progress belongs in status, evidence, acceptance checks, artifacts, or review notes, not in the task title.
- Rebuilding task-manager subtasks from the same requirement should produce stable task identities even if the current code progress changes.
- During execution, each subtask should inspect whether the capability is already complete, partially complete, or missing, then either mark complete or implement the remaining work.
- The recommended executor behavior is `package-develop-then-review`: task-manager passes the approved group subtasks as one executor package; one developer sub-agent sequentially handles all work items; after each work item, executor reports `work_item_completed` so the main session can immediately update the matching task-manager subTask; after all work items are reported, executor launches a separate checker sub-agent for overall package review.
- Requirement questions, product decisions, protocol uncertainty, and data-contract uncertainty belong in the fine-grained report's `open_questions` or user discussion before export.
- Do not export `requirement-confirm` subtasks inside the development task list by default. Only create a separate confirmation subtask when the user explicitly wants a tracked external decision.
- Expected workflow: finish the detail report, resolve or default every open question, show the final candidate subTask list, get explicit user approval, then export executable subtasks for task management and proceed directly to the approved block execution package. Do not ask for a second confirmation before execution unless the user explicitly requested a pause.

## Coarse Block Revision Rules

- Coarse block boundaries may be revised during detail analysis or user review.
- If the user changes an existing block's responsibility, write a `block_updates` entry for that block.
- If the old responsibility included scope that no longer belongs to the updated block, move that scope to an existing block or create a new `derived_blocks` entry.
- Remove or relocate stale open questions, file impacts, and source refs that came from the old scope.
- Re-run `requirement-map integrate-detail` after writing `block_updates` or `derived_blocks`.

## Derived Block Rules

- Coarse analysis has no fixed maximum block count. Prefer coherent responsibility boundaries over fitting an arbitrary number.
- If detail analysis finds separate architecture, page flows, gameplay loops, or protocol lifecycles inside one block, add them under `derived_blocks`.
- The original block keeps its `block_id`.
- Each derived block must have its own stable `block_id`.
- Derived block user-facing names still use `功能块-<title>`; do not require users to identify them by the derived `block_id`.
- Use `sort_id` for user-facing ordering labels, such as `07.1` and `07.2`.
- Use numeric `display_order` for machine sorting, such as `70.1` and `70.2`.
- Derived blocks should stay near their parent block by choosing nearby `display_order` values.
- After writing a detail JSON with `derived_blocks`, run `requirement-map integrate-detail --output-dir <dir> --detail-file <detail-json>` to merge them into `overview.json`, write block files, and rerender `overview.html`.

## HTML Requirements

- Chinese user-facing text by default.
- No internal debug pages.
- No old analysis review comments in the user page.
- The fine-grained report must replace the block detail page at `details/<block-id>-detail.html`; do not publish it only as a side review page.
- Every fine-grained detail HTML page must include a visible link back to `../overview.html` near the top of the page.
- Keep each function point self-contained: target implementation approach, current project progress, gap checks, suggested actions, evidence, and implementation breakdown must appear inside the same section.
- Put the matching original requirement excerpt in that section's `source_refs`; the HTML renderer shows it in a collapsed "需求原文摘录" foldout by default.
- Suggested actions can appear inside each section and again as a final execution order.
- The generated HTML must wrap long paths, protocol names, and mixed Chinese/English text without clipping or overlapping neighboring panels.
