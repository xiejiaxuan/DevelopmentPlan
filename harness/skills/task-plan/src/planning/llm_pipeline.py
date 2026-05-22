"""Agent-owned IL contracts and schemas for task-plan.

This module intentionally contains no executable provider mechanism. The IL
layer belongs to the current agent. Python only defines the contracts used to
exchange data between the input layer, the agent, and the output layer.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


class AgentILRequiredError(RuntimeError):
    """Raised when script code tries to execute the IL layer directly."""


@dataclass
class CleanedRequirement:
    source_summary: dict[str, Any] = field(default_factory=dict)
    noise_removed: list[dict[str, Any]] = field(default_factory=list)
    referenced_documents: list[dict[str, Any]] = field(default_factory=list)
    clean_sections: list[dict[str, Any]] = field(default_factory=list)
    normalized_requirements: list[dict[str, Any]] = field(default_factory=list)
    open_reference_gaps: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CleanedRequirement":
        return cls(
            source_summary=dict(data.get("source_summary", {})),
            noise_removed=list(data.get("noise_removed", [])),
            referenced_documents=list(data.get("referenced_documents", [])),
            clean_sections=list(data.get("clean_sections", [])),
            normalized_requirements=list(data.get("normalized_requirements", [])),
            open_reference_gaps=list(data.get("open_reference_gaps", [])),
        )


@dataclass
class KeyInsightSet:
    state_candidates: list[dict[str, Any]] = field(default_factory=list)
    variable_candidates: list[dict[str, Any]] = field(default_factory=list)
    redpoint_candidates: list[dict[str, Any]] = field(default_factory=list)
    legacy_impact_candidates: list[dict[str, Any]] = field(default_factory=list)
    ui_unit_candidates: list[dict[str, Any]] = field(default_factory=list)
    feature_unit_candidates: list[dict[str, Any]] = field(default_factory=list)
    delivery_templates: list[dict[str, Any]] = field(default_factory=list)

    @property
    def stage_concepts(self) -> list[dict[str, Any]]:
        """Compatibility alias for older block-planner code."""
        return self.state_candidates

    @property
    def variable_lifecycles(self) -> list[dict[str, Any]]:
        """Compatibility alias for older block-planner code."""
        return self.variable_candidates

    @property
    def old_feature_impacts(self) -> list[str]:
        return [
            str(item.get("description", "")).strip()
            for item in self.legacy_impact_candidates
            if str(item.get("description", "")).strip()
        ]

    @property
    def ui_units(self) -> list[str]:
        return [
            str(item.get("name", "")).strip()
            for item in self.ui_unit_candidates
            if str(item.get("name", "")).strip()
        ]

    @property
    def block_candidates(self) -> list[dict[str, Any]]:
        return self.feature_unit_candidates

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "KeyInsightSet":
        return cls(
            state_candidates=list(data.get("state_candidates", [])),
            variable_candidates=list(data.get("variable_candidates", [])),
            redpoint_candidates=list(data.get("redpoint_candidates", [])),
            legacy_impact_candidates=list(data.get("legacy_impact_candidates", [])),
            ui_unit_candidates=list(data.get("ui_unit_candidates", [])),
            feature_unit_candidates=list(data.get("feature_unit_candidates", [])),
            delivery_templates=list(data.get("delivery_templates", [])),
        )


@dataclass
class SynthesizedPlan:
    cleaned_requirement: CleanedRequirement
    key_insights: KeyInsightSet
    project_profile: dict[str, Any] = field(default_factory=dict)
    feature_summary: dict[str, Any] = field(default_factory=dict)
    state_machine: dict[str, Any] = field(default_factory=dict)
    variable_inventory: list[dict[str, Any]] = field(default_factory=list)
    redpoint_inventory: list[dict[str, Any]] = field(default_factory=list)
    block_plan: list[dict[str, Any]] = field(default_factory=list)
    ui_plan: list[dict[str, Any]] = field(default_factory=list)
    code_file_plan: list[dict[str, Any]] = field(default_factory=list)
    recommended_configs: list[dict[str, Any]] = field(default_factory=list)
    recommended_protocols: list[dict[str, Any]] = field(default_factory=list)
    review_payload: dict[str, Any] = field(default_factory=dict)

    @property
    def blocks(self) -> list[dict[str, Any]]:
        return self.block_plan

    @classmethod
    def from_dict(
        cls,
        data: dict[str, Any],
        *,
        cleaned_requirement: CleanedRequirement,
        key_insights: KeyInsightSet,
    ) -> "SynthesizedPlan":
        return cls(
            cleaned_requirement=cleaned_requirement,
            key_insights=key_insights,
            project_profile=dict(data.get("project_profile", {})),
            feature_summary=dict(data.get("feature_summary", {})),
            state_machine=dict(data.get("state_machine", {})),
            variable_inventory=list(data.get("variable_inventory", [])),
            redpoint_inventory=list(data.get("redpoint_inventory", [])),
            block_plan=list(data.get("block_plan", [])),
            ui_plan=list(data.get("ui_plan", [])),
            code_file_plan=list(data.get("code_file_plan", [])),
            recommended_configs=list(data.get("recommended_configs", [])),
            recommended_protocols=list(data.get("recommended_protocols", [])),
            review_payload=dict(data.get("review_payload", {})),
        )


def default_project_profile() -> dict[str, Any]:
    return {
        "schema_version": "task-plan.project-profile.v1",
        "name": "game-client-default",
        "description": "Lightweight project profile for requirement review and delivery planning. Extend it only when a project has mandatory planning signals.",
        "candidate_signal_rules": [
            {
                "id": "player_visible_state",
                "description": "Collect only player-visible states that materially affect implementation or testing.",
                "output_field": "state_candidates",
            },
            {
                "id": "business_variable_lifecycle",
                "description": "Collect only variables that drive data ownership, persistence, display, or verification decisions.",
                "output_field": "variable_candidates",
            },
            {
                "id": "redpoint_state",
                "description": "Collect redpoint on/off/display rules as an independent signal, not as a normal variable note.",
                "output_field": "redpoint_candidates",
            },
            {
                "id": "legacy_impact",
                "description": "Collect only the new feature's impact on existing entries, guides, redpoints, telemetry, configs, protocols, UI, or logic.",
                "output_field": "legacy_impact_candidates",
            },
            {
                "id": "ui_and_feature_units",
                "description": "Collect UI units and real sub-feature units that may become independent implementation or review blocks.",
                "output_field": "ui_unit_candidates / feature_unit_candidates",
            },
        ],
        "project_conventions": {
            "code_mapping": "Use repository/profile module ownership when it is known. If unavailable, still provide a responsibility-named candidate file so reviewers can judge scale; mark the mapping pending-review in notes/status instead of using a vague pending-review path.",
            "protocol_mapping": "Mention protocol impact only when the requirement implies request, response, push, or server ownership changes.",
            "config_mapping": "Mention config impact only when the requirement implies configurable rules, rewards, thresholds, display, or validation.",
        },
        "synthesis_rules": [
            "Step 3 produces a lightweight delivery plan, not an exhaustive implementation review.",
            "Split block_plan by deliverable feature slice, sub-screen, or verification unit.",
            "Each block should contain a short goal, scope requirements, a meaningful file skeleton, risks, and acceptance checks when known.",
            "File skeleton is not optional detail: for medium/large features, list the main UI, logic/data manager, protocol handler, config, and existing touchpoint files needed to estimate scope.",
            "Use responsibility-specific candidate names such as UIMarryInviteView.lua or MarryParadeMgr.lua; avoid generic NewModule or pending-review file names.",
            "Dependencies should use readable semantic labels in the form target-file|中文动作, for example MarryDataMgr.lua|读取婚姻状态.",
            "Only include state, variable, redpoint, protocol, or config details when they change delivery scope, risk, or verification.",
            "Use [AI推测] only for important requirement gaps that need user confirmation before development.",
            "Use pending-review only as a machine status for unverified mappings; prose inference markers must use [AI推测].",
        ],
        "trace_policy": {
            "requirement_ref_fields": ["requirement_refs", "scope_requirements"],
            "ai_inference_prefix": "[AI推测]",
            "rule": "Explicit source-backed facts should cite requirement_refs. [AI推测] is reserved for inferred requirement gaps that the source does not state, such as missing variable changes or extra branches the implementation likely needs.",
        },
    }


def delivery_template_catalog() -> list[dict[str, Any]]:
    return [
        {
            "template_type": "ui_flow",
            "name": "界面与交互流程",
            "intended_when": "需求包含新界面、入口、弹窗、列表、按钮、状态展示或交互流程。",
            "default_file_roles": ["ui_view", "data_manager", "asset", "test"],
            "required_fields": ["scope_refs", "ui_refs", "file_name_hints", "acceptance_hints"],
        },
        {
            "template_type": "state_logic",
            "name": "状态与客户端逻辑",
            "intended_when": "需求包含状态迁移、条件判断、客户端缓存、生命周期或本地展示逻辑。",
            "default_file_roles": ["data_manager", "existing_touchpoint", "test"],
            "required_fields": ["scope_refs", "state_refs", "variable_refs", "file_name_hints", "acceptance_hints"],
        },
        {
            "template_type": "protocol",
            "name": "协议与数据同步",
            "intended_when": "需求包含请求、响应、推送、服务端字段、错误码或同步时机变化。",
            "default_file_roles": ["protocol_handler", "data_manager", "test"],
            "required_fields": ["scope_refs", "protocol_refs", "file_name_hints", "risks", "questions"],
        },
        {
            "template_type": "config",
            "name": "配置与规则表",
            "intended_when": "需求包含奖励、阈值、开放条件、展示配置、校验规则或可运营参数。",
            "default_file_roles": ["config", "data_manager", "test"],
            "required_fields": ["scope_refs", "config_refs", "file_name_hints", "acceptance_hints"],
        },
        {
            "template_type": "legacy_touchpoint",
            "name": "既有功能触点",
            "intended_when": "需求会影响已有入口、红点、引导、活动、埋点、商城、背包或其他旧功能。",
            "default_file_roles": ["existing_touchpoint", "redpoint", "data_manager", "test"],
            "required_fields": ["scope_refs", "legacy_refs", "file_name_hints", "risks", "questions"],
        },
        {
            "template_type": "verification",
            "name": "验收与回归验证",
            "intended_when": "需求包含跨状态验收、边界条件、兼容性风险、联调或回归路径。",
            "default_file_roles": ["test", "existing_touchpoint"],
            "required_fields": ["scope_refs", "acceptance_hints", "risks", "questions"],
        },
        {
            "template_type": "mixed",
            "name": "混合交付块",
            "intended_when": "需求切片同时包含界面、逻辑、协议、配置或旧功能触点，且拆开会损失上下文。",
            "default_file_roles": ["ui_view", "data_manager", "protocol_handler", "config", "existing_touchpoint", "test"],
            "required_fields": ["scope_refs", "file_name_hints", "risks", "questions", "acceptance_hints"],
        },
    ]


def facts_schema() -> dict[str, Any]:
    return {
        "schema_version": "task-plan.il.facts.v1",
        "description": "IL Step1 extracts only delivery-relevant facts and chooses items from the fixed delivery template catalog.",
        "template_catalog": delivery_template_catalog(),
        "top_level_fields": {
            "source_summary": {
                "title": "string",
                "source_type": "string",
                "reference": "string",
                "primary_language": "string",
            },
            "fact_index": {
                "requirements": [
                    {
                        "req_id": "string",
                        "text": "string; concise requirement-bearing sentence, not a full paragraph",
                        "source_refs": ["string"],
                    }
                ],
                "states": [{"id": "string", "name": "string", "description": "string", "requirement_refs": ["string"]}],
                "variables": [{"id": "string", "name": "string", "concept": "string", "category": "string", "requirement_refs": ["string"]}],
                "redpoints": [{"id": "string", "name": "string", "description": "string", "requirement_refs": ["string"]}],
                "legacy_touchpoints": [{"id": "string", "target": "string", "description": "string", "requirement_refs": ["string"]}],
                "ui_units": [{"id": "string", "name": "string", "description": "string", "requirement_refs": ["string"]}],
                "feature_units": [{"id": "string", "name": "string", "description": "string", "requirement_refs": ["string"]}],
                "protocols": [{"id": "string", "name": "string", "description": "string", "requirement_refs": ["string"]}],
                "configs": [{"id": "string", "name": "string", "description": "string", "requirement_refs": ["string"]}],
            },
            "selected_templates": [
                {
                    "template_id": "string; stable id used by Step2 as a block candidate",
                    "template_type": "one of template_catalog[*].template_type",
                    "name": "string; concise delivery block name",
                    "goal": "string",
                    "summary": "string",
                    "scope_refs": ["string; requirement ids covered by this template"],
                    "ui_refs": ["string"],
                    "state_refs": ["string"],
                    "variable_refs": ["string"],
                    "redpoint_refs": ["string"],
                    "legacy_refs": ["string"],
                    "protocol_refs": ["string"],
                    "config_refs": ["string"],
                    "required_file_roles": ["string; file roles from template catalog, narrowed or extended by source facts"],
                    "file_name_hints": ["string; filename + extension only, or responsibility-specific candidate filename"],
                    "risks": ["string; marker-free risk text"],
                    "questions": ["string; marker-free confirmation text"],
                    "acceptance_hints": ["string"],
                }
            ],
            "open_reference_gaps": ["string; marker-free source gap text"],
        },
        "constraints": [
            "Read il-input.json once and extract only delivery-relevant facts. Do not read raw_requirement, raw_text, docx, xmind, cloud document content, agent-context long text, or the original document.",
            "Do not output cleanup, noise_removed, clean_sections, normalized_requirements, or any separate noise report.",
            "Exclude non-required document metadata by omission instead of describing removed noise.",
            "Use selected_templates to choose from the fixed template_catalog; do not invent new template types.",
            "selected_templates must be non-empty and should usually be 5-15 items for large documents.",
            "Do not write synthesized.json in this step.",
            "Do not include [AI推测], AI推测, AI猜测, or pending-review: prose markers anywhere in this JSON. Keep risks/questions marker-free; the output layer adds display markers.",
            "Output files must be UTF-8 without BOM.",
        ],
    }


def cleanup_schema() -> dict[str, Any]:
    return {
        "schema_version": "task-plan.il.cleanup.v2",
        "description": "Step 1 only cleans and enriches requirement input. It must preserve raw requirement wording.",
        "top_level_fields": {
            "source_summary": {
                "title": "string",
                "source_type": "string",
                "reference": "string",
                "primary_language": "string",
            },
            "noise_removed": [
                {
                    "kind": "document_meta | revision_history | decorative_header | unrelated_note | other",
                    "text": "string",
                    "reason": "string",
                }
            ],
            "referenced_documents": [
                {
                    "reference": "string",
                    "title": "string",
                    "used": "boolean",
                    "used_for": ["string"],
                }
            ],
            "clean_sections": [
                {
                    "section_id": "string",
                    "title": "string",
                    "section_type": "overview | ui | flow | rule | reward | impact | qa | meta | other",
                    "source_refs": ["string"],
                }
            ],
            "normalized_requirements": [
                {
                    "req_id": "string",
                    "section_id": "string",
                    "raw_text": "string",
                    "source_refs": ["string"],
                }
            ],
            "open_reference_gaps": ["string"],
        },
        "constraints": [
            "Do not summarize or rewrite requirement sentences in normalized_requirements.raw_text.",
            "This step may remove noise and merge referenced requirement documents, but it must not split blocks or rank importance.",
        ],
    }


def insight_schema() -> dict[str, Any]:
    return {
        "schema_version": "task-plan.il.insights.v2",
        "description": "Step 2 extracts planning-relevant candidates only. It must not rank or finalize structure.",
        "top_level_fields": {
            "state_candidates": [
                {
                    "candidate_id": "string",
                    "name": "string",
                    "description": "string",
                    "player_visible": "boolean",
                    "enter_conditions": [{"text": "string", "requirement_refs": ["string"]}],
                    "exit_conditions": [{"text": "string", "requirement_refs": ["string"]}],
                    "requirement_refs": ["string"],
                }
            ],
            "variable_candidates": [
                {
                    "variable_id": "string",
                    "name": "string",
                    "concept": "string",
                    "category": "persistent_state | persistent_value | client_view_state | client_temp_state | other",
                    "initial_source": "服务器推送 | 客户端配置 | 客户端计算 | 客户端本地临时态",
                    "change_points": [{"text": "string", "requirement_refs": ["string"]}],
                    "use_points": [{"text": "string", "requirement_refs": ["string"]}],
                    "display_points": [{"text": "string", "requirement_refs": ["string"]}],
                    "requirement_refs": ["string"],
                }
            ],
            "redpoint_candidates": [
                {
                    "redpoint_id": "string",
                    "name": "string",
                    "on_conditions": [{"text": "string", "requirement_refs": ["string"]}],
                    "off_conditions": [{"text": "string", "requirement_refs": ["string"]}],
                    "requirement_refs": ["string"],
                }
            ],
            "legacy_impact_candidates": [
                {
                    "impact_id": "string",
                    "target": "string",
                    "description": "string",
                    "requirement_refs": ["string"],
                }
            ],
            "ui_unit_candidates": [
                {
                    "unit_id": "string",
                    "name": "string",
                    "description": "string",
                    "requirement_refs": ["string"],
                }
            ],
            "feature_unit_candidates": [
                {
                    "unit_id": "string",
                    "name": "string",
                    "description": "string",
                    "requirement_refs": ["string"],
                }
            ],
            "delivery_templates": [
                {
                    "template_id": "string; stable id used by Step 3 as block_id",
                    "template_type": "ui_flow | state_logic | protocol | config | legacy_touchpoint | verification | mixed",
                    "name": "string; concise delivery block name",
                    "goal": "string; optional delivery goal",
                    "summary": "string; optional short delivery summary",
                    "scope_refs": ["string; requirement refs covered by this block"],
                    "ui_refs": ["string; related ui_unit_candidates ids or names"],
                    "variable_refs": ["string; related variable_candidates ids or names"],
                    "state_refs": ["string; related state_candidates ids or names"],
                    "legacy_refs": ["string; related legacy_impact_candidates ids or targets"],
                    "required_file_roles": [
                        "ui_view | data_manager | protocol_handler | config | existing_touchpoint | redpoint | asset | test"
                    ],
                    "file_name_hints": ["string; filename or responsibility-specific candidate filename, no full path required"],
                    "risk_hints": ["string; use [AI推测] for inferred risks"],
                    "question_hints": ["string; use [AI推测] for inferred confirmation gaps"],
                    "acceptance_hints": ["string"],
                }
            ],
        },
        "constraints": [
            "This step extracts only candidates and traces them back to requirement refs.",
            "Do not produce final block order, final state order, or review wording in this step.",
            "Populate delivery_templates as the only dynamic planning template list consumed by Step 3.",
            "delivery_templates should contain block-level roles, risks, questions, and acceptance hints, but must not include final synthesized.json.",
        ],
    }


def combined_il_schema() -> dict[str, Any]:
    return {
        "schema_version": "task-plan.il.combined.v2",
        "description": "Merged IL extraction reads the parsed requirement once and emits only the compact facts needed by main-session Step 3.",
        "top_level_fields": {
            "cleanup": {
                "source_summary": {
                    "title": "string",
                    "source_type": "string",
                    "reference": "string",
                    "primary_language": "string",
                },
                "noise_removed": [
                    {
                        "kind": "document_meta | revision_history | decorative_header | unrelated_note | other",
                        "text": "string; short excerpt only",
                        "reason": "string",
                    }
                ],
                "clean_sections": [
                    {
                        "section_id": "string",
                        "title": "string",
                        "section_type": "overview | ui | flow | rule | reward | impact | qa | other",
                        "source_refs": ["string"],
                    }
                ],
                "normalized_requirements": [
                    {
                        "req_id": "string",
                        "section_id": "string",
                        "raw_text": "string; concise requirement sentence, not full paragraph",
                        "source_refs": ["string"],
                    }
                ],
                "open_reference_gaps": ["string"],
            },
            "insights": {
                "state_candidates": [
                    {
                        "candidate_id": "string",
                        "name": "string",
                        "description": "string",
                        "requirement_refs": ["string"],
                    }
                ],
                "variable_candidates": [
                    {
                        "variable_id": "string",
                        "name": "string",
                        "concept": "string",
                        "category": "persistent_state | persistent_value | client_view_state | client_temp_state | other",
                        "requirement_refs": ["string"],
                    }
                ],
                "redpoint_candidates": [
                    {
                        "redpoint_id": "string",
                        "name": "string",
                        "description": "string",
                        "requirement_refs": ["string"],
                    }
                ],
                "legacy_impact_candidates": [
                    {
                        "impact_id": "string",
                        "target": "string",
                        "description": "string",
                        "requirement_refs": ["string"],
                    }
                ],
                "ui_unit_candidates": [
                    {
                        "unit_id": "string",
                        "name": "string",
                        "description": "string",
                        "requirement_refs": ["string"],
                    }
                ],
                "feature_unit_candidates": [
                    {
                        "unit_id": "string",
                        "name": "string",
                        "description": "string",
                        "requirement_refs": ["string"],
                    }
                ],
                "delivery_templates": [
                    {
                        "template_id": "string; stable id used by Step 3 as block_id",
                        "template_type": "ui_flow | state_logic | protocol | config | legacy_touchpoint | verification | mixed",
                        "name": "string",
                        "goal": "string",
                        "summary": "string",
                        "scope_refs": ["string"],
                        "ui_refs": ["string"],
                        "variable_refs": ["string"],
                        "state_refs": ["string"],
                        "legacy_refs": ["string"],
                        "required_file_roles": [
                            "ui_view | data_manager | protocol_handler | config | existing_touchpoint | redpoint | asset | test"
                        ],
                        "file_name_hints": ["string; filename or responsibility-specific candidate filename"],
                        "risk_hints": ["string; use [AI推测] for inferred risks"],
                        "question_hints": ["string; use [AI推测] for inferred confirmation gaps"],
                        "acceptance_hints": ["string"],
                    }
                ],
            },
        },
        "constraints": [
            "Read agent-context.json and requirement_ir once, then write one compact requirement.il.json file.",
            "Do not copy full paragraphs when a concise requirement sentence is enough.",
            "noise_removed must be an array of objects, never strings.",
            "Keep noise_removed short; it is evidence for filtering, not a report section.",
            "clean_sections should summarize source structure only; do not repeat every raw paragraph.",
            "normalized_requirements should keep only requirement-bearing sentences needed for review and trace.",
            "Candidate arrays are optional impact notes. Leave arrays empty when they do not affect delivery scope, risk, file ownership, or verification.",
            "delivery_templates is required and is the only dynamic planning template list consumed by main-session Step 3.",
            "Prefer 5-15 delivery_templates for large documents unless the requirement clearly has more independently deliverable slices.",
            "Each delivery_template should carry enough scope_refs, file roles, risks, questions, and acceptance hints for Step 3 to assemble blocks without rereading the original document.",
            "Do not write synthesized.json in this sub-agent step.",
            "Output files must be UTF-8 without BOM.",
        ],
    }


def synthesized_schema() -> dict[str, Any]:
    return {
        "schema_version": "task-plan.il.synthesized.v5",
        "description": "Step 3 turns the requirement into a lightweight delivery plan. It should be concise enough for user review and should not attempt exhaustive implementation design.",
        "top_level_fields": {
            "project_profile": {
                "name": "string",
                "applied_rules": ["string"],
                "project_conventions": "object; project-specific code/protocol/config/block ownership conventions used by Step 3",
                "notes": "string",
            },
            "feature_summary": {
                "feature_goal": "string",
                "business_goal": "string",
                "trigger_entry": "string",
                "requirement_refs": ["string"],
            },
            "state_machine": {
                "initial_state": "string",
                "ordered_states": ["string"],
                "state_merge_rules": [
                    {
                        "merged_state": "string",
                        "source_candidates": ["string"],
                        "reason": "string",
                    }
                ],
                "transitions": [
                    {
                        "from": "string",
                        "to": "string",
                        "trigger": "string",
                        "requirement_refs": ["string"],
                    }
                ],
                "confirmation_gaps": ["string"],
            },
            "variable_inventory": [
                {
                    "name": "string",
                    "concept": "string",
                    "initial_source": "服务器推送 | 客户端配置 | 客户端计算 | 客户端本地临时态",
                    "change_points": ["string"],
                    "uses": ["string"],
                    "display_points": ["string"],
                    "requirement_refs": ["string"],
                }
            ],
            "redpoint_inventory": [
                {
                    "name": "string",
                    "concept": "string",
                    "initial_source": "服务器推送 | 客户端配置 | 客户端计算 | 客户端本地临时态",
                    "on_conditions": ["string"],
                    "off_conditions": ["string"],
                    "display_points": ["string"],
                    "requirement_refs": ["string"],
                }
            ],
            "block_plan": [
                {
                    "block_id": "string",
                    "name": "string",
                    "goal": "string",
                    "summary": "string; short delivery summary",
                    "scope_requirements": ["string; source-backed requirement or delivery scope item"],
                    "requirement_refs": ["string"],
                    "detail_sections": [
                        {
                            "section_id": "string",
                            "title": "string",
                            "section_type": "scope | implementation | acceptance | risk | question | other",
                            "items": [
                                {
                                    "text": "string; concise delivery note, acceptance point, risk, or [AI推测] confirmation gap",
                                    "requirement_refs": ["string"],
                                }
                            ],
                            "design_notes": ["string; short implementation note"],
                            "related_ui": ["string"],
                            "related_variables": ["string"],
                            "acceptance_checks": ["string"],
                        }
                    ],
                    "out_of_scope": ["string"],
                    "related_states": ["string"],
                    "related_variables": ["string"],
                    "ui_units": ["string"],
                    "affected_existing_behavior": ["string"],
                    "file_changes": [
                        {
                            "path": "string; concrete project path or responsibility-specific candidate path following project conventions; do not use a vague pending-review path as the final display name",
                            "change_status": "create | modify | pending-review",
                            "responsibility": "string",
                            "core_fields": ["string"],
                            "core_field_details": {"field_name": "purpose/source/lifecycle"},
                            "core_methods": ["string"],
                            "core_method_details": {"method_name": "purpose, trigger/caller, inputs, outputs, related requirement refs"},
                            "dependencies": ["string; target file/path plus optional semantic label as target-file|中文动作"],
                            "requirement_refs": ["string"],
                        }
                    ],
                }
            ],
            "ui_plan": [
                {
                    "name": "string",
                    "purpose": "string",
                    "key_actions": ["string"],
                    "related_states": ["string"],
                    "entry_points": ["string"],
                    "requirement_refs": ["string"],
                }
            ],
            "code_file_plan": [
                {
                    "name": "string",
                    "path": "string; concrete project path following project conventions, or pending-review project-convention module placeholder",
                    "change_status": "create | modify | pending-review",
                    "responsibility": "string",
                    "related_blocks": ["string"],
                    "planned_functions": [
                        {
                            "name": "string; function or method name following project naming conventions",
                            "purpose": "string",
                            "trigger_or_caller": "string",
                            "inputs": ["string"],
                            "outputs": ["string"],
                            "related_variables": ["string"],
                            "requirement_refs": ["string"],
                        }
                    ],
                    "planned_fields": [
                        {
                            "name": "string",
                            "purpose": "string",
                            "source": "string",
                            "lifecycle": "string",
                            "requirement_refs": ["string"],
                        }
                    ],
                    "requirement_refs": ["string"],
                    "notes": "string",
                }
            ],
            "recommended_configs": [
                {
                    "name": "string",
                    "purpose": "string; must describe why this table belongs in the project config system",
                    "owner_blocks": ["string"],
                    "fields": [
                        {
                            "name": "string",
                            "type": "string",
                            "purpose": "string",
                            "default_or_source": "string",
                            "validation": "string",
                            "requirement_refs": ["string"],
                        }
                    ],
                    "contents": ["string; legacy summary, optional when fields is present"],
                    "requirement_refs": ["string"],
                    "project_mapping": "string; existing project config table/module/convention used, or pending-review reason",
                }
            ],
            "recommended_protocols": [
                {
                    "name": "string; project-convention protocol name or pending-review placeholder",
                    "purpose": "string; must describe why this protocol belongs in the project protocol system",
                    "direction": "client_request | server_push | request_response | bidirectional",
                    "trigger": "string",
                    "request_fields": [{"name": "string", "type": "string", "purpose": "string"}],
                    "response_fields": [{"name": "string", "type": "string", "purpose": "string"}],
                    "push_fields": [{"name": "string", "type": "string", "purpose": "string"}],
                    "handlers": ["string; concrete project handler/function or owning module"],
                    "error_states": ["string"],
                    "sync_contents": ["string; legacy summary, optional when field lists are present"],
                    "related_blocks": ["string"],
                    "requirement_refs": ["string"],
                    "project_mapping": "string; existing project protocol/handler/convention used, or pending-review reason",
                }
            ],
            "review_payload": {
                "structured_requirement": {
                    "explicit_requirements": ["string | {text: string, requirement_refs: string[]}"],
                    "inferred_requirements": ["string | {text: string, requirement_refs: string[]}"],
                    "unclear_requirements": ["string"],
                    "open_questions": ["string"],
                    "default_assumptions": ["string"],
                },
                "stage_table": [
                    {
                        "name": "string",
                        "enter_condition": "string",
                        "exit_condition": "string",
                        "player_signal": "string",
                        "effects": ["string"],
                    }
                ],
                "variable_cards": [
                    {
                        "name": "string",
                        "concept": "string",
                        "initial_source": "string",
                        "change_points": ["string"],
                        "uses": ["string"],
                        "display_points": ["string"],
                    }
                ],
                "redpoint_cards": [
                    {
                        "name": "string",
                        "concept": "string",
                        "initial_source": "string",
                        "on_conditions": ["string"],
                        "off_conditions": ["string"],
                        "display_points": ["string"],
                    }
                ],
                "impact_analysis": [{"target": "string", "description": "string"}],
            },
        },
        "constraints": [
            "Step 2 is performed by the main session using requirement.facts.json only; it must not read agent-context.json, requirement_ir, raw_requirement, or the original document.",
            "Keep the output lightweight: do not enumerate every branch, UI state, variable lifecycle, protocol field, or config field unless it changes delivery scope or risk.",
            "Each block_plan item should be reviewable at a glance: goal, scope_requirements, file skeleton, risks, and acceptance notes are enough.",
            "Do not shrink file_changes to representative files. The file skeleton must preserve the main UI, logic, protocol, config, and existing touchpoint files needed to estimate project scale.",
            "Recommended configs, protocols, state_machine, variable_inventory, and redpoint_inventory are optional impact notes. Leave them empty when the source does not require them.",
            "Use pending-review only as a machine status for unverified mappings, but still provide responsibility-specific candidate file names instead of generic pending-review paths.",
            "Every explicit final review fact should carry requirement_refs when practical. Keep synthesized risk/question source text marker-free when possible; the output layer adds [AI推测] for displayed inferred gaps.",
            "Diagram generation is not part of IL Step 3. The output layer owns graphical rendering.",
            "Output files must be UTF-8 without BOM.",
        ],
    }
