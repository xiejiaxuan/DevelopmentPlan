"""Task planning pipeline built around requirement IR and feature blocks."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

_current_dir = Path(__file__).resolve().parent
_project_root = _current_dir.parents[2]
sys.path.insert(0, str(_project_root))

from analyzer import CodebaseAnalyzer
from ir.cloud_parser import CloudDocumentError, CloudDocumentParser
from ir.extractor import RequirementIRExtractor
from legacy.planner_legacy import Planner as LegacyPlanner
from plan_models import ComplexityAnalysis, FeatureBlock, FileChange, Plan, ProtocolRecommendation, RequirementInput, RequirementSource
from plan_writer import PlanWriter
from planning.aggregator import PlanAggregator
from planning.block_planner import BlockPlanner
from planning.llm_pipeline import (
    AgentILRequiredError,
    CleanedRequirement,
    KeyInsightSet,
    SynthesizedPlan,
    delivery_template_catalog,
    default_project_profile,
    facts_schema,
    synthesized_schema,
)
from task_manager import TaskManager


class Planner:
    """Build scope plans, decompose them, and persist tasks into task-manager."""

    COMPLEX_KEYWORDS = ["refactor", "architecture", "multi-module", "system", "workflow", "protocol", "document"]
    MEDIUM_KEYWORDS = ["feature", "ui", "config", "edit", "integration", "logic"]

    def __init__(
        self,
        project_path: Optional[str] = None,
        db_path: Optional[str] = None,
    ):
        self.project_path = project_path
        self.db_path = db_path
        self._analyzer: Optional[CodebaseAnalyzer] = None
        self._tm: Optional[TaskManager] = None
        self._plan_writer: Optional[PlanWriter] = None
        self.ir_extractor = RequirementIRExtractor()
        self.cloud_parser = CloudDocumentParser()
        self.aggregator = PlanAggregator()
        self.legacy = LegacyPlanner(project_path=project_path, db_path=db_path)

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
        if "multiple files" in lowered:
            return ComplexityAnalysis("medium", "Requirement touches multiple files or screens and should be split into blocks.", 6)
        if any(keyword in lowered for keyword in self.COMPLEX_KEYWORDS):
            return ComplexityAnalysis("complex", "Requirement spans multiple feature slices or modules and needs block-level planning.", 12)
        if any(keyword in lowered for keyword in self.MEDIUM_KEYWORDS) or len(objective) > 32:
            return ComplexityAnalysis("medium", "Requirement should be split into a few blocks before detailed review.", 6)
        return ComplexityAnalysis("simple", "Requirement scope is small enough for a lightweight block plan.", 3)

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
        resolved_raw, resolved_source_title = self._resolve_requirement_content(
            raw_requirement=raw_requirement,
            source_type=source_type,
            reference=resolved_reference,
        )
        stored_reference = self._public_reference(resolved_reference)
        resolved_title = title or resolved_source_title or self._infer_title_from_source(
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

    def split(self, objective: str, **kwargs) -> Plan:
        plan = self.create_scope_plan(objective, **kwargs)
        return self.decompose_scope_plan(plan, confirmed=True)

    def create_scope_plan(self, objective: str, **kwargs) -> Plan:
        raise AgentILRequiredError(
            "task-plan input and output are script-driven, but the IL layer must be executed by the current agent. "
            "Use `extract` to build requirement.ir.json and agent context, then feed the agent outputs into "
            "`materialize` or Planner.create_scope_plan_from_agent_outputs()."
        )

    def create_scope_plan_from_agent_outputs(
        self,
        objective: str,
        *,
        cleanup_output: dict[str, Any],
        insights_output: dict[str, Any],
        synthesized_output: dict[str, Any],
        **kwargs,
    ) -> Plan:
        requirement = self.build_requirement_input(objective, **kwargs)
        complexity = self.analyze(f"{requirement.objective}\n{requirement.raw_requirement}")
        ir = self.ir_extractor.extract(requirement)
        cleaned = CleanedRequirement.from_dict(cleanup_output)
        insights = KeyInsightSet.from_dict(insights_output)
        synthesized = SynthesizedPlan.from_dict(
            synthesized_output,
            cleaned_requirement=cleaned,
            key_insights=insights,
        )
        blocks = self._plan_blocks(ir, synthesized)
        document = self.aggregator.aggregate_document(requirement, ir, blocks, synthesized=synthesized)
        files = self._collect_file_summary(blocks)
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
            ir=ir,
            blocks=blocks,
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
        validation = self.validate_scope_plan(scope_plan)
        if not validation["valid"]:
            raise ValueError("Scope plan validation failed: " + "; ".join(validation["errors"]))
        scope_plan.subtasks = self.aggregator.build_subtasks(
            scope_plan.blocks,
            scope_plan.document.feature_goal if scope_plan.document else scope_plan.objective,
        )
        scope_plan.total_steps = sum(len(item.steps) for item in scope_plan.subtasks)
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
        ir = self.ir_extractor.extract(requirement)
        il_input = self.build_il_input(requirement, ir)
        return {
            "schema_version": "task-plan.agent-context.v4",
            "workflow": {
                "input_layer_output": "requirement.ir.json",
                "il_input_output": "il-input.json",
                "planner_output": ["plan.index.json", "blocks/*.json"],
                "review_artifact": "plan.html",
                "script_steps": ["extract", "check-il", "write-json", "materialize"],
            },
            "requirement_input": self._requirement_input_for_il(requirement),
            "il_input": il_input,
            "il_layer": {
                "mode": "facts-extraction-plus-main-synthesis",
                "description": "IL Step1 is executed by one sub-agent reading il-input.json. Step2 synthesis is executed by the main session from requirement.facts.json only.",
                "subagent_contract": {
                    "role": "il-facts-extract",
                    "execution_order": ["extract_requirement_facts"],
                    "inputs": {
                        "extract_requirement_facts": "il-input.json",
                    },
                    "outputs": {
                        "extract_requirement_facts": "requirement.facts.json",
                    },
                    "rules": [
                        "Read il-input.json once and produce one compact facts file.",
                        "Do not read raw_requirement, requirement_ir.raw_text, docx/xmind/cloud document content, or the original document.",
                        "Exclude non-required document metadata by omission; do not output cleanup/noise_removed/clean_sections.",
                        "Select delivery template types only from the fixed template_catalog and fill selected_templates.",
                        "Do not call task-plan materialize.",
                        "Do not write synthesized.json; Step 2 is owned by the main session after check-il passes.",
                        "While this IL sub-agent is running, the main session must not read requirement documents or produce a replacement markdown/report.",
                        "The main session must not stop this IL sub-agent unless the user explicitly asks to stop it.",
                        "Do not write [AI推测], AI推测, AI猜测, or pending-review: prose markers into IL JSON; the output layer adds display markers.",
                    ],
                },
                "main_session_synthesis": {
                    "id": "synthesize_plan",
                    "reads": ["requirement.facts.json"],
                    "writes": "synthesized.json",
                    "rules": [
                        "Main session performs Step 2 directly to avoid another sub-agent startup and long-context inheritance.",
                        "Main session must read only requirement.facts.json, template_catalog, and the synthesized output schema; it must not read docx/xmind/cloud document content, raw_requirement, requirement_ir, or agent-context long text.",
                        "Use requirement.facts.json selected_templates as the source of block structure and file roles.",
                        "Assemble file_changes by deciding which template items belong to the same file responsibility.",
                        "Add [AI推测] only in final review text when converting marker-free risks/questions into display output.",
                        "Keep the output lightweight and write synthesized.json through task-plan write-json so it is UTF-8 without BOM.",
                    ],
                    "output_schema": synthesized_schema(),
                },
                "main_session_materialize": {
                    "id": "materialize",
                    "execution": "script-only",
                    "reads": ["requirement.facts.json", "synthesized.json"],
                    "command": "task-plan materialize --facts-json requirement.facts.json --synthesized-json synthesized.json",
                    "rules": [
                        "Do not start a sub-agent for materialize; it is deterministic output-layer script execution.",
                        "If materialize fails, fix the explicit JSON/schema issue and rerun the CLI command.",
                    ],
                },
                "template_catalog": delivery_template_catalog(),
                "project_profile": default_project_profile(),
                "steps": [
                    {
                        "id": "extract_requirement_facts",
                        "goal": "Read the parsed requirement once, extract only delivery-relevant facts, and choose/fill fixed delivery templates.",
                        "reads": ["il_input"],
                        "rules": [
                            "Do not clean by listing removed noise; simply omit document metadata such as author, schedule, revision history, role labels, and decorative headers.",
                            "When the requirement references another requirement document, read it and merge only requirement-relevant facts.",
                            "Extract player-visible states only when they materially affect delivery scope or testing.",
                            "Extract variables only when they affect ownership, persistence, display, or verification.",
                            "Extract only old-feature impacts, redpoint changes, and UI units worth calling out in a lightweight delivery plan.",
                            "Select one or more template types from template_catalog and fill selected_templates.",
                            "Each selected_template should include template type, scope refs, file roles, risks, questions, and acceptance hints when known.",
                            "Use project_profile.candidate_signal_rules to decide which project-specific signals must be collected.",
                            "Do not synthesize final block layout or write synthesized.json in this step.",
                            "Do not include [AI推测], AI推测, AI猜测, or pending-review: prose markers in IL JSON.",
                            "Output files must be UTF-8 without BOM.",
                        ],
                        "output_schema": facts_schema(),
                    },
                ],
            },
            "planner_rules": [
                "task-plan has exactly three layers: input layer, IL layer, output layer.",
                "The IL extraction layer is executed by one sub-agent reading il-input.json; Step 2 synthesis is executed by the main session from requirement.facts.json only.",
                "While the IL sub-agent is running, the main session must not read the requirement document, analyze the requirement, or produce a replacement markdown/report.",
                "The main session must not cancel or ignore a running IL sub-agent unless the user explicitly asks to stop it.",
                "IL sub-agent input must not include raw_requirement or requirement_ir.raw_text.",
                "During Step 2, the main session must not read raw requirement text, requirement_ir, agent-context long text, or the original document.",
                "Only IL facts extraction uses a sub-agent. Extract, check-il, write-json, and materialize are script-only main-session steps.",
                "Blocks contain requirement and design facts only, never execution progress.",
                "Diagram generation belongs to the output layer, not the IL layer.",
                "AI inference display markers are output-layer concerns; IL JSON must stay marker-free.",
            ],
            "output_contract": {
                "materialize_method": "Planner.create_scope_plan_from_agent_outputs",
                "plan_index": "plan.index.json",
                "block_pattern": "blocks/feature-*.json",
                "legacy_alias": "plan.json",
                "materialize_execution": "main-session-script-only",
            },
        }

    def build_il_input(self, requirement: RequirementInput, ir) -> dict[str, Any]:
        return {
            "schema_version": "task-plan.il-input.v1",
            "source_summary": {
                "title": requirement.title,
                "source_type": requirement.source_type,
                "reference": requirement.reference or requirement.ticket,
                "business_goal": requirement.business_goal,
                "objective": requirement.objective,
                "constraints": list(requirement.constraints),
                "acceptance_signals": list(requirement.acceptance_signals),
                "unknowns": list(requirement.unknowns),
            },
            "structured_requirement": self._ir_to_il_dict(ir),
            "template_catalog": delivery_template_catalog(),
            "facts_schema": facts_schema(),
            "project_profile": default_project_profile(),
            "rules": [
                "This file is the only requirement input for IL facts extraction.",
                "Do not read raw_requirement, requirement_ir.raw_text, docx/xmind/cloud document content, agent-context long text, or the original document.",
                "Use structured_requirement.atomic_requirements and outline_nodes as source-backed evidence.",
                "Use selected_templates to choose from template_catalog and produce requirement.facts.json.",
            ],
        }

    def _requirement_input_for_il(self, requirement: RequirementInput) -> dict[str, Any]:
        return {
            "source_type": requirement.source_type,
            "objective": requirement.objective,
            "title": requirement.title,
            "ticket": requirement.ticket,
            "reference": requirement.reference,
            "business_goal": requirement.business_goal,
            "target_project": requirement.target_project,
            "constraints": list(requirement.constraints),
            "acceptance_signals": list(requirement.acceptance_signals),
            "unknowns": list(requirement.unknowns),
            "raw_requirement": None,
            "raw_requirement_policy": "omitted_from_agent_context; use il-input.json structured_requirement only",
        }

    def _ir_to_il_dict(self, ir) -> dict[str, Any]:
        data = ir.to_dict()
        data.pop("raw_text", None)
        data["raw_text_policy"] = "omitted_from_il_input"
        return data

    def validate_scope_plan(self, plan: Plan) -> dict[str, object]:
        errors: list[str] = []
        if not plan.objective.strip():
            errors.append("missing objective")
        if not plan.requirement_input:
            errors.append("missing requirement_input")
        if not plan.ir:
            errors.append("missing requirement_ir")
        if not plan.blocks:
            errors.append("missing feature blocks")
        if not plan.document:
            errors.append("missing aggregate document")
        else:
            doc = plan.document
            if not doc.feature_goal:
                errors.append("missing feature_goal")
            if not doc.structured_requirement.explicit_requirements:
                errors.append("missing explicit requirements")
            if not doc.block_summaries:
                errors.append("missing block summaries")
            if not doc.diagrams.business_flow:
                errors.append("missing business flow diagram")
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
                "requirement_ir_path": plan.ir_path,
                "plan_document": document.to_dict(),
                "block_paths": plan.block_paths,
                "plan_doc_path": plan.plan_doc_path,
                "plan_html_path": plan.plan_html_path,
                "plan_index_path": plan.plan_index_path,
                "plan_state_path": plan.plan_json_path or json_path,
                "output_dir": plan.output_dir,
            },
            metadata={"source_type": requirement.source_type, "plan_version": "v2"},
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
                insert_before_delivery=True,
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
        raise AgentILRequiredError(
            "task-plan `plan` cannot execute the IL layer from script. Use `extract`, let the current agent produce "
            "cleanup/insights/synthesized JSON, then call `materialize`."
        )

    def legacy_plan(self, objective: str, **kwargs) -> dict[str, Any]:
        return self.legacy.plan(objective, **kwargs)

    def _plan_blocks(self, ir, synthesized: SynthesizedPlan) -> list[FeatureBlock]:
        blocks = self._blocks_from_synthesized(ir, synthesized)
        language = self.analyzer.detect_language() or "Python"
        planner = BlockPlanner(language)
        return [planner.plan(block, ir, None) for block in blocks]

    def _blocks_from_synthesized(self, ir, synthesized: SynthesizedPlan) -> list[FeatureBlock]:
        specs = list(synthesized.block_plan or [])
        if not specs:
            raise ValueError("LLM synthesize_plan must return non-empty block_plan.")

        atomic_map = {item.req_id: item for item in ir.atomic_requirements}
        blocks: list[FeatureBlock] = []
        for index, spec in enumerate(specs, start=1):
            requirement_refs = [
                ref
                for ref in (spec.get("scope_requirements", []) or spec.get("requirement_refs", []))
                if ref in atomic_map
            ]
            source_node_ids = list(spec.get("source_node_ids", []))
            if not source_node_ids:
                for ref in requirement_refs:
                    source_node_ids.extend(atomic_map[ref].source_node_ids)

            scope = [atomic_map[ref].text for ref in requirement_refs if ref in atomic_map]
            if not scope:
                scope = [item for item in spec.get("scope", []) if str(item).strip()]

            block = FeatureBlock(
                block_id=spec.get("block_id") or f"feature-{index:03d}",
                name=spec.get("name", "").strip() or f"feature-{index:03d}",
                goal=spec.get("goal", "").strip() or spec.get("summary", "").strip() or f"feature-{index:03d}",
                summary=spec.get("summary", "").strip(),
                scope=scope,
                detail_sections=[item for item in spec.get("detail_sections", []) if isinstance(item, dict)],
                out_of_scope=[item for item in spec.get("out_of_scope", []) if str(item).strip()],
                requirement_refs=requirement_refs,
                source_node_ids=list(dict.fromkeys(source_node_ids)),
                section_titles=[
                    item
                    for item in (spec.get("section_titles", []) or spec.get("ui_units", []))
                    if str(item).strip()
                ],
                dependencies=[item for item in spec.get("dependencies", []) if str(item).strip()],
                affected_existing_behavior=[
                    item for item in spec.get("affected_existing_behavior", []) if str(item).strip()
                ],
                user_visible=bool(spec.get("user_visible", True)),
            )
            if not block.summary and block.scope:
                block.summary = "；".join(block.scope[:3])
            block.file_changes = [
                FileChange.from_dict(item)
                for item in spec.get("file_changes", [])
                if isinstance(item, dict) and str(item.get("path", "")).strip()
            ]
            block.protocol_recommendations = [
                ProtocolRecommendation.from_dict(item)
                for item in spec.get("recommended_protocols", []) + spec.get("protocol_recommendations", [])
                if isinstance(item, dict) and str(item.get("name", "")).strip()
            ]
            blocks.append(block)
        return blocks

    def _collect_file_summary(self, blocks) -> Dict[str, List[str]]:
        summary = {"create": [], "modify": []}
        for block in blocks:
            for change in block.file_changes:
                bucket = "create" if change.change_status == "new" else "modify"
                if change.path not in summary[bucket]:
                    summary[bucket].append(change.path)
        return summary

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

    def _resolve_requirement_content(
        self,
        *,
        raw_requirement: Optional[str],
        source_type: str,
        reference: str,
    ) -> tuple[str, str]:
        if raw_requirement:
            return raw_requirement, ""
        if source_type != "document" or not reference:
            return "", ""
        if self.cloud_parser.can_handle(reference):
            try:
                content = self.cloud_parser.fetch(reference)
            except CloudDocumentError as exc:
                raise ValueError(f"Failed to fetch cloud document: {exc}") from exc
            return content.raw_text, content.title
        path = Path(reference)
        if not path.exists():
            return "", ""
        suffix = path.suffix.lower()
        if suffix == ".docx":
            return self.legacy._read_docx_text(path), ""
        if suffix == ".xmind":
            return self.legacy._read_xmind_text(path), ""
        return path.read_text(encoding="utf-8"), ""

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
