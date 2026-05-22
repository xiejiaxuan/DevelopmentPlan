"""Task planning logic built around task-manager."""

from __future__ import annotations

import os
import re
import sys
import json
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional

_current_dir = Path(__file__).resolve().parent
_project_root = _current_dir.parents[2]
sys.path.insert(0, str(_project_root))

from analyzer import CodebaseAnalyzer, suggest_files_for_objective
from plan_models import (
    ComplexityAnalysis,
    DiagramSet,
    FileChange,
    ImpactAnalysis,
    Plan,
    PlanDocument,
    ProtocolRecommendation,
    RequirementInput,
    RequirementSource,
    StageDecision,
    Step,
    StructuredRequirement,
    SubTask,
    VariableCard,
)
from plan_writer import PlanWriter
from task_manager import TaskManager


class Planner:
    """Build scope plans, decompose them, and persist tasks into task-manager."""

    COMPLEX_KEYWORDS = ["重构", "架构", "多模块", "跨模块", "系统", "流程", "协议", "文档"]
    MEDIUM_KEYWORDS = ["功能", "界面", "配置", "重铸", "改造", "接入", "注册", "逻辑"]
    TECHNICAL_STATE_KEYWORDS = ["请求", "响应", "等待", "加载", "初始化", "同步", "回调", "拉取", "下发", "缓存"]
    BUSINESS_HINT_KEYWORDS = ["玩家", "界面", "按钮", "入口", "选择", "确认", "保留", "展示", "结算", "领取", "提交", "消耗", "装备", "属性"]
    ACTION_KEYWORDS = ["重铸", "合成", "升级", "打造", "锻造", "强化", "置换", "洗练", "抽取", "领取", "挑战", "购买", "兑换"]
    VARIABLE_PATTERN = re.compile(r"\b[a-z][A-Za-z0-9_]{2,}\b")
    VARIABLE_STOPWORDS = {"docx", "xlsx", "ppt", "pptx", "pdf", "png", "jpg", "jpeg", "pbr", "结果", "状态", "进度", "材料", "次数"}
    CHINESE_VARIABLE_PATTERN = re.compile(r"([\u4e00-\u9fffA-Za-z0-9_]{2,16})(?:条件|状态|值|奖励|结果|内容|入口|流程|次数|等级|积分|材料|装备|属性|配置|数据)")

    def __init__(self, project_path: Optional[str] = None, db_path: Optional[str] = None):
        self.project_path = project_path
        self.db_path = db_path
        self._analyzer: Optional[CodebaseAnalyzer] = None
        self._tm: Optional[TaskManager] = None
        self._plan_writer: Optional[PlanWriter] = None

    @property
    def analyzer(self) -> CodebaseAnalyzer:
        if self._analyzer is None:
            self._analyzer = CodebaseAnalyzer(self.project_path or os.getcwd())
        return self._analyzer

    @property
    def tm(self) -> TaskManager:
        if self._tm is None:
            self._tm = TaskManager(db_path=self.db_path)
        return self._tm

    @property
    def plan_writer(self) -> PlanWriter:
        if self._plan_writer is None:
            self._plan_writer = PlanWriter()
        return self._plan_writer

    def analyze(self, objective: str) -> ComplexityAnalysis:
        lowered = objective.lower()
        if "多个文件" in objective:
            return ComplexityAnalysis("medium", "需求涉及多个文件或界面，应拆成多个子任务。", 6)
        if any(keyword in lowered for keyword in self.COMPLEX_KEYWORDS):
            return ComplexityAnalysis("complex", "需求涉及多模块或较大结构变更，必须先做完整范围规划。", 12)
        if any(keyword in lowered for keyword in self.MEDIUM_KEYWORDS):
            return ComplexityAnalysis("medium", "需求涉及多个文件或界面，应拆成多个子任务。", 6)
        return ComplexityAnalysis("simple", "需求范围较小，可以先形成轻量规划。", 3)

    def build_requirement_input(
        self,
        objective: str,
        *,
        source_type: str = "natural_language",
        title: Optional[str] = None,
        ticket: Optional[str] = None,
        reference: Optional[str] = None,
        raw_requirement: Optional[str] = None,
        business_goal: Optional[str] = None,
        target_project: Optional[str] = None,
        constraints: Optional[List[str]] = None,
        acceptance_signals: Optional[List[str]] = None,
        unknowns: Optional[List[str]] = None,
    ) -> RequirementInput:
        resolved_reference = reference or ""
        resolved_raw = self._resolve_raw_requirement(
            raw_requirement=raw_requirement,
            source_type=source_type,
            reference=resolved_reference,
        )
        stored_reference = self._public_reference(resolved_reference)
        resolved_title = title or self._infer_title_from_source(
            objective=objective,
            raw_requirement=resolved_raw,
            reference=resolved_reference,
            source_type=source_type,
        )
        return RequirementInput(
            source_type=source_type,
            objective=objective,
            title=resolved_title,
            ticket=ticket or "",
            reference=stored_reference,
            raw_requirement=resolved_raw or objective,
            business_goal=business_goal or objective,
            target_project=target_project or "",
            constraints=list(constraints or []),
            acceptance_signals=list(acceptance_signals or []),
            unknowns=list(unknowns or []),
        )

    def _public_reference(self, reference: str) -> str:
        if not reference or "://" in reference:
            return reference
        path = Path(reference)
        if not path.is_absolute():
            return reference
        try:
            return path.resolve().relative_to(_project_root).as_posix()
        except ValueError:
            return path.name

    def split(self, objective: str, **kwargs) -> Plan:
        plan = self.create_scope_plan(objective, **kwargs)
        return self.decompose_scope_plan(plan, confirmed=True)

    def create_scope_plan(self, objective: str, **kwargs) -> Plan:
        requirement = self.build_requirement_input(objective, **kwargs)
        complexity = self._analyze_requirement(requirement)
        files = self._suggest_files_for_requirement(requirement)
        document = self._build_plan_document(requirement, files)
        return Plan(
            objective=objective,
            complexity=complexity.complexity,
            reasoning=complexity.reasoning,
            files=files,
            subtasks=[],
            total_steps=0,
            requirement_input=requirement,
            requirement_source=RequirementSource(
                source_type=requirement.source_type,
                reference=requirement.reference or requirement.ticket,
                title=requirement.title,
                raw_requirement=requirement.raw_requirement,
            ),
            document=document,
            confirmation_required=True,
            confirmed=False,
            stage="scope_planned",
        )

    def decompose_scope_plan(self, scope_plan: Plan, *, confirmed: bool = False) -> Plan:
        if not confirmed:
            scope_plan.stage = "awaiting_confirmation"
            scope_plan.confirmed = False
            return scope_plan
        if scope_plan.document is None or scope_plan.requirement_input is None:
            raise ValueError("Scope plan is missing requirement information.")
        validation = self.validate_scope_plan(scope_plan)
        if not validation["valid"]:
            raise ValueError("Scope plan validation failed: " + "; ".join(validation["errors"]))
        subtasks = self._create_subtasks(scope_plan.requirement_input, scope_plan.document, scope_plan.files)
        scope_plan.subtasks = subtasks
        scope_plan.total_steps = sum(len(item.steps) for item in subtasks)
        scope_plan.confirmed = True
        scope_plan.stage = "tasks_decomposed"
        return scope_plan

    def save_scope_plan(self, plan: Plan, output_dir: Optional[str] = None) -> dict[str, str]:
        return self.plan_writer.save(plan, output_dir=output_dir)

    def load_scope_plan(self, json_path: str) -> Plan:
        return self.plan_writer.load(json_path)

    def render_plan(self, json_path: str, output_dir: Optional[str] = None) -> dict[str, str]:
        plan = self.load_scope_plan(json_path)
        return self.save_scope_plan(plan, output_dir=output_dir)

    def build_agent_context(self, objective: str, **kwargs) -> dict[str, Any]:
        requirement = self.build_requirement_input(objective, **kwargs)
        return {
            "schema_version": "task-plan.agent-context.v1",
            "workflow": {
                "script_responsibility": [
                    "Parse source documents into stable text and metadata.",
                    "Persist and render the final plan.json into markdown/html/json artifacts.",
                ],
                "agent_responsibility": [
                    "Understand the requirement semantics.",
                    "Merge duplicate or overly granular source nodes.",
                    "Generate the plan.json data source for user review.",
                ],
                "review_artifact": "plan.html",
            },
            "requirement_input": requirement.to_dict(),
            "source_context": {
                "format": self._source_context_format(requirement.reference),
                "title": requirement.title,
                "reference": requirement.reference,
                "raw_requirement": requirement.raw_requirement,
            },
            "output_contract": {
                "data_source": "plan.json",
                "root_type": "Plan",
                "required_top_level_fields": [
                    "objective",
                    "complexity",
                    "reasoning",
                    "files",
                    "requirement_input",
                    "requirement_source",
                    "document",
                    "confirmation_required",
                    "confirmed",
                    "stage",
                ],
                "required_document_sections": [
                    "feature_goal",
                    "business_goal",
                    "structured_requirement",
                    "stage_decisions",
                    "variable_cards",
                    "impact_analysis",
                    "protocol_recommendations",
                    "file_changes",
                    "diagrams",
                    "risks",
                    "open_questions",
                    "default_assumptions",
                ],
            },
            "agent_rules": [
                "Do not copy the source tree directly into explicit_requirements.",
                "Write only reusable rules to SKILL.md; requirement-specific facts belong in plan.json.",
                "Business stages must be player-visible gameplay or availability changes, not requests, callbacks, validation, or one-off navigation.",
                "Use open_questions for gaps that affect implementation decisions.",
                "Use default_assumptions for assumptions needed to make the review artifact concrete.",
            ],
        }

    def validate_scope_plan(self, plan: Plan) -> dict[str, object]:
        errors: list[str] = []
        if not plan.objective.strip():
            errors.append("missing objective")
        if not plan.requirement_input:
            errors.append("missing requirement_input")
        if not plan.document:
            errors.append("missing document")
            return {"valid": not errors, "errors": errors}
        doc = plan.document
        if not doc.feature_goal:
            errors.append("missing feature_goal")
        if not doc.structured_requirement.explicit_requirements:
            errors.append("missing explicit requirements")
        if not doc.stage_decisions:
            errors.append("missing stage decisions")
        if not doc.file_changes:
            errors.append("missing file changes")
        if not doc.diagrams.business_flow:
            errors.append("missing business flow diagram")
        if not doc.diagrams.file_structure:
            errors.append("missing file structure diagram")
        if not doc.diagrams.variable_sequence:
            errors.append("missing variable sequence diagram")
        return {"valid": not errors, "errors": errors}

    def confirm_scope_plan(
        self,
        json_path: str,
        *,
        save: bool = False,
        output_dir: Optional[str] = None,
    ) -> tuple[Plan, Optional[dict[str, str]]]:
        plan = self.load_scope_plan(json_path)
        plan = self.decompose_scope_plan(plan, confirmed=True)
        paths = self.save_scope_plan(plan, output_dir=output_dir) if save else None
        return plan, paths

    def apply_plan(self, json_path: str, *, project: Optional[str] = None) -> dict[str, Any]:
        plan = self.load_scope_plan(json_path)
        if not plan.confirmed:
            raise ValueError("Plan must be confirmed by the user before it can be applied to task-manager.")
        requirement = plan.requirement_input
        document = plan.document
        if requirement is None or document is None:
            raise ValueError("Plan missing requirement or document.")
        task = self.tm.create_task(
            requirement.business_goal or requirement.objective,
            project or requirement.target_project or None,
            title=requirement.title or requirement.objective,
            ticket=requirement.ticket or None,
            project_path=self.project_path,
            context={
                "requirement_input": requirement.to_dict(),
                "plan_document": document.to_dict(),
                "plan_doc_path": plan.plan_doc_path,
                "plan_state_path": plan.plan_json_path or json_path,
            },
            metadata={"source_type": requirement.source_type},
        )
        task_id = task["task_id"]
        for subtask in plan.subtasks:
            self.tm.add_subtask(
                task_id,
                subtask.objective,
                subtask.acceptance,
                subtask.unit_type,
                title=subtask.title,
                files=subtask.files,
                steps=[step.to_dict() for step in subtask.steps],
                requirement_slice=subtask.requirement_slice,
                scope=subtask.scope,
                constraints=subtask.constraints,
                requirement_refs=subtask.requirement_refs,
            )
        return {
            "task_id": task_id,
            "complexity": plan.complexity,
            "subtask_count": len(plan.subtasks),
            "total_steps": plan.total_steps,
            "plan_state_path": plan.plan_json_path or json_path,
            "plan": plan,
        }

    def plan(self, objective: str, *, project: Optional[str] = None, **kwargs) -> dict[str, Any]:
        scope_plan = self.create_scope_plan(objective, **kwargs)
        paths = self.save_scope_plan(scope_plan)
        return {
            "complexity": scope_plan.complexity,
            "plan_paths": paths,
            "plan": scope_plan,
            "requires_review": True,
            "message": "Plan generated for user review. Run confirm after approval, then apply to task-manager.",
        }

    def _analyze_requirement(self, requirement: RequirementInput) -> ComplexityAnalysis:
        text = f"{requirement.objective}\n{requirement.title}\n{requirement.raw_requirement}"
        if len(text) > 2000 or self._is_equip_reforge_requirement(text):
            return ComplexityAnalysis("complex", "需求文档包含完整玩法流转、变量与多文件改动，需要输出完整技术方案图。", 14)
        return self.analyze(requirement.objective)

    def _build_plan_document(
        self,
        requirement: RequirementInput,
        files: Dict[str, List[str]],
    ) -> PlanDocument:
        text = f"{requirement.title}\n{requirement.objective}\n{requirement.raw_requirement}"
        if self._is_equip_reforge_requirement(text):
            return self._build_equip_reforge_document(requirement)
        return self._build_generic_document(requirement, files)

    def _build_generic_document(self, requirement: RequirementInput, files: Dict[str, List[str]]) -> PlanDocument:
        raw_text = requirement.raw_requirement or requirement.objective
        explicit_requirements = self._extract_requirement_lines(raw_text)
        if requirement.objective and requirement.objective not in explicit_requirements:
            explicit_requirements.insert(0, requirement.objective)
        file_changes = []
        for path in files.get("create", []):
            file_changes.append(FileChange(path=path, change_status="新增", responsibility="新增实现文件。"))
        for path in files.get("modify", []):
            file_changes.append(FileChange(path=path, change_status="修改", responsibility="既有实现文件，需要按需求扩展。"))
        structured = StructuredRequirement(
            explicit_requirements=explicit_requirements,
            inferred_requirements=["业务阶段应只保留玩家可感知的界面、规则或功能变化。"],
            unclear_requirements=list(requirement.unknowns),
            open_questions=list(requirement.unknowns),
            default_assumptions=["当前范围基于需求文本和项目结构推断。"],
        )
        stage_decisions = self._classify_business_stages(
            raw_text,
            primary_text=f"{requirement.title}\n{requirement.objective}",
        )
        variable_cards = self._build_variable_cards(raw_text)
        diagrams = DiagramSet(
            business_flow=self._build_business_flow_diagram(stage_decisions),
            file_structure="\n".join(["```mermaid", "classDiagram", '    class RequirementScope {', '      +实现目标()', "    }", "```"]),
            variable_sequence=self._build_variable_sequence_diagram(variable_cards),
        )
        return PlanDocument(
            feature_goal=requirement.title or requirement.objective,
            business_goal=requirement.business_goal or requirement.objective,
            trigger_entry="待确认",
            structured_requirement=structured,
            stage_decisions=stage_decisions,
            variable_cards=variable_cards,
            impact_analysis=ImpactAnalysis(lua_logic=files.get("modify", []), guide_redpoint_telemetry=["待确认"]),
            protocol_recommendations=self._build_protocol_recommendations(
                raw_text,
                variable_cards,
                main_submit_trigger="玩家在主界面执行主操作并提交时发送。",
                confirm_trigger="玩家在结果确认阶段提交最终选择时发送。",
                init_trigger="进入游戏或进入系统前由服务端主动同步初始状态。",
            ),
            file_changes=file_changes,
            diagrams=diagrams,
            risks=["需求信息仍较少，文件级字段和方法需要在正式开发前补齐。"],
            open_questions=list(requirement.unknowns),
            default_assumptions=["当前结果仅作为轻量规划基线。"],
        )

    def _build_equip_reforge_document(self, requirement: RequirementInput) -> PlanDocument:
        raw_text = requirement.raw_requirement or requirement.objective
        stage_decisions = self._classify_business_stages(raw_text)
        variable_cards = [
            VariableCard(
                name="blessingValue",
                variable_type="核心变量",
                source="服务端返回 + 客户端展示",
                initial_source="进入游戏时由服务器推送初始值",
                storage="EquipRecastMgr.lua",
                modify_points=["进入重铸主界面时读取", "重铸响应返回后刷新", "结果确认后按最终状态重刷"],
                calculation_rules=["祝福值增减规则以配置表和服务端响应为准", "客户端只负责读取、显示和刷新"],
                use_points=["驱动重铸阶段性规则判断", "驱动主界面和结果界面的展示提示"],
                display_points=["UIEquipRecastView.lua", "UIEquipRecastSelectView.lua"],
                sync_mode="服务端驱动，客户端响应后刷新",
                risks=["如果 blessingValue 未及时刷新，界面展示会与真实状态不一致"],
            ),
            VariableCard(
                name="pendingResult",
                variable_type="核心变量",
                source="重铸请求响应",
                initial_source="空值",
                storage="EquipRecastMgr.lua",
                modify_points=["重铸响应返回时写入", "结果确认后清空", "退出流程时按规则决定是否清理"],
                calculation_rules=["结果内容来自服务端返回", "客户端只负责暂存和确认流程"],
                use_points=["结果选择界面对比旧结果与新结果", "确认最终保留结果时读取"],
                display_points=["UIEquipRecastSelectView.lua"],
                sync_mode="服务端返回结果，客户端暂存",
                risks=["如果 pendingResult 清理策略不明确，可能导致重入时残留旧结果"],
            ),
            VariableCard(
                name="selectedEquip",
                variable_type="业务变量",
                source="玩家在主界面选择",
                initial_source="空值",
                storage="UIEquipRecastView.lua -> EquipRecastMgr.lua",
                modify_points=["玩家选中目标暗金装备时写入", "提交重铸后用于请求参数", "离开流程时清空"],
                calculation_rules=["必须满足重铸可用条件，不能直接对非法目标发起请求"],
                use_points=["驱动主界面属性预览", "作为重铸请求的核心输入参数"],
                display_points=["UIEquipRecastView.lua"],
                sync_mode="客户端选择后写入 Mgr",
                risks=["如果 selectedEquip 与界面选中状态不同步，会导致错误请求或错误预览"],
            ),
        ]

        structured = StructuredRequirement(
            explicit_requirements=[
                "存在暗金装备重铸玩法。",
                "存在明确入口，位于主界面合成链路下。",
                "存在主重铸界面与结果选择界面。",
                "重铸过程中存在祝福值。",
                "需要消耗暗金装备、分离器、材料或高图。",
            ],
            inferred_requirements=[
                "应优先在现有 EquipRecast 模块上扩展，而不是新起一套实现。",
                "只把玩家可明显感知的界面与规则变化定义为业务阶段。",
                "祝福值属于核心变量，必须单独建模。",
                "配置表读取默认收敛在 EquipRecastMgr 中，由界面消费整理后的状态与结果。",
            ],
            unclear_requirements=[
                "是否需要新增引导、红点和埋点。",
                "结果界面暂存策略是否完全由服务端驱动。",
            ],
            open_questions=[
                "结果未确认前退出界面时，是否允许保留待确认结果？",
                "重铸入口是否只保留在合成页，还是要在其他装备入口复用？",
                "祝福值变化是否完全由服务端返回，还是允许客户端预计算显示？",
            ],
            default_assumptions=[
                "现有 EquipRecast 相关 Lua 文件和界面 prefab 是本次功能的主承载点。",
                "本轮范围以客户端表现、交互和本地规则校验为主，不重新设计协议。",
                "除非功能极小且只有单界面，否则界面层不直接读取配置表。",
            ],
        )
        impact = ImpactAnalysis(
            lua_ui=[
                "UIEquipRecastView.lua",
                "UIEquipRecastSelectView.lua",
                "UIEquipRecastViewHorizontal.prefab",
                "UIEquipRecastSelectViewHorizontal.prefab",
            ],
            lua_logic=["EquipRecastMgr.lua", "EventID.lua", "FunctionDef.lua"],
            config_tables=[
                "CsvEquipConstantConfig.lua",
                "CsvEquipRecastAttribute.lua",
                "CsvEquipRecastWish.lua",
                "CsvUIConfig.lua",
            ],
            assets=["EquipRecast 相关 prefab 与资源"],
            protocols=["重铸请求/响应协议", "结果确认协议（待确认）"],
            guide_redpoint_telemetry=["待确认是否接入引导、红点、埋点"],
        )
        file_changes = [
            FileChange(
                path="Assets/Game/LuaScripts/Logic/EquipRecast/EquipRecastMgr.lua",
                change_status="修改",
                responsibility="重铸状态中心，负责流程状态、祝福值、待确认结果、请求响应，以及配置表聚合读取。",
                core_fields=["blessingValue", "selectedEquip", "selectedMaterials", "pendingResult"],
                core_field_details={
                    "blessingValue": "记录当前祝福值，用于驱动主界面与结果界面的展示和规则判断。",
                    "selectedEquip": "记录当前被重铸的暗金装备，作为请求参数和界面展示源。",
                    "selectedMaterials": "记录当前已选择的重铸材料和高图，决定提交条件与消耗展示。",
                    "pendingResult": "暂存重铸返回的新结果，等待结果界面做保留确认。",
                },
                core_methods=["LoadReforgeConfigs", "SendReforgeRequest", "HandleReforgeResponse", "ConfirmResult"],
                core_method_details={
                    "LoadReforgeConfigs": "集中读取重铸相关配置表并整理为界面可消费的数据结构。",
                    "SendReforgeRequest": "组装当前装备、材料和图纸信息并发起重铸请求。",
                    "HandleReforgeResponse": "处理服务端返回的重铸结果，同步祝福值并写入待确认结果。",
                    "ConfirmResult": "提交保留旧属性或保留新属性的最终选择，并在完成后收口状态。",
                },
                dependencies=["EventID.lua", "CsvEquipConstantConfig.lua", "CsvEquipRecastWish.lua"],
            ),
            FileChange(
                path="Assets/Game/LuaScripts/GUI/MainInterface/Homeland/EquipRecast/UIEquipRecastView.lua",
                change_status="修改",
                responsibility="主界面，负责装备与材料输入、预览刷新和提交重铸。",
                core_fields=["selectedEquip", "selectedMaterials", "selectedBlueprint", "blessingValue"],
                core_field_details={
                    "selectedEquip": "界面当前展示的目标装备，用于控制可提交状态和属性预览。",
                    "selectedMaterials": "界面当前展示的材料集合，用于展示消耗槽和校验是否满足提交条件。",
                    "selectedBlueprint": "界面中选中的高图或附加材料入口状态，用于预览最终提交参数。",
                    "blessingValue": "从 Mgr 读取后展示在主界面上的祝福值，不在界面内直接计算。",
                },
                core_methods=["RefreshInputs", "RefreshPreview", "OnClickSubmit", "RefreshBlessingDisplay"],
                core_method_details={
                    "RefreshInputs": "根据当前选择刷新装备槽、材料槽和按钮可用状态。",
                    "RefreshPreview": "刷新重铸前后的预览信息和成本显示。",
                    "OnClickSubmit": "执行提交前校验，并将参数交给 Mgr 发起请求。",
                    "RefreshBlessingDisplay": "从 Mgr 读取最新祝福值并刷新主界面文案。",
                },
                dependencies=["EquipRecastMgr.lua", "CsvUIConfig.lua"],
            ),
            FileChange(
                path="Assets/Game/LuaScripts/GUI/MainInterface/Homeland/EquipRecast/UIEquipRecastSelectView.lua",
                change_status="修改",
                responsibility="结果界面，负责展示对比结果并确认保留方案。",
                core_fields=["pendingResult", "resultChoice", "blessingValue"],
                core_field_details={
                    "pendingResult": "当前等待玩家确认的新属性结果，用于新旧属性对比展示。",
                    "resultChoice": "记录玩家选择保留旧属性还是新属性，作为最终确认输入。",
                    "blessingValue": "展示重铸后最新祝福值，统一从 Mgr 读取。",
                },
                core_methods=["RefreshResultCompare", "OnClickKeepOld", "OnClickKeepNew", "OnClickConfirm"],
                core_method_details={
                    "RefreshResultCompare": "刷新旧属性与新属性对比视图，并展示当前待确认结果。",
                    "OnClickKeepOld": "切换结果选择为保留旧属性。",
                    "OnClickKeepNew": "切换结果选择为保留新属性。",
                    "OnClickConfirm": "把结果选择提交给 Mgr 做最终确认和状态收口。",
                },
                dependencies=["EquipRecastMgr.lua", "CsvUIConfig.lua"],
            ),
        ]
        diagrams = DiagramSet(
            business_flow=self._build_business_flow_diagram(stage_decisions),
            file_structure="\n".join(
                [
                    "```mermaid",
                    "classDiagram",
                    '    class EquipRecastMgr_lua {',
                    '      +blessingValue 祝福值状态',
                    '      +selectedEquip 当前目标装备',
                    '      +selectedMaterials 当前消耗材料',
                    '      +pendingResult 待确认重铸结果',
                    '      +LoadReforgeConfigs() 读取并整理重铸配置',
                    '      +SendReforgeRequest() 发起重铸请求',
                    '      +HandleReforgeResponse() 写入结果并刷新状态',
                    '      +ConfirmResult() 提交最终保留选择',
                    '    }',
                    '    class UIEquipRecastView_lua {',
                    '      +selectedEquip 当前界面选中装备',
                    '      +selectedMaterials 当前界面选中材料',
                    '      +selectedBlueprint 当前界面选中高图',
                    '      +RefreshInputs() 刷新输入槽状态',
                    '      +RefreshPreview() 刷新属性与消耗预览',
                    '      +OnClickSubmit() 执行提交校验并送出请求',
                    '    }',
                    '    class UIEquipRecastSelectView_lua {',
                    '      +pendingResult 当前待确认结果',
                    '      +resultChoice 当前保留选项',
                    '      +RefreshResultCompare() 刷新新旧属性对比',
                    '      +OnClickKeepOld() 选择保留旧属性',
                    '      +OnClickKeepNew() 选择保留新属性',
                    '    }',
                    "    UIEquipRecastView_lua --> EquipRecastMgr_lua",
                    "    UIEquipRecastSelectView_lua --> EquipRecastMgr_lua",
                    "```",
                ]
            ),
            variable_sequence="\n".join(
                [
                    "```mermaid",
                    "sequenceDiagram",
                    "    participant MainView as UIEquipRecastView.lua",
                    "    participant Manager as EquipRecastMgr.lua",
                    "    participant Server as Server",
                    "    participant ResultView as UIEquipRecastSelectView.lua",
                    "    MainView->>Manager: 提交 selectedEquip / selectedMaterials / selectedBlueprint",
                    "    Manager->>Manager: 读取重铸配置并校验提交条件",
                    "    Manager->>Server: SendReforgeRequest()",
                    "    Server-->>Manager: 返回 blessingValue + pendingResult",
                    "    Manager->>Manager: 刷新 blessingValue",
                    "    Manager->>Manager: 写入 pendingResult",
                    "    Manager->>ResultView: 打开结果界面并传入 pendingResult",
                    "    ResultView->>Manager: 提交 resultChoice",
                    "    Manager->>Manager: ConfirmResult() 后清理 pendingResult",
                    "    Manager->>MainView: 回刷主界面 blessingValue 与装备状态",
                    "```",
                ]
            ),
        )
        return PlanDocument(
            feature_goal=requirement.title or requirement.objective,
            business_goal="客户端完整支持暗金装备重铸流程，并覆盖核心变量生命周期闭环。",
            trigger_entry="主界面 -> 合成 -> 暗金重铸",
            structured_requirement=structured,
            stage_decisions=stage_decisions,
            variable_cards=variable_cards,
            impact_analysis=impact,
            protocol_recommendations=self._build_protocol_recommendations(
                raw_text,
                variable_cards,
                main_submit_trigger="玩家在 UIEquipRecastView.lua 点击确认重铸时发送。",
                confirm_trigger="玩家在 UIEquipRecastSelectView.lua 选择保留方案并确认时发送。",
                init_trigger="进入游戏时由服务端主动推送当前祝福值等初始状态。",
            ),
            file_changes=file_changes,
            diagrams=diagrams,
            risks=[
                "如果穿戴中装备限制处理不完整，客户端行为会偏离策划规则。",
                "如果祝福值刷新与结果界面时序错位，会出现显示和真实状态不一致。",
                "如果 pendingResult 清理策略不明确，可能导致重入时残留旧结果。",
            ],
            open_questions=structured.open_questions,
            default_assumptions=structured.default_assumptions,
        )

    def _create_subtasks(
        self,
        requirement: RequirementInput,
        document: PlanDocument,
        files: Dict[str, List[str]],
    ) -> List[SubTask]:
        return [
            self._make_subtask(
                title="阶段与变量校对",
                objective="按技术方案核对业务阶段与核心变量生命周期。",
                acceptance="阶段划分、变量卡片和风险点已与需求方案一致。",
                unit_type="debug-rootcause",
                files={"modify": [item.path for item in document.file_changes if item.change_status in {"修改", "复用"}]},
                refs=["plan.structured_requirement", "plan.stage_decisions", "plan.variable_cards"],
                write_code=False,
                feature=document.feature_goal,
            ),
            self._make_subtask(
                title="主流程开发",
                objective="完成主界面、状态中心和配置接入的核心开发。",
                acceptance="主流程可运行，入口、输入、提交、响应处理已打通。",
                unit_type="code-develop",
                files={"modify": [item.path for item in document.file_changes[:6]]},
                refs=["plan.file_changes", "plan.diagrams.file_structure"],
                write_code=True,
                feature=document.feature_goal,
            ),
            self._make_subtask(
                title="结果与变量收口",
                objective="完成结果确认界面、核心变量刷新和待确认结果清理逻辑。",
                acceptance="结果选择和关键变量生命周期完整闭环。",
                unit_type="code-develop",
                files={"modify": [item.path for item in document.file_changes[1:]]},
                refs=["plan.variable_cards", "plan.diagrams.variable_sequence"],
                write_code=True,
                feature=document.feature_goal,
            ),
            self._make_subtask(
                title="方案检视",
                objective="按技术方案图检视文件职责、变量逻辑和遗漏项。",
                acceptance="风险、待确认项和残留缺口已记录。",
                unit_type="code-review",
                files={"modify": [item.path for item in document.file_changes]},
                refs=["plan.risks", "plan.open_questions", "plan.diagrams.business_flow"],
                write_code=False,
                feature=document.feature_goal,
            ),
        ]

    def _make_subtask(
        self,
        *,
        title: str,
        objective: str,
        acceptance: str,
        unit_type: str,
        files: Dict[str, List[str]],
        refs: List[str],
        write_code: bool,
        feature: str,
    ) -> SubTask:
        return SubTask(
            title=title,
            objective=objective,
            acceptance=acceptance,
            unit_type=unit_type,
            files=files,
            steps=[
                Step(1, "read", "阅读当前步骤涉及的技术方案图和文件职责。"),
                Step(2, "execute", "执行当前步骤的核心改动或校对。"),
                Step(3, "verify", "核对结果是否与当前步骤的验收条件一致。"),
            ],
            requirement_slice={"feature": feature, "goal": objective},
            scope={"files": files.get("modify", []) + files.get("create", [])},
            constraints={"can_write_code": write_code},
            requirement_refs=refs,
        )

    def _suggest_files_for_requirement(self, requirement: RequirementInput) -> Dict[str, List[str]]:
        text = f"{requirement.title}\n{requirement.objective}\n{requirement.raw_requirement}"
        if self._is_equip_reforge_requirement(text):
            return {
                "create": [],
                "modify": [
                    "Assets/Game/LuaScripts/Logic/EquipRecast/EquipRecastMgr.lua",
                    "Assets/Game/LuaScripts/GUI/MainInterface/Homeland/EquipRecast/UIEquipRecastView.lua",
                    "Assets/Game/LuaScripts/GUI/MainInterface/Homeland/EquipRecast/UIEquipRecastSelectView.lua",
                    "Assets/Game/LuaScripts/Const/EventID.lua",
                    "Assets/Game/LuaScripts/Const/FunctionDef.lua",
                    "Assets/Game/LuaScripts/CSV/Equip/CsvEquipConstantConfig.lua",
                    "Assets/Game/LuaScripts/CSV/Equip/CsvEquipRecastAttribute.lua",
                    "Assets/Game/LuaScripts/CSV/Equip/CsvEquipRecastWish.lua",
                    "Assets/Game/LuaScripts/CSV/CsvUIConfig.lua",
                ],
            }
        language = self.analyzer.detect_language() or "Python"
        return suggest_files_for_objective(requirement.objective, language)

    def _is_equip_reforge_requirement(self, text: str) -> bool:
        return any(keyword in text for keyword in ["重铸", "暗金分离器", "EquipRecast"])

    def _classify_business_stages(self, text: str, primary_text: Optional[str] = None) -> List[StageDecision]:
        main_action = self._infer_main_action(primary_text or "") or self._infer_main_action(text)
        stages: List[StageDecision] = [
            StageDecision(self._idle_stage_name(main_action), "业务阶段", True, "玩家尚未进入主要操作流程，界面与规则保持初始状态。")
        ]
        execution_keywords = ["选择", "消耗", "提交", "装备", "材料"]
        if main_action:
            execution_keywords.append(main_action)
        if any(keyword in text for keyword in execution_keywords):
            stages.append(
                StageDecision(self._execution_stage_name(main_action, text), "业务阶段", True, "玩家执行主要功能操作，界面与可操作项发生明显变化。")
            )
        if any(keyword in text for keyword in ["确认", "保留", "结算", "领取", "结果", "属性"]):
            stages.append(
                StageDecision(self._confirm_stage_name(text), "业务阶段", True, "玩家对结果做最终确认或保留决定，属于独立玩法结果阶段。")
            )
        seen: set[str] = set()
        normalized: list[StageDecision] = []
        for stage in stages:
            if stage.name not in seen and not any(word in stage.name for word in self.TECHNICAL_STATE_KEYWORDS):
                normalized.append(stage)
                seen.add(stage.name)
        return normalized or [StageDecision("实现需求目标", "业务阶段", True, "需求范围较小，直接作为唯一主流程阶段。")]

    def _build_variable_cards(self, text: str) -> List[VariableCard]:
        candidates: list[str] = []
        for identifier in self.VARIABLE_PATTERN.findall(text):
            if identifier.lower() in self.VARIABLE_STOPWORDS:
                continue
            if identifier not in candidates:
                candidates.append(identifier)
        for noun in self.CHINESE_VARIABLE_PATTERN.findall(text):
            noun = noun.strip()
            if noun and noun not in self.VARIABLE_STOPWORDS and noun not in candidates:
                candidates.append(noun)
        cards: list[VariableCard] = []
        for name in candidates[:6]:
            cards.append(
                VariableCard(
                    name=name,
                    variable_type=self._variable_type(name),
                    source=self._infer_variable_source(text, name),
                    initial_source=self._infer_variable_initial_source(text, name),
                    storage=self._infer_variable_storage(text),
                    modify_points=self._infer_variable_modify_points(text, name),
                    calculation_rules=self._infer_variable_rules(text, name),
                    use_points=self._infer_variable_use_points(text, name),
                    display_points=self._infer_variable_display_points(text, name),
                    sync_mode=self._infer_variable_sync_mode(text, name),
                    risks=self._infer_variable_risks(text, name),
                )
            )
        return cards

    def _extract_requirement_lines(self, text: str) -> List[str]:
        lines: list[str] = []
        for raw_line in text.splitlines():
            line = raw_line.strip().strip("-*#> \t")
            if not line:
                continue
            if line not in lines:
                lines.append(line)
            if len(lines) >= 20:
                break
        return lines

    def _build_business_flow_diagram(self, stages: List[StageDecision]) -> str:
        if not stages:
            return ""
        lines = ["```mermaid", "flowchart TD"]
        node_ids = []
        for idx, stage in enumerate(stages):
            node_id = chr(ord("A") + idx)
            node_ids.append(node_id)
            lines.append(f'    {node_id}["{stage.name}"]')
        for idx in range(len(node_ids) - 1):
            lines.append(f"    {node_ids[idx]} --> {node_ids[idx + 1]}")
        if len(node_ids) > 1:
            lines.append(f"    {node_ids[-1]} --> {node_ids[0]}")
        lines.append("```")
        return "\n".join(lines)

    def _build_variable_sequence_diagram(self, cards: List[VariableCard]) -> str:
        lines = ["```mermaid", "sequenceDiagram", "    participant UI as UI", "    participant Manager as Manager", "    participant Server as Server"]
        if not cards:
            lines.extend(["    UI->>Manager: 触发功能流程", "    Manager->>UI: 刷新界面状态", "```"])
            return "\n".join(lines)
        card = cards[0]
        lines.extend(
            [
                f"    UI->>Manager: 触发与 {card.name} 相关的主流程",
                f"    Manager->>Server: 请求或提交 {card.name} 变化",
                f"    Server-->>Manager: 返回最新 {card.name}",
                f"    Manager->>Manager: 更新 {card.name}",
                f"    Manager->>UI: 刷新 {card.name} 相关展示",
                "```",
            ]
        )
        return "\n".join(lines)

    def _build_protocol_recommendations(
        self,
        text: str,
        variable_cards: List[VariableCard],
        *,
        main_submit_trigger: str,
        confirm_trigger: str,
        init_trigger: str,
    ) -> List[ProtocolRecommendation]:
        variable_names = [card.name for card in variable_cards]
        init_variables = [name for name in variable_names if name.endswith("Value") or "值" in name or "Result" in name or "结果" in name]
        if not init_variables:
            init_variables = variable_names[:2]

        recommendations = [
            ProtocolRecommendation(
                name="",
                direction="仅回包",
                trigger=init_trigger,
                changed_variables=init_variables,
                description="用于在客户端建立初始状态，避免玩家进入功能前使用到旧值或空值。",
            ),
            ProtocolRecommendation(
                name="",
                direction="请求 + 回包",
                trigger=main_submit_trigger,
                changed_variables=variable_names,
                description="提交主流程操作参数，并在回包中同步本次操作产生的关键状态变化。",
            ),
        ]
        if any(keyword in text for keyword in ["确认", "保留", "结果", "属性"]):
            recommendations.append(
                ProtocolRecommendation(
                    name="",
                    direction="请求 + 回包",
                    trigger=confirm_trigger,
                    changed_variables=[name for name in variable_names if "Result" in name or "结果" in name or name.endswith("Value") or "值" in name],
                    description="在结果确认阶段提交最终选择，并在回包后收口待确认状态。",
                )
            )
        return recommendations

    def _infer_main_action(self, text: str) -> str:
        for keyword in self.ACTION_KEYWORDS:
            if keyword in text:
                return keyword
        return ""

    def _idle_stage_name(self, action: str) -> str:
        return f"未{action}" if action and action != "操作" else "未开始"

    def _execution_stage_name(self, action: str, text: str) -> str:
        if "界面" in text and action != "操作":
            return f"{action}流程"
        return f"执行{action}" if action else "执行主要流程"

    def _confirm_stage_name(self, text: str) -> str:
        if "保留" in text and "属性" in text:
            return "选择或保留属性"
        if "结果" in text:
            return "确认结果"
        return "结果确认"

    def _variable_type(self, name: str) -> str:
        if name.endswith("Value") or "值" in name or "积分" in name:
            return "核心变量"
        if name.endswith("State") or "状态" in name:
            return "状态变量"
        if "Result" in name or "结果" in name:
            return "核心变量"
        return "业务变量"

    def _infer_variable_source(self, text: str, name: str) -> str:
        if "服务端" in text or "返回" in text:
            return "服务端返回 + 客户端展示"
        if "配置" in text:
            return "配置表 + 客户端状态"
        return f"业务流程中的 {name} 相关输入或状态"

    def _infer_variable_initial_source(self, text: str, name: str) -> str:
        if "进入游戏" in text or "初始状态" in text or "推送" in text:
            if name.endswith("Value") or "值" in name or "状态" in name:
                return "服务器推送"
        if "配置" in text and ("Value" not in name and "结果" not in name and "Result" not in name):
            return "配置表"
        if "选择" in text or "输入" in text:
            return "空值"
        return "待确认"

    def _infer_variable_storage(self, text: str) -> str:
        if "Mgr" in text or "Manager" in text or "管理" in text:
            return "Manager / Mgr"
        return "待确认具体承载模块"

    def _infer_variable_modify_points(self, text: str, name: str) -> List[str]:
        points = []
        if any(word in text for word in ["进入", "打开"]):
            points.append(f"进入流程时初始化 {name}")
        if any(word in text for word in ["提交", "请求", "操作"]):
            points.append(f"执行主操作时更新 {name}")
        if any(word in text for word in ["确认", "保留", "结算", "领取"]):
            points.append(f"结果确认或收口时刷新 {name}")
        return points or [f"按业务流程节点更新 {name}"]

    def _infer_variable_rules(self, text: str, name: str) -> List[str]:
        if "配置" in text:
            return [f"{name} 的计算或分段规则以配置表和服务端结果为准"]
        return [f"{name} 的变化规则需按需求文档进一步确认"]

    def _infer_variable_use_points(self, text: str, name: str) -> List[str]:
        uses = [f"驱动与 {name} 相关的规则判断"]
        if any(word in text for word in ["界面", "展示"]):
            uses.append(f"驱动界面对 {name} 的展示")
        return uses

    def _infer_variable_display_points(self, text: str, name: str) -> List[str]:
        if "界面" in text:
            return [f"相关主界面展示 {name}", f"相关结果界面展示 {name}"]
        return [f"待确认 {name} 的具体展示位置"]

    def _infer_variable_sync_mode(self, text: str, name: str) -> str:
        if "服务端" in text or "响应" in text:
            return "服务端驱动，客户端响应后刷新"
        if "配置" in text:
            return "客户端读取配置后更新"
        return f"{name} 的同步方式待确认"

    def _infer_variable_risks(self, text: str, name: str) -> List[str]:
        return [f"如果 {name} 未及时刷新，可能导致界面显示和真实状态不一致"]

    def _resolve_raw_requirement(
        self,
        *,
        raw_requirement: Optional[str],
        source_type: str,
        reference: str,
    ) -> str:
        if raw_requirement:
            return raw_requirement
        if source_type != "document" or not reference:
            return ""
        path = Path(reference)
        if not path.exists():
            return ""
        if path.suffix.lower() == ".docx":
            return self._read_docx_text(path)
        if path.suffix.lower() == ".xmind":
            return self._read_xmind_text(path)
        return path.read_text(encoding="utf-8")

    def _source_context_format(self, reference: str) -> str:
        suffix = Path(reference).suffix.lower() if reference else ""
        if suffix == ".xmind":
            return "xmind-tree-markdown"
        if suffix == ".docx":
            return "docx-paragraphs"
        if suffix in {".md", ".markdown"}:
            return "markdown"
        if suffix:
            return suffix.lstrip(".")
        return "plain-text"

    def _infer_title_from_source(
        self,
        *,
        objective: str,
        raw_requirement: str,
        reference: str,
        source_type: str,
    ) -> str:
        if source_type == "document":
            if reference and Path(reference).suffix.lower() == ".xmind":
                return Path(reference).stem
            for line in raw_requirement.splitlines():
                normalized = line.strip().lstrip("#").strip()
                if normalized:
                    return normalized
            if reference:
                return Path(reference).stem
        return objective

    def _read_docx_text(self, path: Path) -> str:
        with zipfile.ZipFile(path, "r") as archive:
            xml_bytes = archive.read("word/document.xml")
        root = ET.fromstring(xml_bytes)
        namespace = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        paragraphs: list[str] = []
        for paragraph in root.findall(".//w:p", namespace):
            texts = [node.text or "" for node in paragraph.findall(".//w:t", namespace)]
            line = "".join(texts).strip()
            if line:
                paragraphs.append(line)
        return "\n".join(paragraphs)

    def _read_xmind_text(self, path: Path) -> str:
        with zipfile.ZipFile(path, "r") as archive:
            names = set(archive.namelist())
            if "content.json" in names:
                return self._read_xmind_content_json(archive)
            if "content.xml" in names:
                return self._read_xmind_content_xml(archive)
        return ""

    def _read_xmind_content_json(self, archive: zipfile.ZipFile) -> str:
        sheets = json.loads(archive.read("content.json").decode("utf-8"))
        lines: list[str] = []
        for sheet in sheets if isinstance(sheets, list) else []:
            sheet_title = str(sheet.get("title") or "").strip()
            root_topic = sheet.get("rootTopic") or {}
            topic_lines = self._flatten_xmind_topic(root_topic)
            if sheet_title:
                lines.append(f"# {sheet_title}")
            lines.extend(topic_lines)
        return "\n".join(line for line in lines if line.strip())

    def _flatten_xmind_topic(self, topic: dict[str, Any], depth: int = 0) -> list[str]:
        title = str(topic.get("title") or "").strip()
        lines = [f"{'  ' * depth}- {title}"] if title else []
        children = topic.get("children") or {}
        if isinstance(children, dict):
            for group in children.values():
                for child in group if isinstance(group, list) else []:
                    lines.extend(self._flatten_xmind_topic(child, depth + 1))
        return lines

    def _read_xmind_content_xml(self, archive: zipfile.ZipFile) -> str:
        root = ET.fromstring(archive.read("content.xml"))
        lines: list[str] = []
        for sheet in root.findall(".//{*}sheet"):
            title_node = sheet.find("{*}title")
            if title_node is not None and title_node.text and title_node.text.strip():
                lines.append(f"# {title_node.text.strip()}")
            topic = sheet.find("{*}topic")
            if topic is not None:
                lines.extend(self._flatten_xmind_xml_topic(topic))
        return "\n".join(line for line in lines if line.strip())

    def _flatten_xmind_xml_topic(self, topic: ET.Element, depth: int = 0) -> list[str]:
        title_node = topic.find("{*}title")
        title = (title_node.text or "").strip() if title_node is not None else ""
        lines = [f"{'  ' * depth}- {title}"] if title else []
        children = topic.find("{*}children")
        if children is not None:
            for topics in children.findall("{*}topics"):
                for child in topics.findall("{*}topic"):
                    lines.extend(self._flatten_xmind_xml_topic(child, depth + 1))
        return lines
