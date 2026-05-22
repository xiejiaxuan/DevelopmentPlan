"""Canned agent IL outputs for task-plan tests."""

from __future__ import annotations


def build_agent_outputs() -> tuple[dict, dict, dict]:
    cleanup = {
        "source_summary": {
            "title": "Guild Ceremony",
            "source_type": "document",
            "reference": "docs/guild-ceremony.docx",
            "primary_language": "en-US",
        },
        "noise_removed": [],
        "referenced_documents": [],
        "clean_sections": [
            {"section_id": "sec-001", "title": "Entry", "section_type": "ui", "source_refs": ["n1"]},
            {"section_id": "sec-002", "title": "Ceremony Flow", "section_type": "flow", "source_refs": ["n2"]},
        ],
        "normalized_requirements": [
            {"req_id": "REQ-001", "section_id": "sec-001", "raw_text": "Eligible players can see the ceremony entry.", "source_refs": ["n1"]},
            {"req_id": "REQ-002", "section_id": "sec-002", "raw_text": "Both players confirm before entering the planning state.", "source_refs": ["n2"]},
            {"req_id": "REQ-003", "section_id": "sec-002", "raw_text": "The relationship becomes active after the ceremony completes.", "source_refs": ["n3"]},
        ],
        "open_reference_gaps": [],
    }
    insights = {
        "state_candidates": [
            {
                "candidate_id": "state-001",
                "name": "Not paired",
                "description": "The player has not established the relationship.",
                "player_visible": True,
                "enter_conditions": [{"text": "Initial role state", "requirement_refs": ["REQ-001"]}],
                "exit_conditions": [{"text": "Both players confirm", "requirement_refs": ["REQ-002"]}],
                "requirement_refs": ["REQ-001", "REQ-002"],
            },
            {
                "candidate_id": "state-002",
                "name": "Paired",
                "description": "The stable state after the ceremony completes.",
                "player_visible": True,
                "enter_conditions": [{"text": "Ceremony flow completes", "requirement_refs": ["REQ-003"]}],
                "exit_conditions": [{"text": "Relationship removal completes", "requirement_refs": ["REQ-001"]}],
                "requirement_refs": ["REQ-003"],
            },
        ],
        "variable_candidates": [
            {
                "variable_id": "var-001",
                "name": "Relationship state",
                "concept": "The current relationship lifecycle state.",
                "category": "persistent_state",
                "initial_source": "server push",
                "change_points": [{"text": "Updated after both players confirm", "requirement_refs": ["REQ-002"]}],
                "use_points": [{"text": "Controls UI branches", "requirement_refs": ["REQ-001"]}],
                "display_points": [{"text": "Ceremony main UI", "requirement_refs": ["REQ-001"]}],
                "requirement_refs": ["REQ-001", "REQ-002", "REQ-003"],
            }
        ],
        "redpoint_candidates": [
            {
                "redpoint_id": "rp-001",
                "name": "Ceremony entry redpoint",
                "on_conditions": [{"text": "Pending ceremony action exists", "requirement_refs": ["REQ-001"]}],
                "off_conditions": [{"text": "All pending actions are completed", "requirement_refs": ["REQ-003"]}],
                "requirement_refs": ["REQ-001", "REQ-003"],
            }
        ],
        "legacy_impact_candidates": [
            {
                "impact_id": "impact-001",
                "target": "Social entry",
                "description": "Adds a ceremony entry and redpoint.",
                "requirement_refs": ["REQ-001"],
            }
        ],
        "ui_unit_candidates": [
            {
                "unit_id": "ui-001",
                "name": "Ceremony entry UI",
                "description": "Shows eligibility and entry actions.",
                "requirement_refs": ["REQ-001"],
            }
        ],
        "feature_unit_candidates": [
            {
                "unit_id": "feature-001",
                "name": "Ceremony flow",
                "description": "Handles confirmation, planning, and completion.",
                "requirement_refs": ["REQ-002", "REQ-003"],
            }
        ],
    }
    synthesized = {
        "feature_summary": {
            "feature_goal": "Complete the ceremony lifecycle.",
            "business_goal": "Provide a complete relationship flow from entry to active relationship.",
            "trigger_entry": "Ceremony entry under the social menu",
        },
        "state_machine": {
            "initial_state": "Not paired",
            "ordered_states": ["Not paired", "Planning", "Paired"],
            "state_merge_rules": [],
            "transitions": [
                {"from": "Not paired", "to": "Planning", "trigger": "Both players confirm", "requirement_refs": ["REQ-002"]},
                {"from": "Planning", "to": "Paired", "trigger": "Ceremony completes", "requirement_refs": ["REQ-003"]},
            ],
            "confirmation_gaps": [],
        },
        "variable_inventory": [
            {
                "name": "Relationship state",
                "concept": "The current relationship lifecycle state.",
                "initial_source": "server push",
                "change_points": ["Both players confirm", "Ceremony completes"],
                "uses": ["Controls UI branches"],
                "display_points": ["Ceremony main UI"],
                "requirement_refs": ["REQ-001", "REQ-002", "REQ-003"],
            }
        ],
        "redpoint_inventory": [
            {
                "name": "Ceremony entry redpoint",
                "concept": "Prompts pending ceremony actions.",
                "initial_source": "client derived",
                "on_conditions": ["Pending ceremony action exists"],
                "off_conditions": ["All pending actions are completed"],
                "display_points": ["Social entry", "Ceremony tab"],
                "requirement_refs": ["REQ-001", "REQ-003"],
            }
        ],
        "block_plan": [
            {
                "block_id": "feature-001",
                "name": "Entry and eligibility",
                "goal": "Show the entry and current eligibility.",
                "summary": "Covers entry visibility and eligibility hints.",
                "scope_requirements": ["REQ-001"],
                "out_of_scope": [],
                "related_states": ["Not paired"],
                "related_variables": ["Relationship state", "Ceremony entry redpoint"],
                "ui_units": ["Ceremony entry UI"],
                "affected_existing_behavior": ["Social entry"],
                "file_changes": [
                    {
                        "path": "Assets/Lua/Ceremony/CeremonyEntryView.lua",
                        "change_status": "modify",
                        "responsibility": "Refresh entry visibility and eligibility hints.",
                        "core_methods": ["RefreshCeremonyEntryView"],
                        "core_method_details": {
                            "RefreshCeremonyEntryView": "Refresh entry state from relationshipState and redpoint status."
                        },
                        "dependencies": ["Ceremony state module"],
                        "requirement_refs": ["REQ-001"],
                    }
                ],
            },
            {
                "block_id": "feature-002",
                "name": "Ceremony flow",
                "goal": "Complete confirmation, planning, and ceremony completion.",
                "summary": "Covers the main state transitions.",
                "scope_requirements": ["REQ-002", "REQ-003"],
                "out_of_scope": [],
                "related_states": ["Planning", "Paired"],
                "related_variables": ["Relationship state"],
                "ui_units": ["Ceremony planning UI"],
                "affected_existing_behavior": [],
                "file_changes": [
                    {
                        "path": "Assets/Lua/Ceremony/CeremonyState.lua",
                        "change_status": "modify",
                        "responsibility": "Handle confirmation and completion state transitions.",
                        "core_methods": ["SyncCeremonyState", "CommitCeremonyConfirmation"],
                        "core_method_details": {
                            "SyncCeremonyState": "Apply authoritative state changes from protocol response or push.",
                            "CommitCeremonyConfirmation": "Submit confirmation action and wait for authoritative state."
                        },
                        "dependencies": ["Ceremony state sync"],
                        "requirement_refs": ["REQ-002", "REQ-003"],
                    }
                ],
            },
        ],
        "ui_plan": [
            {
                "name": "Ceremony entry UI",
                "purpose": "Shows eligibility and entry actions.",
                "key_actions": ["View eligibility", "Start confirmation flow"],
                "related_states": ["Not paired"],
                "entry_points": ["Social entry"],
                "requirement_refs": ["REQ-001"],
            }
        ],
        "code_file_plan": [
            {
                "name": "Ceremony state module",
                "path": "Assets/Lua/Ceremony/CeremonyState.lua",
                "change_status": "modify",
                "responsibility": "Synchronizes relationship state and drives UI branches.",
                "related_blocks": ["feature-001", "feature-002"],
                "planned_functions": [
                    {
                        "name": "SyncCeremonyState",
                        "purpose": "Apply server state updates to the local ceremony state model.",
                        "trigger_or_caller": "Ceremony state sync response or push handler",
                        "inputs": ["state payload"],
                        "outputs": ["Relationship state"],
                        "related_variables": ["Relationship state"],
                        "requirement_refs": ["REQ-001", "REQ-002", "REQ-003"],
                    }
                ],
                "planned_fields": [
                    {
                        "name": "relationshipState",
                        "purpose": "Stores the current relationship lifecycle state.",
                        "source": "server sync",
                        "lifecycle": "updated on confirmation and ceremony completion",
                        "requirement_refs": ["REQ-002", "REQ-003"],
                    }
                ],
                "requirement_refs": ["REQ-001", "REQ-002", "REQ-003"],
                "notes": "Use existing ceremony/social module naming conventions.",
            }
        ],
        "recommended_configs": [
            {
                "name": "Ceremony time config",
                "purpose": "Defines available ceremony slots and unlock conditions.",
                "owner_blocks": ["feature-002"],
                "fields": [
                    {
                        "name": "slot_id",
                        "type": "int",
                        "purpose": "Unique ceremony slot identifier.",
                        "default_or_source": "config row id",
                        "validation": "must be unique",
                        "requirement_refs": ["REQ-003"],
                    },
                    {
                        "name": "unlock_condition",
                        "type": "string",
                        "purpose": "Condition expression for slot availability.",
                        "default_or_source": "designer config",
                        "validation": "must reference supported relationship states",
                        "requirement_refs": ["REQ-001", "REQ-003"],
                    },
                ],
                "contents": ["time slots", "unlock conditions"],
                "requirement_refs": ["REQ-001", "REQ-003"],
            }
        ],
        "recommended_protocols": [
            {
                "name": "Ceremony state sync",
                "purpose": "Synchronizes lifecycle state and key changes.",
                "direction": "request + push",
                "trigger": "confirmation, ceremony completion, relationship removal",
                "request_fields": [{"name": "action", "type": "string", "purpose": "Requested ceremony action"}],
                "response_fields": [{"name": "relationship_state", "type": "int", "purpose": "Authoritative state"}],
                "push_fields": [{"name": "relationship_state", "type": "int", "purpose": "Updated state"}],
                "handlers": ["SyncCeremonyState"],
                "error_states": ["partner offline", "invalid state transition"],
                "sync_contents": ["Relationship state"],
                "related_blocks": ["feature-001", "feature-002"],
                "requirement_refs": ["REQ-002", "REQ-003"],
            }
        ],
        "review_payload": {
            "structured_requirement": {
                "explicit_requirements": [
                    "Eligible players can see the ceremony entry.",
                    "Both players confirm before entering the planning state.",
                ],
                "inferred_requirements": [],
                "unclear_requirements": [],
                "open_questions": [],
                "default_assumptions": [],
            },
            "stage_table": [
                {
                    "name": "Not paired",
                    "player_signal": "The entry shows eligibility and start actions.",
                    "effects": ["The confirmation action becomes available."],
                },
                {
                    "name": "Planning",
                    "player_signal": "Planning content is visible.",
                    "effects": ["Players can configure ceremony content."],
                },
            ],
            "variable_cards": [
                {
                    "name": "Relationship state",
                    "concept": "The current relationship lifecycle state.",
                    "initial_source": "server push",
                    "change_points": ["Both players confirm", "Ceremony completes"],
                    "uses": ["Controls UI branches"],
                    "display_points": ["Ceremony main UI"],
                }
            ],
            "redpoint_cards": [
                {
                    "name": "Ceremony entry redpoint",
                    "concept": "Prompts pending ceremony actions.",
                    "initial_source": "client derived",
                    "on_conditions": ["Pending ceremony action exists"],
                    "off_conditions": ["All pending actions are completed"],
                    "display_points": ["Social entry", "Ceremony tab"],
                }
            ],
            "impact_analysis": [
                {"target": "Social entry", "description": "Adds ceremony entry and redpoint."}
            ],
        },
    }
    return cleanup, insights, synthesized
