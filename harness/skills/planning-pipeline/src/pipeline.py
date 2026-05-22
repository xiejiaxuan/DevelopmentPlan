"""Compose task-plan and test-plan artifacts into a delivery plan."""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Optional


CURRENT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = CURRENT_DIR.parents[2]
TASK_PLAN_SRC = PROJECT_ROOT / "skills" / "task-plan" / "src"
TASK_MANAGER_SRC = PROJECT_ROOT / "skills" / "task-manager" / "src"

for candidate in (TASK_PLAN_SRC, TASK_MANAGER_SRC, PROJECT_ROOT):
    path = str(candidate)
    if path not in sys.path:
        sys.path.insert(0, path)

from planner import Planner  # type: ignore  # noqa: E402
from plan_models import Plan, SubTask  # type: ignore  # noqa: E402
from task_manager import TaskManager  # type: ignore  # noqa: E402


@dataclass
class CaseSummary:
    id: str
    priority: str
    case_type: str
    title: str
    assertions: list[str] = field(default_factory=list)
    suggested_command: str = ""
    execution_skill: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DeliveryBinding:
    subtask_title: str
    subtask_objective: str
    unit_cases: list[str] = field(default_factory=list)
    flow_cases: list[str] = field(default_factory=list)
    assertions: list[str] = field(default_factory=list)
    done_gate: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class PlanningPipeline:
    """Build, save, and apply delivery plans."""

    def __init__(
        self,
        project_path: Optional[str] = None,
        db_path: Optional[str] = None,
        planner: Optional[Planner] = None,
    ):
        self.project_path = project_path or os.getcwd()
        self.db_path = db_path
        self.planner = planner or Planner(project_path=self.project_path, db_path=db_path)
        self.tm = TaskManager(db_path=db_path)

    def compose(
        self,
        plan_json: str,
        *,
        test_plan_json: Optional[str] = None,
        output_dir: Optional[str] = None,
        confirmed: bool = True,
        save: bool = True,
    ) -> dict[str, Any]:
        plan = self.planner.load_scope_plan(plan_json)
        if confirmed or not plan.subtasks:
            plan = self.planner.decompose_scope_plan(plan, confirmed=True)

        test_plan = self._load_json(test_plan_json) if test_plan_json else {}
        unit_cases = self._case_summaries(test_plan.get("unit_cases", []), "unit")
        flow_cases = self._case_summaries(test_plan.get("flow_cases", []), "flow")
        bindings = self._build_bindings(plan.subtasks, unit_cases, flow_cases)
        plan_feedback = self._build_plan_feedback(plan, test_plan, bindings)
        blockers = list(test_plan.get("blockers", [])) + [
            item for item in plan_feedback if item.get("severity") == "blocking"
        ]
        quality_gate = self._quality_gate(test_plan, blockers, bindings)

        delivery_plan = {
            "schema_version": "delivery-plan.v1",
            "source": {
                "plan_json": self._public_path(plan_json),
                "test_plan_json": self._public_path(test_plan_json) if test_plan_json else "",
                "ticket": plan.requirement_input.ticket if plan.requirement_input else "",
                "title": plan.requirement_input.title if plan.requirement_input else plan.objective,
            },
            "summary": {
                "objective": plan.objective,
                "stage": "delivery_composed",
                "subtask_count": len(plan.subtasks),
                "unit_case_count": len(unit_cases),
                "flow_case_count": len(flow_cases),
                "blocking_feedback_count": len(blockers),
            },
            "subtasks": [item.to_dict() for item in plan.subtasks],
            "test_cases": {
                "unit_cases": [item.to_dict() for item in unit_cases],
                "flow_cases": [item.to_dict() for item in flow_cases],
            },
            "bindings": [item.to_dict() for item in bindings],
            "plan_feedback": plan_feedback,
            "blockers": blockers,
            "quality_gate": quality_gate,
            "task_manager": {
                "apply_allowed": quality_gate["passed"],
                "insert_before_delivery": True,
            },
        }
        if save:
            paths = self.save_delivery_plan(delivery_plan, output_dir or self._default_output_dir(plan_json))
            delivery_plan["paths"] = paths
        return delivery_plan

    def save_delivery_plan(self, delivery_plan: dict[str, Any], output_dir: str | Path) -> dict[str, str]:
        directory = Path(output_dir)
        directory.mkdir(parents=True, exist_ok=True)
        json_path = directory / "delivery-plan.json"
        markdown_path = directory / "delivery-plan.md"
        json_path.write_text(json.dumps(delivery_plan, ensure_ascii=False, indent=2), encoding="utf-8")
        markdown_path.write_text(self.render_markdown(delivery_plan), encoding="utf-8")
        return {
            "json_path": self._public_path(str(json_path)),
            "markdown_path": self._public_path(str(markdown_path)),
        }

    def load_delivery_plan(self, delivery_plan_json: str) -> dict[str, Any]:
        return self._load_json(delivery_plan_json)

    def apply(
        self,
        delivery_plan_json: str,
        *,
        project: Optional[str] = None,
        allow_blockers: bool = False,
    ) -> dict[str, Any]:
        delivery_plan = self.load_delivery_plan(delivery_plan_json)
        if not allow_blockers and not delivery_plan.get("quality_gate", {}).get("passed"):
            raise ValueError("Delivery plan quality gate failed; fix blockers or pass allow_blockers.")

        source = delivery_plan.get("source", {})
        plan_json = source.get("plan_json")
        if not plan_json:
            raise ValueError("Delivery plan missing source.plan_json.")
        plan_path = self._resolve_path(plan_json, Path(delivery_plan_json).parent)
        plan = self.planner.load_scope_plan(str(plan_path))
        if not plan.subtasks:
            plan = self.planner.decompose_scope_plan(plan, confirmed=True)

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
                "requirement_ir_path": plan.ir_path,
                "block_paths": plan.block_paths,
                "plan_doc_path": plan.plan_doc_path,
                "plan_html_path": plan.plan_html_path,
                "plan_state_path": self._public_path(str(plan_path)),
                "test_plan_path": source.get("test_plan_json", ""),
                "delivery_plan_path": self._public_path(str(Path(delivery_plan_json))),
                "delivery_plan_summary": delivery_plan.get("summary", {}),
                "output_dir": plan.output_dir or self._public_path(str(plan_path.parent)),
            },
            metadata={"source_type": requirement.source_type, "pipeline": "planning-pipeline"},
        )
        task_id = task["task_id"]
        binding_by_title = {item["subtask_title"]: item for item in delivery_plan.get("bindings", [])}
        for subtask in plan.subtasks:
            binding = binding_by_title.get(subtask.title, {})
            self.tm.add_subtask(
                task_id,
                subtask.objective,
                subtask.acceptance,
                subtask.unit_type,
                title=subtask.title,
                files=subtask.files,
                steps=[step.to_dict() for step in subtask.steps],
                metadata={"delivery_binding": binding},
                requirement_slice=subtask.requirement_slice,
                scope=subtask.scope,
                constraints=subtask.constraints,
                requirement_refs=subtask.requirement_refs,
                insert_before_delivery=True,
            )

        if self._has_p0_flow(delivery_plan):
            self.tm.add_subtask(
                task_id,
                "执行交付前 P0 流程测试，并记录结果与阻塞项。",
                "所有 P0 flow case 已执行或明确豁免，阻塞问题已记录。",
                "testing",
                title="交付流程测试",
                metadata={"flow_cases": self._p0_flow_ids(delivery_plan)},
                constraints={"can_write_code": False, "can_write_tests": True},
                requirement_refs=["delivery-plan.flow_cases"],
                insert_before_delivery=True,
            )

        return {
            "task_id": task_id,
            "subtask_count": len(plan.subtasks),
            "delivery_plan_path": str(Path(delivery_plan_json)),
            "quality_gate": delivery_plan.get("quality_gate", {}),
        }

    def apply_change(
        self,
        task_id: str,
        delivery_plan_json: str,
        *,
        allow_blockers: bool = False,
    ) -> dict[str, Any]:
        delivery_plan = self.load_delivery_plan(delivery_plan_json)
        if not allow_blockers and not delivery_plan.get("quality_gate", {}).get("passed"):
            raise ValueError("Change delivery plan quality gate failed; fix blockers or pass allow_blockers.")

        source = delivery_plan.get("source", {})
        plan_json = source.get("plan_json")
        if not plan_json:
            raise ValueError("Delivery plan missing source.plan_json.")
        plan_path = self._resolve_path(plan_json, Path(delivery_plan_json).parent)
        plan = self.planner.load_scope_plan(str(plan_path))
        if not plan.subtasks:
            plan = self.planner.decompose_scope_plan(plan, confirmed=True)

        binding_by_title = {item["subtask_title"]: item for item in delivery_plan.get("bindings", [])}
        inserted_ids: list[str] = []
        for subtask in plan.subtasks:
            binding = binding_by_title.get(subtask.title, {})
            result = self.tm.add_subtask(
                task_id,
                subtask.objective,
                subtask.acceptance,
                subtask.unit_type,
                title=subtask.title,
                files=subtask.files,
                steps=[step.to_dict() for step in subtask.steps],
                metadata={
                    "pipeline": "planning-pipeline",
                    "source": "change-request",
                    "plan_state_path": self._public_path(str(plan_path)),
                    "test_plan_path": source.get("test_plan_json", ""),
                    "delivery_plan_path": self._public_path(str(Path(delivery_plan_json))),
                    "delivery_binding": binding,
                },
                requirement_slice=subtask.requirement_slice,
                scope=subtask.scope,
                constraints=subtask.constraints,
                requirement_refs=subtask.requirement_refs,
                insert_before_delivery=True,
            )
            if not result.get("success"):
                return result
            inserted_ids.append(result["subtask_id"])

        if inserted_ids:
            task = self.tm.get_task(task_id)
            if task is not None:
                task.set_current_subtask(inserted_ids[0])
                self.tm.db.update(task.task_id, task.to_dict())

        return {
            "success": True,
            "task_id": task_id,
            "subtask_ids": inserted_ids,
            "delivery_plan_path": self._public_path(str(Path(delivery_plan_json))),
            "quality_gate": delivery_plan.get("quality_gate", {}),
        }

    def apply_bugfix(
        self,
        task_id: str,
        *,
        root_cause: str,
        test_plan_json: str,
        title: str = "修复已定位 bug",
        objective: Optional[str] = None,
        allow_blockers: bool = False,
    ) -> dict[str, Any]:
        test_plan = self._load_json(test_plan_json)
        quality_gate = test_plan.get("quality_gate", {})
        if not allow_blockers and quality_gate and not quality_gate.get("passed", False):
            raise ValueError("Bugfix test plan quality gate failed; fix blockers or pass allow_blockers.")

        case_ids = self._all_case_ids(test_plan)
        p0_case_ids = self._priority_case_ids(test_plan, "P0")
        resolved_objective = objective or f"根据已定位根因修复 bug：{root_cause[:120]}"
        acceptance = "修复根因，并通过 test-plan 生成的验证用例。"
        if p0_case_ids:
            acceptance += " 必须通过 P0 用例：" + ", ".join(p0_case_ids)

        result = self.tm.add_subtask(
            task_id,
            resolved_objective,
            acceptance,
            "code-develop",
            title=title,
            metadata={
                "pipeline": "planning-pipeline",
                "source": "bug-rootcause",
                "root_cause": root_cause,
                "test_plan_path": self._public_path(test_plan_json),
                "test_case_ids": case_ids,
                "p0_case_ids": p0_case_ids,
                "quality_gate": quality_gate,
            },
            constraints={
                "can_write_code": True,
                "must_run_test_cases": case_ids,
            },
            requirement_refs=["search-bug.root_cause", "test-plan.bugfix_cases"],
            insert_before_delivery=True,
        )
        if not result.get("success"):
            return result
        task = self.tm.get_task(task_id)
        if task is not None:
            task.set_current_subtask(result["subtask_id"])
            self.tm.db.update(task.task_id, task.to_dict())
        return {
            "success": True,
            "task_id": task_id,
            "subtask_id": result["subtask_id"],
            "title": title,
            "test_case_ids": case_ids,
            "p0_case_ids": p0_case_ids,
            "quality_gate": quality_gate,
        }

    def render_markdown(self, delivery_plan: dict[str, Any]) -> str:
        lines = [
            f"# {delivery_plan.get('source', {}).get('title') or 'Delivery Plan'}",
            "",
            "## Summary",
            "",
        ]
        for key, value in delivery_plan.get("summary", {}).items():
            lines.append(f"- {key}: {value}")
        lines.extend(["", "## SubTasks", ""])
        for index, subtask in enumerate(delivery_plan.get("subtasks", []), start=1):
            lines.extend(
                [
                    f"### {index}. {subtask.get('title', '')}",
                    f"- Type: `{subtask.get('unit_type', '')}`",
                    f"- Objective: {subtask.get('objective', '')}",
                    f"- Acceptance: {subtask.get('acceptance', '')}",
                    "",
                ]
            )
        lines.extend(["## Bindings", ""])
        for binding in delivery_plan.get("bindings", []):
            lines.extend(
                [
                    f"### {binding.get('subtask_title', '')}",
                    f"- Unit cases: {', '.join(binding.get('unit_cases', [])) or 'none'}",
                    f"- Flow cases: {', '.join(binding.get('flow_cases', [])) or 'none'}",
                    f"- Assertions: {len(binding.get('assertions', []))}",
                    "",
                ]
            )
        if delivery_plan.get("plan_feedback"):
            lines.extend(["## Plan Feedback", ""])
            for item in delivery_plan["plan_feedback"]:
                lines.append(f"- [{item.get('severity')}] {item.get('issue')}")
            lines.append("")
        lines.extend(["## Quality Gate", ""])
        quality_gate = delivery_plan.get("quality_gate", {})
        lines.append(f"- Passed: `{quality_gate.get('passed', False)}`")
        for failure in quality_gate.get("blocking_failures", []):
            lines.append(f"- Blocking: {failure}")
        return "\n".join(lines)

    def _case_summaries(self, cases: list[dict[str, Any]], case_type: str) -> list[CaseSummary]:
        values: list[CaseSummary] = []
        for index, case in enumerate(cases, start=1):
            case_id = str(case.get("id") or f"{case_type.upper()}-{index:03d}")
            values.append(
                CaseSummary(
                    id=case_id,
                    priority=str(case.get("priority") or "P1"),
                    case_type=case_type,
                    title=str(case.get("target") or case.get("flow") or case.get("title") or case_id),
                    assertions=[str(item) for item in case.get("assertions", [])],
                    suggested_command=str(case.get("suggested_command") or ""),
                    execution_skill=str(case.get("execution_skill") or case.get("tool") or ""),
                )
            )
        return values

    def _build_bindings(
        self,
        subtasks: list[SubTask],
        unit_cases: list[CaseSummary],
        flow_cases: list[CaseSummary],
    ) -> list[DeliveryBinding]:
        p0_units = [case.id for case in unit_cases if case.priority == "P0"]
        p0_flows = [case.id for case in flow_cases if case.priority == "P0"]
        bindings: list[DeliveryBinding] = []
        for subtask in subtasks:
            related_units = self._match_cases(subtask, unit_cases) or p0_units
            related_flows = self._match_cases(subtask, flow_cases)
            if subtask.unit_type == "code-review":
                related_flows = related_flows or p0_flows
            assertions = []
            for case in unit_cases + flow_cases:
                if case.id in set(related_units + related_flows):
                    assertions.extend(case.assertions)
            bindings.append(
                DeliveryBinding(
                    subtask_title=subtask.title,
                    subtask_objective=subtask.objective,
                    unit_cases=related_units,
                    flow_cases=related_flows,
                    assertions=assertions,
                    done_gate={
                        "code_done": subtask.unit_type == "code-develop",
                        "review_required": subtask.unit_type in {"code-develop", "code-review"},
                        "required_cases": related_units + related_flows,
                    },
                )
            )
        return bindings

    def _match_cases(self, subtask: SubTask, cases: list[CaseSummary]) -> list[str]:
        haystack = " ".join(
            [
                subtask.title,
                subtask.objective,
                " ".join(subtask.requirement_refs),
                " ".join(subtask.scope.get("files", [])),
            ]
        ).lower()
        matched = []
        for case in cases:
            needle = f"{case.title} {' '.join(case.assertions)}".lower()
            if any(token and token in haystack for token in self._tokens(needle)):
                matched.append(case.id)
        return matched

    def _tokens(self, text: str) -> list[str]:
        raw = text.replace("/", " ").replace("\\", " ").replace("_", " ").replace("-", " ").split()
        return [item for item in raw if len(item) >= 3][:20]

    def _build_plan_feedback(
        self,
        plan: Plan,
        test_plan: dict[str, Any],
        bindings: list[DeliveryBinding],
    ) -> list[dict[str, Any]]:
        feedback = list(test_plan.get("plan_feedback", []))
        if test_plan and not test_plan.get("quality_gate", {}).get("passed", False):
            feedback.append(
                {
                    "id": "PF-QUALITY-GATE",
                    "severity": "blocking",
                    "source": "test-plan.quality_gate",
                    "issue": "test-plan quality gate has not passed",
                    "required_plan_fix": "修复 test-plan 中的 P0 缺口，或回到 task-plan 补齐不可测试的阶段/变量/协议。",
                    "affected_cases": [],
                }
            )
        for binding in bindings:
            if not binding.unit_cases and not binding.flow_cases:
                feedback.append(
                    {
                        "id": f"PF-NO-CASE-{len(feedback) + 1}",
                        "severity": "warning",
                        "source": f"subtask:{binding.subtask_title}",
                        "issue": "subTask has no directly bound test cases",
                        "required_plan_fix": "补充 test-plan coverage_map 或调整 subTask requirement_refs。",
                        "affected_cases": [],
                    }
                )
        if not plan.document or not plan.document.stage_decisions:
            feedback.append(
                {
                    "id": "PF-MISSING-STAGE",
                    "severity": "blocking",
                    "source": "plan.stage_decisions",
                    "issue": "plan has no stage decisions for test binding",
                    "required_plan_fix": "回到 task-plan 补齐业务阶段。",
                    "affected_cases": [],
                }
            )
        return feedback

    def _quality_gate(
        self,
        test_plan: dict[str, Any],
        blockers: list[Any],
        bindings: list[DeliveryBinding],
    ) -> dict[str, Any]:
        failed_items: list[str] = []
        if test_plan and not test_plan.get("quality_gate", {}).get("passed", False):
            failed_items.append("test-plan quality gate failed")
        if blockers:
            failed_items.append("blocking feedback exists")
        if not bindings:
            failed_items.append("no subtask bindings generated")
        return {
            "passed": not failed_items,
            "failed_items": failed_items,
            "blocking_failures": [str(item) for item in blockers],
        }

    def _has_p0_flow(self, delivery_plan: dict[str, Any]) -> bool:
        return bool(self._p0_flow_ids(delivery_plan))

    def _p0_flow_ids(self, delivery_plan: dict[str, Any]) -> list[str]:
        return [
            case.get("id", "")
            for case in delivery_plan.get("test_cases", {}).get("flow_cases", [])
            if case.get("priority") == "P0"
        ]

    def _all_case_ids(self, test_plan: dict[str, Any]) -> list[str]:
        ids: list[str] = []
        for section in ("unit_cases", "flow_cases"):
            for case in test_plan.get(section, []):
                case_id = str(case.get("id") or "").strip()
                if case_id and case_id not in ids:
                    ids.append(case_id)
        return ids

    def _priority_case_ids(self, test_plan: dict[str, Any], priority: str) -> list[str]:
        ids: list[str] = []
        for section in ("unit_cases", "flow_cases"):
            for case in test_plan.get(section, []):
                if case.get("priority") != priority:
                    continue
                case_id = str(case.get("id") or "").strip()
                if case_id and case_id not in ids:
                    ids.append(case_id)
        return ids

    def _load_json(self, path: Optional[str]) -> dict[str, Any]:
        if not path:
            return {}
        return json.loads(Path(path).read_text(encoding="utf-8"))

    def _default_output_dir(self, plan_json: str) -> Path:
        return Path(plan_json).resolve().parent

    def _public_path(self, path: Optional[str]) -> str:
        if not path:
            return ""
        try:
            return Path(path).resolve().relative_to(PROJECT_ROOT).as_posix()
        except ValueError:
            return str(path)

    def _resolve_path(self, path: str, base_dir: Path) -> Path:
        candidate = Path(path)
        if candidate.exists():
            return candidate
        project_candidate = PROJECT_ROOT / path
        if project_candidate.exists():
            return project_candidate
        return base_dir / path
