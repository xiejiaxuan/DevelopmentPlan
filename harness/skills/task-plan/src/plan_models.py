"""Planning data models for task-plan."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List


@dataclass
class ComplexityAnalysis:
    complexity: str
    reasoning: str
    estimated_steps: int = 0

    def to_dict(self) -> dict:
        return {
            "complexity": self.complexity,
            "reasoning": self.reasoning,
            "estimated_steps": self.estimated_steps,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ComplexityAnalysis":
        return cls(
            complexity=data.get("complexity", "simple"),
            reasoning=data.get("reasoning", ""),
            estimated_steps=data.get("estimated_steps", 0),
        )


@dataclass
class Step:
    order: int
    action: str
    description: str
    code: str = ""
    command: str = ""
    expected: str = ""

    def to_dict(self) -> dict:
        return {
            "order": self.order,
            "action": self.action,
            "description": self.description,
            "code": self.code,
            "command": self.command,
            "expected": self.expected,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Step":
        return cls(
            order=data.get("order", 0),
            action=data.get("action", ""),
            description=data.get("description", ""),
            code=data.get("code", ""),
            command=data.get("command", ""),
            expected=data.get("expected", ""),
        )


@dataclass
class RequirementInput:
    source_type: str
    objective: str
    title: str = ""
    ticket: str = ""
    reference: str = ""
    raw_requirement: str = ""
    business_goal: str = ""
    target_project: str = ""
    constraints: List[str] = field(default_factory=list)
    acceptance_signals: List[str] = field(default_factory=list)
    unknowns: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "source_type": self.source_type,
            "objective": self.objective,
            "title": self.title,
            "ticket": self.ticket,
            "reference": self.reference,
            "raw_requirement": self.raw_requirement,
            "business_goal": self.business_goal,
            "target_project": self.target_project,
            "constraints": self.constraints,
            "acceptance_signals": self.acceptance_signals,
            "unknowns": self.unknowns,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "RequirementInput":
        return cls(
            source_type=data.get("source_type", "natural_language"),
            objective=data.get("objective", ""),
            title=data.get("title", ""),
            ticket=data.get("ticket", ""),
            reference=data.get("reference", ""),
            raw_requirement=data.get("raw_requirement", ""),
            business_goal=data.get("business_goal", ""),
            target_project=data.get("target_project", ""),
            constraints=list(data.get("constraints", [])),
            acceptance_signals=list(data.get("acceptance_signals", [])),
            unknowns=list(data.get("unknowns", [])),
        )


@dataclass
class RequirementSource:
    source_type: str
    reference: str = ""
    title: str = ""
    raw_requirement: str = ""

    def to_dict(self) -> dict:
        return {
            "source_type": self.source_type,
            "reference": self.reference,
            "title": self.title,
            "raw_requirement": self.raw_requirement,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "RequirementSource":
        return cls(
            source_type=data.get("source_type", "natural_language"),
            reference=data.get("reference", ""),
            title=data.get("title", ""),
            raw_requirement=data.get("raw_requirement", ""),
        )


@dataclass
class OutlineNode:
    node_id: str
    parent_id: str = ""
    level: int = 0
    text: str = ""
    source_kind: str = "text"

    def to_dict(self) -> dict:
        return {
            "node_id": self.node_id,
            "parent_id": self.parent_id,
            "level": self.level,
            "text": self.text,
            "source_kind": self.source_kind,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "OutlineNode":
        return cls(
            node_id=data.get("node_id", ""),
            parent_id=data.get("parent_id", ""),
            level=int(data.get("level", 0)),
            text=data.get("text", ""),
            source_kind=data.get("source_kind", "text"),
        )


@dataclass
class AtomicRequirement:
    req_id: str
    text: str
    source_node_ids: List[str] = field(default_factory=list)
    tags: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "req_id": self.req_id,
            "text": self.text,
            "source_node_ids": self.source_node_ids,
            "tags": self.tags,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "AtomicRequirement":
        return cls(
            req_id=data.get("req_id", ""),
            text=data.get("text", ""),
            source_node_ids=list(data.get("source_node_ids", [])),
            tags=list(data.get("tags", [])),
        )


@dataclass
class Entity:
    name: str
    entity_type: str

    def to_dict(self) -> dict:
        return {"name": self.name, "entity_type": self.entity_type}

    @classmethod
    def from_dict(cls, data: dict) -> "Entity":
        return cls(name=data.get("name", ""), entity_type=data.get("entity_type", "concept"))


@dataclass
class DocumentInfoItem:
    label: str
    value: str
    source_node_ids: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "label": self.label,
            "value": self.value,
            "source_node_ids": self.source_node_ids,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "DocumentInfoItem":
        return cls(
            label=data.get("label", ""),
            value=data.get("value", ""),
            source_node_ids=list(data.get("source_node_ids", [])),
        )


@dataclass
class StageConcept:
    name: str
    stage_type: str
    description: str = ""
    source_node_ids: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "stage_type": self.stage_type,
            "description": self.description,
            "source_node_ids": self.source_node_ids,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "StageConcept":
        return cls(
            name=data.get("name", ""),
            stage_type=data.get("stage_type", ""),
            description=data.get("description", ""),
            source_node_ids=list(data.get("source_node_ids", [])),
        )


@dataclass
class VariableLifecycle:
    name: str
    source_node_ids: List[str] = field(default_factory=list)
    initial_sources: List[str] = field(default_factory=list)
    acquisition_points: List[str] = field(default_factory=list)
    update_points: List[str] = field(default_factory=list)
    use_points: List[str] = field(default_factory=list)
    display_points: List[str] = field(default_factory=list)
    reset_points: List[str] = field(default_factory=list)
    risks: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "source_node_ids": self.source_node_ids,
            "initial_sources": self.initial_sources,
            "acquisition_points": self.acquisition_points,
            "update_points": self.update_points,
            "use_points": self.use_points,
            "display_points": self.display_points,
            "reset_points": self.reset_points,
            "risks": self.risks,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "VariableLifecycle":
        return cls(
            name=data.get("name", ""),
            source_node_ids=list(data.get("source_node_ids", [])),
            initial_sources=list(data.get("initial_sources", [])),
            acquisition_points=list(data.get("acquisition_points", [])),
            update_points=list(data.get("update_points", [])),
            use_points=list(data.get("use_points", [])),
            display_points=list(data.get("display_points", [])),
            reset_points=list(data.get("reset_points", [])),
            risks=list(data.get("risks", [])),
        )


@dataclass
class RequirementIR:
    metadata: Dict[str, Any]
    raw_text: str = ""
    outline_nodes: List[OutlineNode] = field(default_factory=list)
    atomic_requirements: List[AtomicRequirement] = field(default_factory=list)
    sections: List[Dict[str, Any]] = field(default_factory=list)
    info_items: List[DocumentInfoItem] = field(default_factory=list)
    stage_concepts: List[StageConcept] = field(default_factory=list)
    variable_lifecycles: List[VariableLifecycle] = field(default_factory=list)
    entities: List[Entity] = field(default_factory=list)
    glossary: List[str] = field(default_factory=list)
    open_questions: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "schema_version": "requirement-ir.v1",
            "metadata": self.metadata,
            "raw_text": self.raw_text,
            "outline_nodes": [item.to_dict() for item in self.outline_nodes],
            "atomic_requirements": [item.to_dict() for item in self.atomic_requirements],
            "sections": self.sections,
            "info_items": [item.to_dict() for item in self.info_items],
            "stage_concepts": [item.to_dict() for item in self.stage_concepts],
            "variable_lifecycles": [item.to_dict() for item in self.variable_lifecycles],
            "entities": [item.to_dict() for item in self.entities],
            "glossary": self.glossary,
            "open_questions": self.open_questions,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "RequirementIR":
        return cls(
            metadata=dict(data.get("metadata", {})),
            raw_text=data.get("raw_text", ""),
            outline_nodes=[OutlineNode.from_dict(item) for item in data.get("outline_nodes", [])],
            atomic_requirements=[
                AtomicRequirement.from_dict(item) for item in data.get("atomic_requirements", [])
            ],
            sections=list(data.get("sections", [])),
            info_items=[DocumentInfoItem.from_dict(item) for item in data.get("info_items", [])],
            stage_concepts=[StageConcept.from_dict(item) for item in data.get("stage_concepts", [])],
            variable_lifecycles=[
                VariableLifecycle.from_dict(item) for item in data.get("variable_lifecycles", [])
            ],
            entities=[Entity.from_dict(item) for item in data.get("entities", [])],
            glossary=list(data.get("glossary", [])),
            open_questions=list(data.get("open_questions", [])),
        )


@dataclass
class StructuredRequirement:
    explicit_requirements: List[str] = field(default_factory=list)
    inferred_requirements: List[str] = field(default_factory=list)
    unclear_requirements: List[str] = field(default_factory=list)
    open_questions: List[str] = field(default_factory=list)
    default_assumptions: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "explicit_requirements": self.explicit_requirements,
            "inferred_requirements": self.inferred_requirements,
            "unclear_requirements": self.unclear_requirements,
            "open_questions": self.open_questions,
            "default_assumptions": self.default_assumptions,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "StructuredRequirement":
        return cls(
            explicit_requirements=list(data.get("explicit_requirements", [])),
            inferred_requirements=list(data.get("inferred_requirements", [])),
            unclear_requirements=list(data.get("unclear_requirements", [])),
            open_questions=list(data.get("open_questions", [])),
            default_assumptions=list(data.get("default_assumptions", [])),
        )


@dataclass
class StageDecision:
    name: str
    stage_type: str
    in_main_flow: bool
    reason: str
    enter_condition: str = ""
    exit_condition: str = ""
    player_signal: str = ""

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "stage_type": self.stage_type,
            "in_main_flow": self.in_main_flow,
            "reason": self.reason,
            "enter_condition": self.enter_condition,
            "exit_condition": self.exit_condition,
            "player_signal": self.player_signal,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "StageDecision":
        return cls(
            name=data.get("name", ""),
            stage_type=data.get("stage_type", ""),
            in_main_flow=bool(data.get("in_main_flow", False)),
            reason=data.get("reason", ""),
            enter_condition=data.get("enter_condition", ""),
            exit_condition=data.get("exit_condition", ""),
            player_signal=data.get("player_signal", ""),
        )


@dataclass
class VariableCard:
    name: str
    variable_type: str
    source: str
    initial_source: str
    storage: str
    description: str = ""
    modify_points: List[str] = field(default_factory=list)
    calculation_rules: List[str] = field(default_factory=list)
    use_points: List[str] = field(default_factory=list)
    display_points: List[str] = field(default_factory=list)
    sync_mode: str = ""
    risks: List[str] = field(default_factory=list)
    requirement_refs: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "variable_type": self.variable_type,
            "source": self.source,
            "initial_source": self.initial_source,
            "storage": self.storage,
            "description": self.description,
            "modify_points": self.modify_points,
            "calculation_rules": self.calculation_rules,
            "use_points": self.use_points,
            "display_points": self.display_points,
            "sync_mode": self.sync_mode,
            "risks": self.risks,
            "requirement_refs": self.requirement_refs,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "VariableCard":
        return cls(
            name=data.get("name", ""),
            variable_type=data.get("variable_type", ""),
            source=data.get("source", ""),
            initial_source=data.get("initial_source", ""),
            storage=data.get("storage", ""),
            description=data.get("description", ""),
            modify_points=list(data.get("modify_points", [])),
            calculation_rules=list(data.get("calculation_rules", [])),
            use_points=list(data.get("use_points", [])),
            display_points=list(data.get("display_points", [])),
            sync_mode=data.get("sync_mode", ""),
            risks=list(data.get("risks", [])),
            requirement_refs=list(data.get("requirement_refs", [])),
        )


@dataclass
class ImpactAnalysis:
    lua_ui: List[str] = field(default_factory=list)
    lua_logic: List[str] = field(default_factory=list)
    csharp: List[str] = field(default_factory=list)
    xlua_bridge: List[str] = field(default_factory=list)
    config_tables: List[str] = field(default_factory=list)
    assets: List[str] = field(default_factory=list)
    protocols: List[str] = field(default_factory=list)
    guide_redpoint_telemetry: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "lua_ui": self.lua_ui,
            "lua_logic": self.lua_logic,
            "csharp": self.csharp,
            "xlua_bridge": self.xlua_bridge,
            "config_tables": self.config_tables,
            "assets": self.assets,
            "protocols": self.protocols,
            "guide_redpoint_telemetry": self.guide_redpoint_telemetry,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ImpactAnalysis":
        return cls(
            lua_ui=list(data.get("lua_ui", [])),
            lua_logic=list(data.get("lua_logic", [])),
            csharp=list(data.get("csharp", [])),
            xlua_bridge=list(data.get("xlua_bridge", [])),
            config_tables=list(data.get("config_tables", [])),
            assets=list(data.get("assets", [])),
            protocols=list(data.get("protocols", [])),
            guide_redpoint_telemetry=list(data.get("guide_redpoint_telemetry", [])),
        )


@dataclass
class FileChange:
    path: str
    change_status: str
    responsibility: str
    core_fields: List[str] = field(default_factory=list)
    core_field_details: Dict[str, str] = field(default_factory=dict)
    core_methods: List[str] = field(default_factory=list)
    core_method_details: Dict[str, str] = field(default_factory=dict)
    dependencies: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "path": self.path,
            "change_status": self.change_status,
            "responsibility": self.responsibility,
            "core_fields": self.core_fields,
            "core_field_details": self.core_field_details,
            "core_methods": self.core_methods,
            "core_method_details": self.core_method_details,
            "dependencies": self.dependencies,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "FileChange":
        return cls(
            path=data.get("path", ""),
            change_status=data.get("change_status", ""),
            responsibility=data.get("responsibility", ""),
            core_fields=list(data.get("core_fields", [])),
            core_field_details=dict(data.get("core_field_details", {})),
            core_methods=list(data.get("core_methods", [])),
            core_method_details=dict(data.get("core_method_details", {})),
            dependencies=list(data.get("dependencies", [])),
        )


@dataclass
class DiagramSet:
    business_flow: str = ""
    file_structure: str = ""
    variable_sequence: str = ""

    def to_dict(self) -> dict:
        return {
            "business_flow": self.business_flow,
            "file_structure": self.file_structure,
            "variable_sequence": self.variable_sequence,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "DiagramSet":
        return cls(
            business_flow=data.get("business_flow", ""),
            file_structure=data.get("file_structure", ""),
            variable_sequence=data.get("variable_sequence", ""),
        )


@dataclass
class ProtocolRecommendation:
    name: str
    direction: str
    trigger: str
    changed_variables: List[str] = field(default_factory=list)
    description: str = ""
    request_fields: List[Dict[str, Any]] = field(default_factory=list)
    response_fields: List[Dict[str, Any]] = field(default_factory=list)
    push_fields: List[Dict[str, Any]] = field(default_factory=list)
    handlers: List[str] = field(default_factory=list)
    error_states: List[str] = field(default_factory=list)
    related_blocks: List[str] = field(default_factory=list)
    requirement_refs: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "direction": self.direction,
            "trigger": self.trigger,
            "changed_variables": self.changed_variables,
            "description": self.description,
            "request_fields": self.request_fields,
            "response_fields": self.response_fields,
            "push_fields": self.push_fields,
            "handlers": self.handlers,
            "error_states": self.error_states,
            "related_blocks": self.related_blocks,
            "requirement_refs": self.requirement_refs,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ProtocolRecommendation":
        return cls(
            name=data.get("name", ""),
            direction=data.get("direction", ""),
            trigger=data.get("trigger", ""),
            changed_variables=list(data.get("changed_variables", [])),
            description=data.get("description", ""),
            request_fields=list(data.get("request_fields", [])),
            response_fields=list(data.get("response_fields", [])),
            push_fields=list(data.get("push_fields", [])),
            handlers=list(data.get("handlers", [])),
            error_states=list(data.get("error_states", [])),
            related_blocks=list(data.get("related_blocks", [])),
            requirement_refs=list(data.get("requirement_refs", [])),
        )


@dataclass
class TestConcern:
    concern_type: str
    title: str
    description: str

    def to_dict(self) -> dict:
        return {
            "concern_type": self.concern_type,
            "title": self.title,
            "description": self.description,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "TestConcern":
        return cls(
            concern_type=data.get("concern_type", "unit"),
            title=data.get("title", ""),
            description=data.get("description", ""),
        )


@dataclass
class FeatureBlock:
    block_id: str
    name: str
    goal: str
    summary: str = ""
    scope: List[str] = field(default_factory=list)
    detail_sections: List[Dict[str, Any]] = field(default_factory=list)
    out_of_scope: List[str] = field(default_factory=list)
    requirement_refs: List[str] = field(default_factory=list)
    source_node_ids: List[str] = field(default_factory=list)
    section_titles: List[str] = field(default_factory=list)
    dependencies: List[str] = field(default_factory=list)
    affected_existing_behavior: List[str] = field(default_factory=list)
    user_visible: bool = True
    structured_requirement: StructuredRequirement = field(default_factory=StructuredRequirement)
    stage_decisions: List[StageDecision] = field(default_factory=list)
    variable_cards: List[VariableCard] = field(default_factory=list)
    impact_analysis: ImpactAnalysis = field(default_factory=ImpactAnalysis)
    protocol_recommendations: List[ProtocolRecommendation] = field(default_factory=list)
    file_changes: List[FileChange] = field(default_factory=list)
    diagrams: DiagramSet = field(default_factory=DiagramSet)
    risks: List[str] = field(default_factory=list)
    open_questions: List[str] = field(default_factory=list)
    default_assumptions: List[str] = field(default_factory=list)
    test_concerns: List[TestConcern] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "schema_version": "task-plan.block.v1",
            "block_id": self.block_id,
            "name": self.name,
            "goal": self.goal,
            "summary": self.summary,
            "scope": self.scope,
            "detail_sections": self.detail_sections,
            "out_of_scope": self.out_of_scope,
            "requirement_refs": self.requirement_refs,
            "source_node_ids": self.source_node_ids,
            "section_titles": self.section_titles,
            "dependencies": self.dependencies,
            "affected_existing_behavior": self.affected_existing_behavior,
            "user_visible": self.user_visible,
            "structured_requirement": self.structured_requirement.to_dict(),
            "stage_decisions": [item.to_dict() for item in self.stage_decisions],
            "variable_cards": [item.to_dict() for item in self.variable_cards],
            "impact_analysis": self.impact_analysis.to_dict(),
            "protocol_recommendations": [item.to_dict() for item in self.protocol_recommendations],
            "file_changes": [item.to_dict() for item in self.file_changes],
            "diagrams": self.diagrams.to_dict(),
            "risks": self.risks,
            "open_questions": self.open_questions,
            "default_assumptions": self.default_assumptions,
            "test_concerns": [item.to_dict() for item in self.test_concerns],
        }

    @classmethod
    def from_dict(cls, data: dict) -> "FeatureBlock":
        return cls(
            block_id=data.get("block_id", ""),
            name=data.get("name", ""),
            goal=data.get("goal", ""),
            summary=data.get("summary", ""),
            scope=list(data.get("scope", [])),
            detail_sections=list(data.get("detail_sections", [])),
            out_of_scope=list(data.get("out_of_scope", [])),
            requirement_refs=list(data.get("requirement_refs", [])),
            source_node_ids=list(data.get("source_node_ids", [])),
            section_titles=list(data.get("section_titles", [])),
            dependencies=list(data.get("dependencies", [])),
            affected_existing_behavior=list(data.get("affected_existing_behavior", [])),
            user_visible=bool(data.get("user_visible", True)),
            structured_requirement=StructuredRequirement.from_dict(
                data.get("structured_requirement", {})
            ),
            stage_decisions=[StageDecision.from_dict(item) for item in data.get("stage_decisions", [])],
            variable_cards=[VariableCard.from_dict(item) for item in data.get("variable_cards", [])],
            impact_analysis=ImpactAnalysis.from_dict(data.get("impact_analysis", {})),
            protocol_recommendations=[
                ProtocolRecommendation.from_dict(item)
                for item in data.get("protocol_recommendations", [])
            ],
            file_changes=[FileChange.from_dict(item) for item in data.get("file_changes", [])],
            diagrams=DiagramSet.from_dict(data.get("diagrams", {})),
            risks=list(data.get("risks", [])),
            open_questions=list(data.get("open_questions", [])),
            default_assumptions=list(data.get("default_assumptions", [])),
            test_concerns=[TestConcern.from_dict(item) for item in data.get("test_concerns", [])],
        )


@dataclass
class PlanCorrections:
    notes: List[str] = field(default_factory=list)
    confirmed_stages: List[str] = field(default_factory=list)
    corrected_variables: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    corrected_file_changes: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    review_status: str = "draft"

    def to_dict(self) -> dict:
        return {
            "notes": self.notes,
            "confirmed_stages": self.confirmed_stages,
            "corrected_variables": self.corrected_variables,
            "corrected_file_changes": self.corrected_file_changes,
            "review_status": self.review_status,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "PlanCorrections":
        return cls(
            notes=list(data.get("notes", [])),
            confirmed_stages=list(data.get("confirmed_stages", [])),
            corrected_variables=dict(data.get("corrected_variables", {})),
            corrected_file_changes=dict(data.get("corrected_file_changes", {})),
            review_status=data.get("review_status", "draft"),
        )


@dataclass
class SubTask:
    title: str
    objective: str
    acceptance: str
    unit_type: str
    files: Dict[str, List[str]] = field(default_factory=dict)
    steps: List[Step] = field(default_factory=list)
    requirement_slice: Dict[str, Any] = field(default_factory=dict)
    scope: Dict[str, Any] = field(default_factory=dict)
    constraints: Dict[str, Any] = field(default_factory=dict)
    requirement_refs: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "title": self.title,
            "objective": self.objective,
            "acceptance": self.acceptance,
            "unit_type": self.unit_type,
            "files": self.files,
            "steps": [step.to_dict() for step in self.steps],
            "requirement_slice": self.requirement_slice,
            "scope": self.scope,
            "constraints": self.constraints,
            "requirement_refs": self.requirement_refs,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "SubTask":
        return cls(
            title=data.get("title", ""),
            objective=data.get("objective", ""),
            acceptance=data.get("acceptance", ""),
            unit_type=data.get("unit_type", ""),
            files=dict(data.get("files", {})),
            steps=[Step.from_dict(item) for item in data.get("steps", [])],
            requirement_slice=dict(data.get("requirement_slice", {})),
            scope=dict(data.get("scope", {})),
            constraints=dict(data.get("constraints", {})),
            requirement_refs=list(data.get("requirement_refs", [])),
        )


@dataclass
class PlanDocument:
    feature_goal: str
    business_goal: str = ""
    trigger_entry: str = ""
    project_profile: Dict[str, Any] = field(default_factory=dict)
    trace_report: Dict[str, Any] = field(default_factory=dict)
    info_items: List[Dict[str, Any]] = field(default_factory=list)
    structured_requirement: StructuredRequirement = field(default_factory=StructuredRequirement)
    stage_concepts: List[Dict[str, Any]] = field(default_factory=list)
    variable_lifecycles: List[Dict[str, Any]] = field(default_factory=list)
    stage_decisions: List[StageDecision] = field(default_factory=list)
    state_merge_rules: List[Dict[str, Any]] = field(default_factory=list)
    variable_cards: List[VariableCard] = field(default_factory=list)
    redpoint_cards: List[Dict[str, Any]] = field(default_factory=list)
    impact_analysis: ImpactAnalysis = field(default_factory=ImpactAnalysis)
    protocol_recommendations: List[ProtocolRecommendation] = field(default_factory=list)
    recommended_configs: List[Dict[str, Any]] = field(default_factory=list)
    file_changes: List[FileChange] = field(default_factory=list)
    ui_plan: List[Dict[str, Any]] = field(default_factory=list)
    code_file_plan: List[Dict[str, Any]] = field(default_factory=list)
    diagrams: DiagramSet = field(default_factory=DiagramSet)
    risks: List[str] = field(default_factory=list)
    open_questions: List[str] = field(default_factory=list)
    default_assumptions: List[str] = field(default_factory=list)
    block_summaries: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "feature_goal": self.feature_goal,
            "business_goal": self.business_goal,
            "trigger_entry": self.trigger_entry,
            "project_profile": self.project_profile,
            "trace_report": self.trace_report,
            "info_items": self.info_items,
            "structured_requirement": self.structured_requirement.to_dict(),
            "stage_concepts": self.stage_concepts,
            "variable_lifecycles": self.variable_lifecycles,
            "stage_decisions": [item.to_dict() for item in self.stage_decisions],
            "state_merge_rules": self.state_merge_rules,
            "variable_cards": [item.to_dict() for item in self.variable_cards],
            "redpoint_cards": self.redpoint_cards,
            "impact_analysis": self.impact_analysis.to_dict(),
            "protocol_recommendations": [item.to_dict() for item in self.protocol_recommendations],
            "recommended_configs": self.recommended_configs,
            "file_changes": [item.to_dict() for item in self.file_changes],
            "ui_plan": self.ui_plan,
            "code_file_plan": self.code_file_plan,
            "diagrams": self.diagrams.to_dict(),
            "risks": self.risks,
            "open_questions": self.open_questions,
            "default_assumptions": self.default_assumptions,
            "block_summaries": self.block_summaries,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "PlanDocument":
        return cls(
            feature_goal=data.get("feature_goal", ""),
            business_goal=data.get("business_goal", ""),
            trigger_entry=data.get("trigger_entry", ""),
            project_profile=dict(data.get("project_profile", {})),
            trace_report=dict(data.get("trace_report", {})),
            info_items=list(data.get("info_items", [])),
            structured_requirement=StructuredRequirement.from_dict(
                data.get("structured_requirement", {})
            ),
            stage_concepts=list(data.get("stage_concepts", [])),
            variable_lifecycles=list(data.get("variable_lifecycles", [])),
            stage_decisions=[StageDecision.from_dict(item) for item in data.get("stage_decisions", [])],
            state_merge_rules=list(data.get("state_merge_rules", [])),
            variable_cards=[VariableCard.from_dict(item) for item in data.get("variable_cards", [])],
            redpoint_cards=list(data.get("redpoint_cards", [])),
            impact_analysis=ImpactAnalysis.from_dict(data.get("impact_analysis", {})),
            protocol_recommendations=[
                ProtocolRecommendation.from_dict(item)
                for item in data.get("protocol_recommendations", [])
            ],
            recommended_configs=list(data.get("recommended_configs", [])),
            file_changes=[FileChange.from_dict(item) for item in data.get("file_changes", [])],
            ui_plan=list(data.get("ui_plan", [])),
            code_file_plan=list(data.get("code_file_plan", [])),
            diagrams=DiagramSet.from_dict(data.get("diagrams", {})),
            risks=list(data.get("risks", [])),
            open_questions=list(data.get("open_questions", [])),
            default_assumptions=list(data.get("default_assumptions", [])),
            block_summaries=list(data.get("block_summaries", [])),
        )


@dataclass
class Plan:
    objective: str
    complexity: str
    reasoning: str
    files: Dict[str, List[str]] = field(default_factory=dict)
    subtasks: List[SubTask] = field(default_factory=list)
    total_steps: int = 0
    requirement_input: RequirementInput | None = None
    requirement_source: RequirementSource | None = None
    ir: RequirementIR | None = None
    blocks: List[FeatureBlock] = field(default_factory=list)
    document: PlanDocument | None = None
    plan_doc_path: str = ""
    plan_html_path: str = ""
    plan_json_path: str = ""
    output_dir: str = ""
    ir_path: str = ""
    plan_index_path: str = ""
    block_paths: Dict[str, str] = field(default_factory=dict)
    corrections: PlanCorrections = field(default_factory=PlanCorrections)
    confirmation_required: bool = True
    confirmed: bool = False
    stage: str = "scope_planned"

    def to_dict(self) -> dict:
        return {
            "objective": self.objective,
            "complexity": self.complexity,
            "reasoning": self.reasoning,
            "files": self.files,
            "subtasks": [item.to_dict() for item in self.subtasks],
            "total_steps": self.total_steps,
            "requirement_input": self.requirement_input.to_dict() if self.requirement_input else None,
            "requirement_source": self.requirement_source.to_dict() if self.requirement_source else None,
            "requirement_ir": self.ir.to_dict() if self.ir else None,
            "blocks": [item.to_dict() for item in self.blocks],
            "document": self.document.to_dict() if self.document else None,
            "plan_doc_path": self.plan_doc_path,
            "plan_html_path": self.plan_html_path,
            "plan_json_path": self.plan_json_path,
            "output_dir": self.output_dir,
            "ir_path": self.ir_path,
            "plan_index_path": self.plan_index_path,
            "block_paths": self.block_paths,
            "corrections": self.corrections.to_dict(),
            "confirmation_required": self.confirmation_required,
            "confirmed": self.confirmed,
            "stage": self.stage,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Plan":
        return cls(
            objective=data.get("objective", ""),
            complexity=data.get("complexity", "simple"),
            reasoning=data.get("reasoning", ""),
            files=dict(data.get("files", {})),
            subtasks=[SubTask.from_dict(item) for item in data.get("subtasks", [])],
            total_steps=data.get("total_steps", 0),
            requirement_input=RequirementInput.from_dict(data["requirement_input"])
            if data.get("requirement_input")
            else None,
            requirement_source=RequirementSource.from_dict(data["requirement_source"])
            if data.get("requirement_source")
            else None,
            ir=RequirementIR.from_dict(data["requirement_ir"]) if data.get("requirement_ir") else None,
            blocks=[FeatureBlock.from_dict(item) for item in data.get("blocks", [])],
            document=PlanDocument.from_dict(data["document"]) if data.get("document") else None,
            plan_doc_path=data.get("plan_doc_path", ""),
            plan_html_path=data.get("plan_html_path", ""),
            plan_json_path=data.get("plan_json_path", ""),
            output_dir=data.get("output_dir", ""),
            ir_path=data.get("ir_path", ""),
            plan_index_path=data.get("plan_index_path", ""),
            block_paths=dict(data.get("block_paths", {})),
            corrections=PlanCorrections.from_dict(data.get("corrections", {})),
            confirmation_required=bool(data.get("confirmation_required", True)),
            confirmed=bool(data.get("confirmed", False)),
            stage=data.get("stage", "scope_planned"),
        )

    def to_markdown(self) -> str:
        document = self.document
        heading = document.feature_goal if document and document.feature_goal else self.objective
        lines = [
            f"# {heading}",
            "",
            f"复杂度：`{self.complexity}`",
            f"说明：{self.reasoning}",
            "",
            "## 规划状态",
            "",
            f"- 当前阶段：`{self.stage}`",
            f"- 需要确认：`{self.confirmation_required}`",
            f"- 已确认：`{self.confirmed}`",
            "",
        ]

        if self.requirement_source:
            lines.extend(
                [
                    "## 需求来源",
                    "",
                    f"- 类型：`{self.requirement_source.source_type}`",
                ]
            )
            if self.requirement_source.reference:
                lines.append(f"- 引用：`{self.requirement_source.reference}`")
            if self.requirement_source.title:
                lines.append(f"- 标题：{self.requirement_source.title}")
            lines.append("")

        if self.ir:
            lines.extend(
                [
                    "## IR 摘要",
                    "",
                    f"- 结构节点：{len(self.ir.outline_nodes)}",
                    f"- 原子需求：{len(self.ir.atomic_requirements)}",
                    f"- 术语：{', '.join(self.ir.glossary[:8]) if self.ir.glossary else '无'}",
                    "",
                ]
            )

        if not document:
            return "\n".join(lines)

        lines.extend(
            [
                "## 1. 需求理解",
                "",
                f"- 功能目标：{document.feature_goal}",
                f"- 业务目标：{document.business_goal}",
                f"- 交付块数量：{len(self.blocks)}",
            ]
        )
        if document.trigger_entry:
            lines.append(f"- 入口：{document.trigger_entry}")
        lines.extend(
            [
                "### 已明确需求",
                *[f"- {item}" for item in document.structured_requirement.explicit_requirements],
                "",
                "### 待确认项",
                *[f"- {item}" for item in document.open_questions],
                "",
                "### 默认假设",
                *[f"- {item}" for item in document.default_assumptions],
                "",
                "## 2. 轻量交付计划",
                "",
            ]
        )
        for index, block in enumerate(self.blocks, start=1):
            lines.extend(
                [
                    f"### {index}. {block.name}",
                    f"- Block ID：`{block.block_id}`",
                    f"- 目标：{block.goal}",
                    f"- 范围：{', '.join(block.scope) if block.scope else '无'}",
                    f"- 非范围：{', '.join(block.out_of_scope) if block.out_of_scope else '无'}",
                    f"- 影响旧逻辑：{', '.join(block.affected_existing_behavior) if block.affected_existing_behavior else '无'}",
                    f"- 风险：{'; '.join(block.risks) if block.risks else '无'}",
                    "",
                ]
            )

        impact = document.impact_analysis
        lines.extend(
            [
                "## 3. 关键影响",
                "",
                f"- Lua UI：{', '.join(impact.lua_ui) if impact.lua_ui else '无'}",
                f"- Lua逻辑：{', '.join(impact.lua_logic) if impact.lua_logic else '无'}",
                f"- C#：{', '.join(impact.csharp) if impact.csharp else '无'}",
                f"- XLua桥接：{', '.join(impact.xlua_bridge) if impact.xlua_bridge else '无'}",
                f"- 配置表：{', '.join(impact.config_tables) if impact.config_tables else '无'}",
                f"- 资源：{', '.join(impact.assets) if impact.assets else '无'}",
                f"- 协议：{', '.join(impact.protocols) if impact.protocols else '无'}",
                f"- 红点/引导/埋点：{', '.join(impact.guide_redpoint_telemetry) if impact.guide_redpoint_telemetry else '待确认'}",
                "",
                "## 4. 候选文件改动",
                "",
            ]
        )
        for item in document.file_changes:
            lines.extend(
                [
                    f"- [{item.change_status}] `{item.path}`",
                    f"  - 职责：{item.responsibility}",
                    f"  - 核心字段：{', '.join(item.core_fields) if item.core_fields else '无'}",
                    f"  - 核心方法：{', '.join(item.core_methods) if item.core_methods else '无'}",
                    f"  - 依赖关系：{', '.join(item.dependencies) if item.dependencies else '无'}",
                ]
            )
        lines.extend(
            [
                "",
                "## 5. 风险与待确认项",
                "",
                "### 风险",
                *[f"- {item}" for item in document.risks],
                "",
                "### 待确认项",
                *[f"- {item}" for item in document.open_questions],
                "",
            ]
        )

        if self.subtasks:
            lines.extend(
                [
                    "## SubTask 列表",
                    "",
                    f"共 {len(self.subtasks)} 个 SubTask，{self.total_steps} 个步骤。",
                    "",
                ]
            )
            for index, subtask in enumerate(self.subtasks, start=1):
                lines.extend(
                    [
                        f"### {index}. {subtask.title}",
                        f"- 目标：{subtask.objective}",
                        f"- 验收：{subtask.acceptance}",
                        f"- 类型：{subtask.unit_type}",
                        f"- 需求索引：{', '.join(subtask.requirement_refs) if subtask.requirement_refs else '无'}",
                        "",
                    ]
                )

        return "\n".join(lines)
