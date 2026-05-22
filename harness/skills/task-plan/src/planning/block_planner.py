"""Build block-level plans from feature blocks.

This module keeps block planning lightweight. The final review document should
show synthesized conclusions, while block plans mainly preserve local scope,
file responsibilities, and block-specific test concerns.
"""

from __future__ import annotations

import re

from analyzer import suggest_files_for_objective
from plan_models import (
    DiagramSet,
    FeatureBlock,
    FileChange,
    ImpactAnalysis,
    ProtocolRecommendation,
    RequirementIR,
    StageDecision,
    TestConcern,
    VariableCard,
)
from planning.llm_pipeline import KeyInsightSet


class BlockPlanner:
    def __init__(self, language: str):
        self.language = language or "Python"

    def plan(
        self,
        block: FeatureBlock,
        ir: RequirementIR,
        insights: KeyInsightSet | None = None,
    ) -> FeatureBlock:
        related_stages = self._related_stage_concepts(block, ir, insights)
        related_lifecycles = self._related_variable_lifecycles(block, ir, insights)

        block.structured_requirement.explicit_requirements = list(block.scope)
        block.structured_requirement.inferred_requirements = [
            "Prefer reusing existing modules and keep the change surface minimal.",
            "Treat new behavior and legacy impact as a single review unit.",
        ]
        block.structured_requirement.open_questions = list(ir.open_questions)
        block.structured_requirement.default_assumptions = [
            "Do not introduce a new architecture branch without evidence from the codebase.",
            "If exact file landing points are still unknown, review should first confirm module ownership.",
        ]
        block.stage_decisions = self._build_stage_decisions(block, related_stages)
        block.variable_cards = self._build_variable_cards(block, related_lifecycles)
        if not block.file_changes:
            block.file_changes = self._build_file_changes(block)
        self._ensure_file_functions(block)
        block.impact_analysis = self._build_impact(block)
        if not block.protocol_recommendations:
            block.protocol_recommendations = self._build_protocols(block, related_lifecycles)
        block.diagrams = DiagramSet(
            business_flow=self._business_flow(block.stage_decisions),
            file_structure=self._file_structure(block.file_changes),
            variable_sequence=self._variable_sequence(block.variable_cards),
        )
        block.risks = self._risks(block, related_lifecycles)
        block.open_questions = list(ir.open_questions)
        block.default_assumptions = ["Block review does not imply execution approval."]
        block.test_concerns = self._test_concerns(block)
        if not block.summary:
            block.summary = "；".join(block.scope[:4])
        return block

    def _ensure_file_functions(self, block: FeatureBlock) -> None:
        suffix = self._method_suffix(block.name)
        for change in block.file_changes:
            if change.core_methods:
                continue
            lowered = change.path.lower()
            if "ui" in lowered or "view" in lowered or "界面" in change.path:
                methods = [f"Bind{suffix}Events", f"Refresh{suffix}View"]
                details = {
                    methods[0]: "Bind player actions to protocol calls or local state transitions.",
                    methods[1]: "Refresh visible state, buttons, redpoints, and empty/error branches for this block.",
                }
            elif "config" in lowered or "protocol" in lowered or "配置" in change.path or "协议" in change.path:
                methods = [f"Load{suffix}Config", f"Sync{suffix}State"]
                details = {
                    methods[0]: "Read block-level config rows and expose typed rule data.",
                    methods[1]: "Request or receive authoritative state changes for this block.",
                }
            else:
                methods = [f"Init{suffix}State", f"Handle{suffix}Change"]
                details = {
                    methods[0]: "Initialize state from server push, config, or existing local model.",
                    methods[1]: "Handle state changes, branch transitions, and block-level side effects.",
                }
            change.core_methods = methods
            change.core_method_details = {**details, **change.core_method_details}

    def _method_suffix(self, name: str) -> str:
        parts = re.findall(r"[0-9A-Za-z]+", name)
        if not parts:
            return "Block"
        return "".join(part[:1].upper() + part[1:] for part in parts)

    def _related_stage_concepts(
        self,
        block: FeatureBlock,
        ir: RequirementIR,
        insights: KeyInsightSet | None,
    ) -> list[dict]:
        related: list[dict] = []
        node_set = set(block.source_node_ids)
        source = insights.stage_concepts if insights else [item.to_dict() for item in ir.stage_concepts]
        for concept in source:
            if node_set and node_set.intersection(concept.get("source_node_ids", [])):
                related.append(concept)
        return related

    def _related_variable_lifecycles(
        self,
        block: FeatureBlock,
        ir: RequirementIR,
        insights: KeyInsightSet | None,
    ) -> list[dict]:
        related: list[dict] = []
        node_set = set(block.source_node_ids)
        source = insights.variable_lifecycles if insights else [
            item.to_dict() for item in ir.variable_lifecycles
        ]
        for lifecycle in source:
            if node_set and node_set.intersection(lifecycle.get("source_node_ids", [])):
                related.append(lifecycle)
        return related

    def _build_stage_decisions(
        self,
        block: FeatureBlock,
        stage_concepts: list[dict],
    ) -> list[StageDecision]:
        decisions: list[StageDecision] = []
        if not stage_concepts:
            return [
                StageDecision(
                    name=block.name,
                    stage_type="player-visible stage",
                    in_main_flow=True,
                    reason=f"{block.name} is the local stage represented by this block.",
                    enter_condition=f"Player enters the {block.name} flow or its owning screen.",
                    exit_condition=f"Player finishes {block.name} or transitions to the next visible stage.",
                    player_signal=f"Relevant entry, button state, or screen content for {block.name} becomes visible.",
                )
            ]

        seen: set[str] = set()
        for concept in stage_concepts:
            name = (concept.get("name") or "").strip()
            if not name or name in seen:
                continue
            seen.add(name)
            decisions.append(
                StageDecision(
                    name=name,
                    stage_type="player-visible stage",
                    in_main_flow=True,
                    reason=concept.get("description") or f"{block.name} needs to respect stage {name}.",
                    enter_condition=self._stage_enter_condition(name),
                    exit_condition=self._stage_exit_condition(name),
                    player_signal=self._stage_player_signal(name),
                )
            )
        return decisions[:4]

    def _build_variable_cards(
        self,
        block: FeatureBlock,
        lifecycles: list[dict],
    ) -> list[VariableCard]:
        cards: list[VariableCard] = []
        seen: set[str] = set()
        for lifecycle in lifecycles:
            name = (lifecycle.get("name") or "").strip()
            if not name or name in seen:
                continue
            seen.add(name)
            cards.append(
                VariableCard(
                    name=name,
                    variable_type=self._variable_type(name),
                    source="Requirement review insights",
                    initial_source="；".join(lifecycle.get("initial_sources", [])[:3])
                    or "Read from server sync or existing state when entering the block.",
                    storage="Pending exact manager/view-model/state container.",
                    description=f"{name} is the key state or count used by {block.name}.",
                    modify_points=(lifecycle.get("acquisition_points", []) + lifecycle.get("update_points", []))[:6],
                    calculation_rules=(lifecycle.get("acquisition_points", []) + lifecycle.get("update_points", []))[:4],
                    use_points=lifecycle.get("use_points", [])[:6],
                    display_points=lifecycle.get("display_points", [])[:6],
                    sync_mode="Refresh from authoritative state after key actions and server pushes.",
                    risks=lifecycle.get("risks", [])[:4],
                )
            )
        if cards:
            return cards[:6]
        return [
            VariableCard(
                name=block.name,
                variable_type="business state",
                source="Requirement review summary",
                initial_source="Read when entering the block.",
                storage="Pending exact manager/view-model/state container.",
                description=f"Primary state used by {block.name}.",
                modify_points=[f"Update when the player completes {block.name} actions."],
                calculation_rules=[f"Follow the rules defined for {block.name} and refresh after confirmation."],
                use_points=[f"Drive {block.name} flow branching and button availability."],
                display_points=[f"Show in the UI owned by {block.name}."],
                sync_mode="Refresh after key actions and authoritative sync.",
                risks=[f"{block.name} must keep state and display aligned."],
            )
        ]

    def _build_file_changes(self, block: FeatureBlock) -> list[FileChange]:
        suggestions = suggest_files_for_objective(f"{block.name} {block.goal}", self.language)
        changes: list[FileChange] = []

        for path in suggestions.get("modify", []):
            if path and not path.endswith(".py"):
                changes.append(
                    FileChange(
                        path=path,
                        change_status="modify",
                        responsibility=f"Extend legacy logic or presentation owned by {block.name}.",
                    )
                )
        for path in suggestions.get("create", []):
            if path and not path.endswith(".py"):
                changes.append(
                    FileChange(
                        path=path,
                        change_status="create",
                        responsibility=f"Add a focused implementation unit for {block.name}.",
                    )
                )

        if changes:
            return changes[:6]

        fallback: list[FileChange] = [
            FileChange(
                path="候选: 现有业务管理模块",
                change_status="pending-review",
                responsibility=f"Owns the core flow, state, and coordination for {block.name}.",
            )
        ]
        if block.user_visible:
            fallback.append(
                FileChange(
                    path="候选: 现有界面展示模块",
                    change_status="pending-review",
                    responsibility=f"Shows player-visible state, buttons, and feedback for {block.name}.",
                )
            )
        if any(self._is_config_scope(item) for item in block.scope):
            fallback.append(
                FileChange(
                    path="候选: 现有配置/协议模块",
                    change_status="pending-review",
                    responsibility=f"Provides rules, table reads, or request contracts used by {block.name}.",
                )
            )
        return fallback

    def _build_impact(self, block: FeatureBlock) -> ImpactAnalysis:
        impact = ImpactAnalysis()
        for change in block.file_changes:
            path = change.path
            if not path.startswith("候选:") and change.change_status == "create":
                continue
            lowered = path.lower()
            if "界面" in path or "ui" in lowered or "view" in lowered:
                if path not in impact.lua_ui:
                    impact.lua_ui.append(path)
            elif "配置" in path or "config" in lowered or "协议" in path or "protocol" in lowered:
                if path not in impact.config_tables:
                    impact.config_tables.append(path)
            else:
                if path not in impact.lua_logic:
                    impact.lua_logic.append(path)
        for item in block.affected_existing_behavior[:8]:
            if item not in impact.guide_redpoint_telemetry:
                impact.guide_redpoint_telemetry.append(item)
        return impact

    def _build_protocols(
        self,
        block: FeatureBlock,
        lifecycles: list[dict],
    ) -> list[ProtocolRecommendation]:
        changed_variables = [item.get("name", "") for item in lifecycles[:3] if item.get("name")]
        if not changed_variables:
            changed_variables = [card.name for card in block.variable_cards[:2]]
        return [
            ProtocolRecommendation(
                name=f"{block.name} sync contract",
                direction="request + response",
                trigger=f"Triggered when the player enters or commits actions in {block.name}.",
                changed_variables=changed_variables,
                description=f"Keep {block.name} state, button availability, and player-visible results synchronized.",
            )
        ]

    def _business_flow(self, stages: list[StageDecision]) -> str:
        lines = ["flowchart TD"]
        for index, stage in enumerate(stages, start=1):
            lines.append(f'    S{index}["{stage.name}"]')
            if index > 1:
                lines.append(f"    S{index - 1} --> S{index}")
        return "\n".join(lines)

    def _file_structure(self, changes: list[FileChange]) -> str:
        lines = ["graph TD", '    Block["Feature Block"]']
        for index, change in enumerate(changes, start=1):
            lines.append(f'    F{index}["{change.path}"]')
            lines.append(f"    Block --> F{index}")
            for method_index, method in enumerate(change.core_methods[:8], start=1):
                detail = change.core_method_details.get(method, "")
                label = f"{method}\\n{detail[:60]}" if detail else method
                lines.append(f'    F{index}M{method_index}["{label}"]')
                lines.append(f"    F{index} --> F{index}M{method_index}")
        return "\n".join(lines)

    def _variable_sequence(self, cards: list[VariableCard]) -> str:
        lines = [
            "sequenceDiagram",
            "    participant Player as Player",
            "    participant UI as UI",
            "    participant State as State",
        ]
        for card in cards[:4]:
            lines.append(f"    Player->>UI: trigger flow using {card.name}")
            lines.append(f"    UI->>State: read or update {card.name}")
            for modify in card.modify_points[:3]:
                lines.append(f"    State->>State: change {card.name}: {modify}")
            for display in card.display_points[:2]:
                lines.append(f"    State-->>UI: display {card.name}: {display}")
            lines.append(f"    State-->>UI: return latest {card.name}")
        return "\n".join(lines)

    def _risks(self, block: FeatureBlock, lifecycles: list[dict]) -> list[str]:
        risks = [f"{block.name} 的具体代码落点仍需结合项目实际模块确认。"]
        if block.affected_existing_behavior:
            risks.append("该功能会影响已有入口或旧逻辑，需要补充回归测试，确认原有功能不受影响。")
        for lifecycle in lifecycles[:4]:
            for risk in lifecycle.get("risks", [])[:2]:
                if risk not in risks:
                    risks.append(risk)
        return risks[:8]

    def _test_concerns(self, block: FeatureBlock) -> list[TestConcern]:
        concerns = [
            TestConcern(
                "feature",
                f"{block.name} new behavior",
                "Verify the new behavior itself and the player-visible result.",
            )
        ]
        if block.affected_existing_behavior:
            concerns.append(
                TestConcern(
                    "regression",
                    f"{block.name} legacy impact",
                    "Verify old entry points, displays, and triggers still work after the change.",
                )
            )
        return concerns

    def _stage_enter_condition(self, stage_name: str) -> str:
        return f"Enter when the player reaches the business milestone represented by {stage_name}."

    def _stage_exit_condition(self, stage_name: str) -> str:
        return f"Exit when the player completes {stage_name} and the next visible milestone becomes active."

    def _stage_player_signal(self, stage_name: str) -> str:
        return f"UI entry state, button availability, and copy clearly indicate {stage_name}."

    def _variable_type(self, name: str) -> str:
        if any(keyword in name for keyword in ("状态", "阶段", "state", "stage")):
            return "state-machine state"
        if any(keyword in name for keyword in ("次数", "计数", "count", "值", "等级", "level")):
            return "business counter"
        return "business variable"

    def _is_config_scope(self, text: str) -> bool:
        return any(keyword in text for keyword in ("配置", "规则", "表", "协议", "请求", "回包"))

