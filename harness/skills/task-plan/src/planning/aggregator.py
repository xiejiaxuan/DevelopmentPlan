"""Aggregate agent-produced IL outputs into final review artifacts."""

from __future__ import annotations

from difflib import SequenceMatcher
import re

from plan_models import (
    DiagramSet,
    FeatureBlock,
    FileChange,
    ImpactAnalysis,
    PlanDocument,
    ProtocolRecommendation,
    RequirementInput,
    RequirementIR,
    StageDecision,
    Step,
    StructuredRequirement,
    SubTask,
    VariableCard,
)
from planning.llm_pipeline import SynthesizedPlan, default_project_profile


QUESTION_NOISE = (
    "\u6587\u6863\u672a\u660e\u786e",
    "\u672a\u660e\u786e",
    "\u9700\u8981\u786e\u8ba4",
    "\u5f85\u786e\u8ba4",
    "\u662f\u5426\u9700\u8981",
    "\u662f\u5426\u4f1a",
    "\u662f\u5426",
    "\u9700\u8981",
    "\u82e5",
)

AI_GUESS_PREFIX = "[AI推测]"


class PlanAggregator:
    def aggregate_document(
        self,
        requirement: RequirementInput,
        ir: RequirementIR,
        blocks: list[FeatureBlock],
        *,
        synthesized: SynthesizedPlan,
    ) -> PlanDocument:
        feature_summary = synthesized.feature_summary or {}
        review_payload = synthesized.review_payload or {}
        trace_context = self._trace_context(ir, synthesized)

        return PlanDocument(
            feature_goal=self._trace_text(
                feature_summary.get("feature_goal", "") or requirement.title or requirement.objective,
                trace_context,
                refs=feature_summary.get("requirement_refs", []),
                label="feature_summary.feature_goal",
            ),
            business_goal=self._trace_text(
                feature_summary.get("business_goal", "") or requirement.business_goal or requirement.objective,
                trace_context,
                refs=feature_summary.get("requirement_refs", []),
                label="feature_summary.business_goal",
            ),
            trigger_entry=self._trace_text(
                feature_summary.get("trigger_entry", ""),
                trace_context,
                refs=feature_summary.get("requirement_refs", []),
                label="feature_summary.trigger_entry",
            ),
            project_profile=synthesized.project_profile or default_project_profile(),
            trace_report=trace_context["report"],
            info_items=self._info_items(ir, synthesized),
            structured_requirement=self._structured_requirement(review_payload, trace_context),
            stage_concepts=synthesized.key_insights.state_candidates,
            variable_lifecycles=synthesized.key_insights.variable_candidates,
            stage_decisions=self._stage_decisions(review_payload, trace_context),
            state_merge_rules=list((synthesized.state_machine or {}).get("state_merge_rules", [])),
            variable_cards=self._variable_cards(review_payload, synthesized.variable_inventory, trace_context),
            redpoint_cards=self._redpoint_cards(review_payload, synthesized.redpoint_inventory, trace_context),
            impact_analysis=self._impact_analysis(review_payload, trace_context),
            protocol_recommendations=self._protocols(synthesized.recommended_protocols, trace_context),
            recommended_configs=self._configs(synthesized.recommended_configs, trace_context),
            file_changes=self._file_changes(blocks),
            ui_plan=self._trace_dict_items(synthesized.ui_plan, trace_context, ["purpose"], "ui_plan"),
            code_file_plan=self._implementation_plan(synthesized.code_file_plan),
            diagrams=DiagramSet(
                business_flow=self._business_flow_diagram(synthesized.state_machine),
                file_structure=self._file_structure_diagram(synthesized.code_file_plan),
                variable_sequence=self._variable_sequence_diagram(synthesized.variable_inventory),
            ),
            risks=self._risks(synthesized),
            open_questions=self._open_questions(review_payload, synthesized.state_machine),
            default_assumptions=[
                self._mark_ai_guess(item)
                for item in review_payload.get("structured_requirement", {}).get("default_assumptions", [])
            ],
            block_summaries=self._block_summaries(blocks, synthesized.block_plan, trace_context),
        )

    def _info_items(self, ir: RequirementIR, synthesized: SynthesizedPlan) -> list[dict]:
        cleanup = synthesized.cleaned_requirement
        removed_texts = {str(item.get("text", "")).strip() for item in cleanup.noise_removed if str(item.get("text", "")).strip()}
        filtered: list[dict] = []
        seen: set[tuple[str, str]] = set()
        banned_labels = {"文档信息", "备注", "撰写策划", "修改者", "修改日期", "修改内容", "后端负责人", "前端负责人"}
        banned_values = {"岗位", "名称", "完工日期", "撰写策划", "后端负责人", "前端负责人", "修改者", "修改日期", "修改内容", "备注", "设计目的"}
        for item in ir.info_items:
            label = str(item.label).strip()
            value = str(item.value).strip()
            if not value:
                continue
            if label in banned_labels or value in banned_values:
                continue
            if any(value == text or value in text for text in removed_texts):
                continue
            key = (label, value)
            if key in seen:
                continue
            seen.add(key)
            filtered.append(item.to_dict())
        return filtered

    def build_subtasks(self, blocks: list[FeatureBlock], feature_goal: str) -> list[SubTask]:
        subtasks = [
            SubTask(
                title="功能块校对",
                objective="校对本轮需求拆块、边界和最小改动策略。",
                acceptance="所有功能块边界、依赖和风险点已经确认。",
                unit_type="debug-rootcause",
                steps=[
                    Step(1, "read", "阅读功能块拆分、依赖关系和待确认项。"),
                    Step(2, "verify", "确认功能块没有把改动范围放大。"),
                ],
                requirement_slice={"feature": feature_goal, "goal": "功能块校对"},
                scope={"blocks": [block.block_id for block in blocks]},
                constraints={"can_write_code": False},
                requirement_refs=[f"block:{block.block_id}" for block in blocks],
            )
        ]
        for block in blocks:
            touched_files = [item.path for item in block.file_changes]
            subtasks.append(
                SubTask(
                    title=f"{block.name}开发",
                    objective=block.goal,
                    acceptance=f"{block.name} 完成，并覆盖该块定义的新功能和回归关注点。",
                    unit_type="code-develop",
                    files={"modify": touched_files},
                    steps=[
                        Step(1, "read", "阅读该子功能的范围、关键状态和旧功能影响。"),
                        Step(2, "execute", "按最小改动原则完成该子功能开发。"),
                        Step(3, "verify", "检查新增行为和旧功能影响是否都已覆盖。"),
                    ],
                    requirement_slice={"feature": feature_goal, "goal": block.goal, "block_id": block.block_id},
                    scope={"files": touched_files, "blocks": [block.block_id]},
                    constraints={"can_write_code": True},
                    requirement_refs=[f"block:{block.block_id}"] + [f"req:{item}" for item in block.requirement_refs],
                )
            )
        subtasks.append(
            SubTask(
                title="聚合检视",
                objective="检查所有功能块的联动、风险和残留缺口。",
                acceptance="关键风险、待确认项和残留 gap 已记录。",
                unit_type="code-review",
                steps=[
                    Step(1, "read", "阅读聚合文档和各功能块摘要。"),
                    Step(2, "verify", "检查跨块依赖与旧功能影响。"),
                ],
                requirement_slice={"feature": feature_goal, "goal": "聚合检视"},
                scope={"blocks": [block.block_id for block in blocks]},
                constraints={"can_write_code": False},
                requirement_refs=[f"block:{block.block_id}" for block in blocks],
            )
        )
        return subtasks

    def _structured_requirement(self, review_payload: dict, trace_context: dict) -> StructuredRequirement:
        payload = review_payload.get("structured_requirement", {})
        return StructuredRequirement(
            explicit_requirements=[
                self._trace_requirement_item(item, trace_context, f"structured_requirement.explicit_requirements[{index}]")
                for index, item in enumerate(payload.get("explicit_requirements", []))
            ],
            inferred_requirements=[
                self._mark_ai_guess(self._item_text(item))
                for item in payload.get("inferred_requirements", [])
            ],
            unclear_requirements=list(payload.get("unclear_requirements", [])),
            open_questions=self._dedupe_texts(payload.get("open_questions", [])),
            default_assumptions=self._dedupe_texts(self._mark_ai_guess(item) for item in payload.get("default_assumptions", [])),
        )

    def _stage_decisions(self, review_payload: dict, trace_context: dict) -> list[StageDecision]:
        result: list[StageDecision] = []
        for index, item in enumerate(review_payload.get("stage_table", [])):
            name = str(item.get("name", "")).strip()
            if not name:
                continue
            effects = [str(effect).strip() for effect in item.get("effects", []) if str(effect).strip()]
            reason = "；".join(effects) if effects else str(item.get("player_signal", "")).strip()
            refs = item.get("requirement_refs", [])
            result.append(
                StageDecision(
                    name=self._trace_text(name, trace_context, refs=refs, label=f"stage_table[{index}].name"),
                    stage_type="玩家可感知主状态",
                    in_main_flow=True,
                    reason=self._trace_text(reason, trace_context, refs=refs, label=f"stage_table[{index}].effects"),
                    enter_condition=self._trace_text(str(item.get("enter_condition", "")).strip(), trace_context, refs=refs, label=f"stage_table[{index}].enter_condition"),
                    exit_condition=self._trace_text(str(item.get("exit_condition", "")).strip(), trace_context, refs=refs, label=f"stage_table[{index}].exit_condition"),
                    player_signal=self._trace_text(str(item.get("player_signal", "")).strip(), trace_context, refs=refs, label=f"stage_table[{index}].player_signal"),
                )
            )
        return result

    def _variable_cards(self, review_payload: dict, inventory: list[dict], trace_context: dict) -> list[VariableCard]:
        cards = review_payload.get("variable_cards", [])
        if not cards:
            cards = inventory
        refs_by_name = {
            str(item.get("name", "")).strip(): list(item.get("requirement_refs", []))
            for item in inventory
            if str(item.get("name", "")).strip()
        }
        result: list[VariableCard] = []
        for index, item in enumerate(cards):
            name = str(item.get("name", "")).strip()
            if not name:
                continue
            refs = item.get("requirement_refs", []) or refs_by_name.get(name, [])
            result.append(
                VariableCard(
                    name=self._trace_text(name, trace_context, refs=refs, label=f"variable_cards[{index}].name"),
                    variable_type=str(item.get("variable_type", "") or "business variable"),
                    source="Agent IL synthesis",
                    initial_source=self._trace_text(str(item.get("initial_source", "")).strip(), trace_context, refs=refs, label=f"variable_cards[{index}].initial_source"),
                    storage=self._trace_text(str(item.get("storage", "")).strip(), trace_context, refs=refs, label=f"variable_cards[{index}].storage", allow_blank=True),
                    description=self._trace_text(str(item.get("concept", "")).strip(), trace_context, refs=refs, label=f"variable_cards[{index}].concept"),
                    modify_points=[self._trace_text(value, trace_context, refs=refs, label=f"variable_cards[{index}].change_points") for value in item.get("change_points", [])],
                    calculation_rules=[self._trace_text(value, trace_context, refs=refs, label=f"variable_cards[{index}].calculation_rules") for value in item.get("calculation_rules", [])],
                    use_points=[self._trace_text(value, trace_context, refs=refs, label=f"variable_cards[{index}].uses") for value in (item.get("uses", []) or item.get("use_points", []))],
                    display_points=[self._trace_text(value, trace_context, refs=refs, label=f"variable_cards[{index}].display_points") for value in item.get("display_points", [])],
                    sync_mode=self._trace_text(str(item.get("sync_mode", "")).strip(), trace_context, refs=refs, label=f"variable_cards[{index}].sync_mode", allow_blank=True),
                    risks=[self._trace_text(value, trace_context, refs=refs, label=f"variable_cards[{index}].risks") for value in item.get("risks", [])],
                    requirement_refs=list(refs),
                )
            )
        return result

    def _redpoint_cards(self, review_payload: dict, inventory: list[dict], trace_context: dict) -> list[dict]:
        cards = list(review_payload.get("redpoint_cards", []))
        if cards:
            refs_by_name = {
                str(item.get("name", "")).strip(): list(item.get("requirement_refs", []))
                for item in inventory
                if str(item.get("name", "")).strip()
            }
            cards = [
                {**item, "requirement_refs": item.get("requirement_refs", []) or refs_by_name.get(str(item.get("name", "")).strip(), [])}
                for item in cards
            ]
        return self._trace_dict_items(cards or list(inventory), trace_context, ["concept", "initial_source"], "redpoint_cards")

    def _impact_analysis(self, review_payload: dict, trace_context: dict) -> ImpactAnalysis:
        impact = ImpactAnalysis()
        for index, item in enumerate(review_payload.get("impact_analysis", [])):
            target = str(item.get("target", "")).strip()
            description = str(item.get("description", "")).strip()
            if target or description:
                refs = item.get("requirement_refs", [])
                text = "：".join(part for part in (target, description) if part)
                impact.guide_redpoint_telemetry.append(
                    self._trace_text(text, trace_context, refs=refs, label=f"impact_analysis[{index}]")
                )
        return impact

    def _protocols(self, items: list[dict], trace_context: dict) -> list[ProtocolRecommendation]:
        result: list[ProtocolRecommendation] = []
        for index, item in enumerate(items):
            name = str(item.get("name", "")).strip()
            if not name:
                continue
            refs = item.get("requirement_refs", [])
            result.append(
                ProtocolRecommendation(
                    name=self._trace_text(name, trace_context, refs=refs, label=f"recommended_protocols[{index}].name"),
                    direction=str(item.get("direction", "") or "request + push"),
                    trigger=self._trace_text(str(item.get("trigger", "") or item.get("purpose", "")).strip(), trace_context, refs=refs, label=f"recommended_protocols[{index}].trigger"),
                    changed_variables=[self._trace_text(value, trace_context, refs=refs, label=f"recommended_protocols[{index}].sync_contents") for value in item.get("sync_contents", [])],
                    description=self._trace_text(str(item.get("purpose", "")).strip(), trace_context, refs=refs, label=f"recommended_protocols[{index}].purpose"),
                    request_fields=list(item.get("request_fields", [])),
                    response_fields=list(item.get("response_fields", [])),
                    push_fields=list(item.get("push_fields", [])),
                    handlers=list(item.get("handlers", [])),
                    error_states=list(item.get("error_states", [])),
                    related_blocks=list(item.get("related_blocks", [])),
                    requirement_refs=[ref for ref in refs if ref in trace_context["valid_refs"]],
                )
            )
        return result

    def _configs(self, items: list[dict], trace_context: dict) -> list[dict]:
        return self._trace_dict_items(items, trace_context, ["purpose"], "recommended_configs")

    def _implementation_plan(self, items: list[dict]) -> list[dict]:
        cleaned: list[dict] = []
        for item in items or []:
            if not isinstance(item, dict):
                continue
            copied = dict(item)
            for field in ("name", "responsibility", "notes"):
                if field in copied:
                    copied[field] = self._normalize_ai_guess_marker(str(copied.get(field, "")).strip())
            cleaned.append(copied)
        return cleaned

    def _file_changes(self, blocks: list[FeatureBlock]) -> list[FileChange]:
        changes: list[FileChange] = []
        for block in blocks:
            for item in block.file_changes:
                existing = next((change for change in changes if change.path == item.path), None)
                if existing is None:
                    changes.append(item)
                    continue
                existing.core_fields = self._dedupe_texts(existing.core_fields + item.core_fields)
                existing.core_methods = self._dedupe_texts(existing.core_methods + item.core_methods)
                existing.dependencies = self._dedupe_texts(existing.dependencies + item.dependencies)
                existing.core_field_details.update(item.core_field_details)
                existing.core_method_details.update(item.core_method_details)
        return changes

    def _risks(self, synthesized: SynthesizedPlan) -> list[str]:
        state_gaps = list((synthesized.state_machine or {}).get("confirmation_gaps", []))
        return self._dedupe_texts(state_gaps + list(synthesized.review_payload.get("structured_requirement", {}).get("open_questions", [])))

    def _open_questions(self, review_payload: dict, state_machine: dict) -> list[str]:
        items = list(review_payload.get("structured_requirement", {}).get("open_questions", []))
        items.extend(list(state_machine.get("confirmation_gaps", [])))
        return self._dedupe_texts(items)

    def _trace_context(self, ir: RequirementIR, synthesized: SynthesizedPlan) -> dict:
        source_texts = [ir.raw_text]
        valid_refs: set[str] = set()
        ref_texts: dict[str, str] = {}
        for item in ir.atomic_requirements:
            valid_refs.add(item.req_id)
            ref_texts[item.req_id] = item.text
            source_texts.append(item.text)
        for item in synthesized.cleaned_requirement.normalized_requirements:
            req_id = str(item.get("req_id", "")).strip()
            raw_text = str(item.get("raw_text", "")).strip()
            if req_id:
                valid_refs.add(req_id)
                ref_texts[req_id] = raw_text
            if raw_text:
                source_texts.append(raw_text)
        return {
            "valid_refs": valid_refs,
            "ref_texts": ref_texts,
            "source_texts": [text for text in source_texts if text],
            "report": {
                "policy": "Final displayed facts should be backed by requirement_refs or exact source text. [AI推测] is reserved for explicit agent-inferred requirement gaps.",
                "validated_count": 0,
                "inferred_count": 0,
                "missing_trace_count": 0,
                "missing_trace_items": [],
            },
        }

    def _trace_requirement_item(self, item, trace_context: dict, label: str) -> str:
        return self._trace_text(
            self._item_text(item),
            trace_context,
            refs=self._item_refs(item),
            label=label,
        )

    def _trace_dict_items(self, items: list[dict], trace_context: dict, text_fields: list[str], label: str) -> list[dict]:
        traced: list[dict] = []
        for index, item in enumerate(items or []):
            if not isinstance(item, dict):
                continue
            refs = item.get("requirement_refs", []) or item.get("scope_requirements", [])
            copied = dict(item)
            for field in text_fields:
                if field in copied:
                    copied[field] = self._trace_text(
                        str(copied.get(field, "")).strip(),
                        trace_context,
                        refs=refs,
                        label=f"{label}[{index}].{field}",
                        allow_blank=True,
                    )
            for field in ("contents", "sync_contents", "key_actions", "entry_points", "related_states", "related_rules", "affected_ui", "on_conditions", "off_conditions", "display_points"):
                if isinstance(copied.get(field), list):
                    copied[field] = [
                        self._trace_text(value, trace_context, refs=refs, label=f"{label}[{index}].{field}")
                        for value in copied[field]
                    ]
            return_refs = [ref for ref in refs if ref in trace_context["valid_refs"]]
            copied["requirement_refs"] = return_refs
            traced.append(copied)
        return traced

    def _trace_text(self, text, trace_context: dict, *, refs=None, label: str, allow_blank: bool = False) -> str:
        value = str(text).strip()
        if not value:
            return "" if allow_blank else value
        if self._is_ai_guess(value):
            trace_context["report"]["inferred_count"] += 1
            return value
        if self._refs_are_valid(refs, trace_context) or self._has_exact_source_text(value, trace_context):
            trace_context["report"]["validated_count"] += 1
            return value
        trace_context["report"]["missing_trace_count"] += 1
        trace_context["report"]["missing_trace_items"].append({"label": label, "text": value})
        return value

    def _refs_are_valid(self, refs, trace_context: dict) -> bool:
        if not refs:
            return False
        return any(str(ref).strip() in trace_context["valid_refs"] for ref in refs)

    def _has_exact_source_text(self, value: str, trace_context: dict) -> bool:
        if len(value) < 4:
            return False
        return any(value in source for source in trace_context["source_texts"])

    def _item_text(self, item) -> str:
        if isinstance(item, dict):
            return str(item.get("text", "") or item.get("raw_text", "")).strip()
        return str(item).strip()

    def _item_refs(self, item) -> list[str]:
        if isinstance(item, dict):
            return list(item.get("requirement_refs", []) or item.get("source_refs", []))
        return []

    def _mark_ai_guess(self, text) -> str:
        value = self._normalize_ai_guess_marker(text)
        if not value or self._is_ai_guess(value):
            return value
        return f"{AI_GUESS_PREFIX} {value}"

    def _is_ai_guess(self, text: str) -> bool:
        value = str(text).strip()
        return value.startswith(AI_GUESS_PREFIX) or value.startswith("[AI猜测]")

    def _strip_ai_guess(self, text: str) -> str:
        value = self._normalize_ai_guess_marker(text)
        if value.startswith(AI_GUESS_PREFIX):
            return value[len(AI_GUESS_PREFIX) :].strip()
        return value

    def _normalize_ai_guess_marker(self, text) -> str:
        value = str(text).strip()
        if not value:
            return value
        aliases = ("[AI猜测]", "AI推测：", "AI推测:", "AI猜测：", "AI猜测:")
        for alias in aliases:
            if value.startswith(alias):
                return f"{AI_GUESS_PREFIX} {value[len(alias):].strip()}"
        lowered = value.lower()
        for prefix in ("pending-review:", "pending-review：", "[pending-review]", "pending-review "):
            if lowered.startswith(prefix):
                return f"{AI_GUESS_PREFIX} {value[len(prefix):].strip()}"
        return value

    def _dedupe_texts(self, items) -> list[str]:
        result: list[str] = []
        normalized_seen: list[str] = []
        for item in items or []:
            text = str(item).strip()
            if not text:
                continue
            normalized = self._normalize_question(text)
            if not normalized:
                continue
            if any(self._is_same_question(normalized, seen) for seen in normalized_seen):
                continue
            normalized_seen.append(normalized)
            result.append(text)
        return result

    def _normalize_question(self, text: str) -> str:
        normalized = text.strip().lower()
        for noise in QUESTION_NOISE:
            normalized = normalized.replace(noise, "")
        return re.sub(r"[\W_]+", "", normalized)

    def _is_same_question(self, left: str, right: str) -> bool:
        if left == right:
            return True
        if SequenceMatcher(None, left, right).ratio() >= 0.80:
            return True
        unigram_stats = self._gram_stats(left, right, size=1)
        bigram_stats = self._gram_stats(left, right, size=2)
        if bigram_stats is None or unigram_stats is None:
            return False
        if bigram_stats["coverage"] >= 0.55 and bigram_stats["jaccard"] >= 0.30:
            return True
        return (
            unigram_stats["coverage"] >= 0.50
            and bigram_stats["coverage"] >= 0.32
            and bigram_stats["jaccard"] >= 0.18
        )

    def _gram_stats(self, left: str, right: str, size: int) -> dict[str, float] | None:
        left_grams = self._char_grams(left, size=size)
        right_grams = self._char_grams(right, size=size)
        if not left_grams or not right_grams:
            return None
        overlap = len(left_grams & right_grams)
        union = len(left_grams | right_grams)
        shorter = min(len(left_grams), len(right_grams))
        return {
            "jaccard": overlap / union if union else 0.0,
            "coverage": overlap / shorter if shorter else 0.0,
        }

    def _char_grams(self, value: str, size: int = 2) -> set[str]:
        compact = re.sub(r"\W+", "", value)
        return {compact[index : index + size] for index in range(max(0, len(compact) - size + 1))}

    def _block_summaries(self, blocks: list[FeatureBlock], block_plan: list[dict], trace_context: dict | None = None) -> list[dict]:
        spec_by_id = {item.get("block_id"): item for item in block_plan}
        summaries: list[dict] = []
        for block in blocks:
            spec = spec_by_id.get(block.block_id, {})
            refs = block.requirement_refs or list(spec.get("requirement_refs", [])) or list(spec.get("scope_requirements", []))
            def trace(value, label):
                if trace_context is None:
                    return value
                return self._trace_text(value, trace_context, refs=refs, label=f"block_plan.{block.block_id}.{label}")
            summaries.append(
                {
                    "block_id": block.block_id,
                    "name": self._normalize_ai_guess_marker(block.name),
                    "goal": trace(block.goal, "goal"),
                    "key_actions": [
                        self._normalize_ai_guess_marker(trace(item, "key_actions"))
                        for item in (list(spec.get("key_actions", [])) or block.scope[:3])
                    ],
                    "stage_names": list(spec.get("related_states", [])),
                    "variable_names": list(spec.get("related_variables", [])),
                    "summary": trace(block.summary or spec.get("summary", ""), "summary"),
                    "requirement_refs": block.requirement_refs,
                    "scope": block.scope,
                    "detail_sections": self._normalize_detail_sections(block.detail_sections),
                    "out_of_scope": block.out_of_scope,
                    "ui_units": list(spec.get("ui_units", [])),
                    "affected_existing_behavior": block.affected_existing_behavior,
                    "risks": [self._mark_ai_guess(item) for item in block.risks],
                    "file_changes": [item.to_dict() for item in block.file_changes],
                }
            )
        return summaries

    def _normalize_detail_sections(self, sections: list[dict]) -> list[dict]:
        normalized: list[dict] = []
        for section in sections or []:
            if not isinstance(section, dict):
                continue
            copied = dict(section)
            section_type = str(copied.get("section_type", "")).strip().lower()
            should_mark_ai = section_type in {"risk", "question"}
            items = []
            for item in copied.get("items", []) or []:
                if isinstance(item, dict):
                    item_copy = dict(item)
                    text = str(item_copy.get("text", "")).strip()
                    item_copy["text"] = self._mark_ai_guess(text) if should_mark_ai else self._normalize_ai_guess_marker(text)
                    items.append(item_copy)
                else:
                    text = str(item).strip()
                    items.append(self._mark_ai_guess(text) if should_mark_ai else self._normalize_ai_guess_marker(text))
            copied["items"] = items
            for field in ("design_notes", "acceptance_checks"):
                if isinstance(copied.get(field), list):
                    copied[field] = [
                        self._normalize_ai_guess_marker(str(item).strip())
                        for item in copied[field]
                    ]
            normalized.append(copied)
        return normalized

    def _business_flow_diagram(self, state_machine: dict) -> str:
        states = list(state_machine.get("ordered_states", []))
        transitions = list(state_machine.get("transitions", []))
        if not states:
            return "flowchart LR\n    A[待补充状态机]"
        lines = ["flowchart LR"]
        for index, state in enumerate(states, start=1):
            lines.append(f'    S{index}["{state}"]')
        for transition in transitions:
            from_state = transition.get("from")
            to_state = transition.get("to")
            if from_state in states and to_state in states:
                lines.append(
                    f'    S{states.index(from_state)+1} -->|"{transition.get("trigger", "")}"| S{states.index(to_state)+1}'
                )
        return "\n".join(lines)

    def _file_structure_diagram(self, code_file_plan: list[dict]) -> str:
        if not code_file_plan:
            return "flowchart TD\n    A[待补充代码职责规划]"
        lines = ["flowchart TD", '    Root["Code Plan"]']
        for index, item in enumerate(code_file_plan, start=1):
            module_label = self._display_file_name(item.get("path") or item.get("name", ""))
            lines.append(f'    M{index}["{module_label}"]')
            lines.append(f"    Root --> M{index}")
            functions = item.get("planned_functions", []) or item.get("functions", [])
            for func_index, function in enumerate(functions[:8], start=1):
                if isinstance(function, dict):
                    function_name = function.get("name", "")
                    purpose = function.get("purpose", "")
                    label = f"{function_name}\\n{purpose[:60]}"
                else:
                    label = str(function)
                lines.append(f'    M{index}F{func_index}["{label}"]')
                lines.append(f"    M{index} --> M{index}F{func_index}")
        return "\n".join(lines)

    def _display_file_name(self, value: str) -> str:
        text = str(value or "").strip()
        if not text:
            return ""
        if "|" in text:
            target, label = [part.strip() for part in text.split("|", 1)]
            return f"{self._display_file_name(target)}|{label}"
        normalized = text.replace("\\", "/").rstrip("/")
        return normalized.split("/")[-1] or text

    def _variable_sequence_diagram(self, inventory: list[dict]) -> str:
        if not inventory:
            return "sequenceDiagram\n    participant Review as Review\n    Review-->>Review: 待补充变量交互"
        lines = ["sequenceDiagram", "    participant Client as Client", "    participant Server as Server"]
        for item in inventory[:4]:
            name = item.get("name", "")
            source = str(item.get("initial_source", ""))
            if "服务器" in source:
                lines.append(f"    Server-->>Client: sync {name}")
            else:
                lines.append(f"    Client->>Client: derive {name}")
            for change in item.get("change_points", [])[:3]:
                lines.append(f"    Client->>Client: change {name}: {change}")
            for use in item.get("uses", [])[:2]:
                lines.append(f"    Client->>Client: use {name}: {use}")
            for display in item.get("display_points", [])[:2]:
                lines.append(f"    Client-->>Client: display {name}: {display}")
        return "\n".join(lines)
