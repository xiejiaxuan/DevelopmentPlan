"""
Task executor loop.

This module provides a task-manager-friendly adapter around a generic
"developer -> checker" execution loop. The loop can also be invoked directly
without task-manager by passing a plain request dict.
"""
from __future__ import annotations

import os
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional, Protocol


_CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(_CURRENT_DIR)))
_TASK_MANAGER_SRC = os.path.join(_PROJECT_ROOT, "skills", "task-manager", "src")

for candidate in (_TASK_MANAGER_SRC, _PROJECT_ROOT, _CURRENT_DIR):
    if candidate not in sys.path:
        sys.path.insert(0, candidate)

from task_manager import TaskManager


SUPPORTED_UNIT_TYPES = {
    "task-execution-loop",
    "code-develop",
    "code-review",
    "testing",
}

AGENTS_AUTHORIZATION_FILE = "AGENTS.md"
SUBAGENT_TERMS = ("sub-agent", "subagent", "spawn_agent")
SUBAGENT_APPROVAL_TERMS = (
    "授权",
    "批准",
    "允许",
    "同意",
    "强制",
    "必须",
    "通过",
    "authorized",
    "approved",
    "allow",
    "allowed",
    "required",
    "must",
    "force",
    "mandatory",
)


@dataclass
class ExecutionResult:
    """Unified execution result returned by the loop."""

    success: bool
    message: str
    artifacts: dict[str, Any] = field(default_factory=dict)
    error: Optional[str] = None


@dataclass
class TaskExecutionRequest:
    """Normalized execution payload used by the loop."""

    requirement: str
    test_cases: list[dict[str, Any]] = field(default_factory=list)
    max_cycles: int = 3
    timeout_seconds: int = 1800
    developer_model: Optional[str] = None
    checker_model: Optional[str] = None
    unit_type: str = "task-execution-loop"
    subtask_id: Optional[str] = None
    task_id: Optional[str] = None
    objective: Optional[str] = None
    acceptance: Optional[str] = None
    metadata: dict[str, Any] = field(default_factory=dict)
    context: dict[str, Any] = field(default_factory=dict)
    files: dict[str, Any] = field(default_factory=dict)
    raw_payload: dict[str, Any] = field(default_factory=dict)
    subagent_authorized: bool = False
    inline_fallback_authorized: bool = False
    dispatch_mode: str = "subagent"


class DeveloperAgent(Protocol):
    """Produce an implementation attempt for the current cycle."""

    def run(self, payload: dict[str, Any]) -> dict[str, Any]:
        ...


class CheckerAgent(Protocol):
    """Review the implementation attempt and validate all test cases."""

    def run(self, payload: dict[str, Any]) -> dict[str, Any]:
        ...


class NullDeveloperAgent:
    """Default developer implementation used when no real adapter is wired."""

    def run(self, payload: dict[str, Any]) -> dict[str, Any]:
        cycle = payload["cycle"]
        return {
            "success": True,
            "summary": f"developer placeholder attempt #{cycle}",
            "artifacts": {
                "notes": [
                    "No developer agent configured. Inject a concrete developer_agent "
                    "to make code changes."
                ]
            },
        }


class NullCheckerAgent:
    """Default checker implementation used when no real adapter is wired."""

    def run(self, payload: dict[str, Any]) -> dict[str, Any]:
        return {
            "success": False,
            "review_passed": False,
            "tests_passed": False,
            "summary": "checker placeholder failed because no checker agent is configured",
            "feedback": [
                "Inject a concrete checker_agent that can review code and run the "
                "required test cases."
            ],
            "test_results": [],
        }


class TaskExecutor:
    """Run a developer/checker execution unit directly or through task-manager."""

    def __init__(
        self,
        db_path: Optional[str] = None,
        *,
        developer_agent: Optional[DeveloperAgent] = None,
        checker_agent: Optional[CheckerAgent] = None,
        progress_callback: Optional[Callable[[dict[str, Any]], None]] = None,
    ):
        self._tm: Optional[TaskManager] = None
        self.db_path = db_path
        self.developer_agent = developer_agent or NullDeveloperAgent()
        self.checker_agent = checker_agent or NullCheckerAgent()
        self.progress_callback = progress_callback

    @property
    def tm(self) -> TaskManager:
        if self._tm is None:
            self._tm = TaskManager(db_path=self.db_path)
        return self._tm

    def list_executors(self) -> dict[str, str]:
        """Expose supported unit types for compatibility."""
        return {unit_type: self.__class__.__name__ for unit_type in sorted(SUPPORTED_UNIT_TYPES)}

    def get_executor(self, unit_type: str) -> Optional["TaskExecutor"]:
        """Return self when the requested unit type is handled by this loop."""
        return self if unit_type in SUPPORTED_UNIT_TYPES else None

    def poll(self, task_id: Optional[str] = None) -> Optional[dict[str, Any]]:
        """Claim one pending subtask from task-manager."""
        return self.tm.poll_pending_subtask(task_id)

    def complete(
        self,
        subtask_id: str,
        result: dict[str, Any],
        artifacts: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Write the final result back to task-manager with the correct status."""
        normalized_status = "done" if result.get("status") == "success" else "failed"
        update = self.tm.update_subtask(
            subtask_id,
            normalized_status,
            artifacts=artifacts,
            error=result.get("message") if normalized_status == "failed" else None,
        )
        return {
            "success": update.get("success", False),
            "subtask_id": subtask_id,
            "status": normalized_status,
        }

    def execute(self, payload: dict[str, Any] | TaskExecutionRequest) -> ExecutionResult:
        """Run the developer/checker loop for a direct request or a task-manager subtask."""
        if isinstance(payload, dict) and self._is_package_payload(payload):
            return self.execute_package(payload)

        request = self._normalize_request(payload)
        if request.unit_type not in SUPPORTED_UNIT_TYPES:
            return ExecutionResult(
                success=False,
                message=f"Unsupported unit_type: {request.unit_type}",
                error=f"Unsupported unit_type: {request.unit_type}",
            )
        preflight = self._preflight_dispatch(request)
        if preflight is not None:
            return preflight

        started_at = time.monotonic()
        attempts: list[dict[str, Any]] = []
        feedback_history: list[str] = []
        shared_artifacts: dict[str, Any] = {
            "request": asdict(request),
            "attempts": attempts,
            **self._subagent_success_metadata(),
        }

        for cycle in range(1, request.max_cycles + 1):
            if self._is_timed_out(started_at, request.timeout_seconds):
                return self._build_timeout_result(request, cycle - 1, attempts)

            developer_payload = {
                "cycle": cycle,
                "requirement": request.requirement,
                "objective": request.objective,
                "acceptance": request.acceptance,
                "model": request.developer_model,
                "developer_model": request.developer_model,
                "checker_model": request.checker_model,
                "task_id": request.task_id,
                "subtask_id": request.subtask_id,
                "test_cases": request.test_cases,
                "feedback_history": list(feedback_history),
                "attempts": list(attempts),
                "context": request.context,
                "metadata": request.metadata,
                "files": request.files,
                "timeout_seconds": request.timeout_seconds,
                "remaining_seconds": self._remaining_seconds(started_at, request.timeout_seconds),
            }
            dev_result = self.developer_agent.run(developer_payload)
            dev_artifacts = dict(dev_result.get("artifacts") or {})

            if self._is_timed_out(started_at, request.timeout_seconds):
                attempts.append(
                    {
                        "cycle": cycle,
                        "developer": dev_result,
                        "checker": None,
                    }
                )
                return self._build_timeout_result(request, cycle, attempts)

            checker_payload = {
                "cycle": cycle,
                "requirement": request.requirement,
                "objective": request.objective,
                "acceptance": request.acceptance,
                "model": request.checker_model,
                "developer_model": request.developer_model,
                "checker_model": request.checker_model,
                "task_id": request.task_id,
                "subtask_id": request.subtask_id,
                "test_cases": request.test_cases,
                "developer_result": dev_result,
                "feedback_history": list(feedback_history),
                "attempts": list(attempts),
                "context": request.context,
                "metadata": request.metadata,
                "files": request.files,
                "timeout_seconds": request.timeout_seconds,
                "remaining_seconds": self._remaining_seconds(started_at, request.timeout_seconds),
            }
            check_result = self.checker_agent.run(checker_payload)

            attempt_record = {
                "cycle": cycle,
                "developer": dev_result,
                "checker": check_result,
            }
            attempts.append(attempt_record)

            review_passed = bool(check_result.get("review_passed"))
            tests_passed = self._tests_passed(check_result, request.test_cases)
            cycle_passed = review_passed and tests_passed and bool(check_result.get("success", True))

            cycle_feedback = self._extract_feedback(check_result)
            feedback_history.extend(cycle_feedback)

            if cycle_passed:
                shared_artifacts.update(
                    {
                        "developer_artifacts": dev_artifacts,
                        "checker_artifacts": dict(check_result.get("artifacts") or {}),
                        "feedback_history": feedback_history,
                        "completed_cycle": cycle,
                        "test_results": check_result.get("test_results", []),
                    }
                )
                return ExecutionResult(
                    success=True,
                    message=check_result.get("summary") or f"Execution succeeded after {cycle} cycle(s)",
                    artifacts=shared_artifacts,
                )

        shared_artifacts.update(
            {
                "feedback_history": feedback_history,
                "final_test_results": attempts[-1]["checker"].get("test_results", []) if attempts else [],
            }
        )
        return ExecutionResult(
            success=False,
            message=f"Execution failed after reaching max_cycles={request.max_cycles}",
            artifacts=shared_artifacts,
            error="max_cycles_exceeded",
        )

    def execute_package(self, payload: dict[str, Any]) -> ExecutionResult:
        """Run multiple approved work items, then perform one package-level review."""
        work_items = payload.get("work_items") or []
        if not isinstance(work_items, list) or not work_items:
            return ExecutionResult(
                success=False,
                message="Package execution requires non-empty work_items.",
                error="empty_work_items",
            )

        request = self._normalize_package_request(payload)
        preflight = self._preflight_dispatch(request)
        if preflight is not None:
            return preflight

        started_at = time.monotonic()
        work_item_results: list[dict[str, Any]] = []
        developer_results: list[dict[str, Any]] = []
        package_context = {
            "work_package": payload.get("work_package"),
            "requirement": request.requirement,
            "context_artifacts": payload.get("context_artifacts") or [],
            "confirmed_decisions": payload.get("confirmed_decisions") or [],
            "metadata": request.metadata,
            "context": request.context,
        }

        for index, item in enumerate(work_items, start=1):
            if self._is_timed_out(started_at, request.timeout_seconds):
                return self._build_package_timeout_result(request, package_context, work_item_results)

            developer_payload = {
                "cycle": index,
                "work_item_index": index,
                "work_package": payload.get("work_package"),
                "work_item": item,
                "requirement": item.get("requirement") or item.get("objective") or request.requirement,
                "objective": item.get("objective"),
                "acceptance": item.get("acceptance"),
                "model": request.developer_model,
                "developer_model": request.developer_model,
                "checker_model": request.checker_model,
                "task_id": item.get("task_id") or request.task_id,
                "subtask_id": item.get("subtask_id"),
                "test_cases": request.test_cases,
                "feedback_history": [],
                "previous_work_item_results": list(work_item_results),
                "package_context": package_context,
                "metadata": item.get("metadata") or {},
                "files": item.get("files") or {},
                "timeout_seconds": request.timeout_seconds,
                "remaining_seconds": self._remaining_seconds(started_at, request.timeout_seconds),
            }
            dev_result = self.developer_agent.run(developer_payload)
            developer_results.append(dev_result)
            item_status = "done" if bool(dev_result.get("success", True)) else "failed"
            work_item_results.append(
                {
                    "subtask_id": item.get("subtask_id"),
                    "title": item.get("title") or item.get("objective"),
                    "unit_type": item.get("unit_type"),
                    "status": item_status,
                    "summary": dev_result.get("summary"),
                    "artifacts": dict(dev_result.get("artifacts") or {}),
                    "error": dev_result.get("error") if item_status == "failed" else None,
                }
            )
            progress_report = {
                "event": "work_item_completed",
                "execution_mode": "package-develop-then-review",
                "work_package": payload.get("work_package"),
                "work_item_index": index,
                "work_item_count": len(work_items),
                "work_item_result": work_item_results[-1],
            }
            callback_result = self._report_work_item_progress(progress_report)
            if callback_result is not None:
                return callback_result

        if self._is_timed_out(started_at, request.timeout_seconds):
            return self._build_package_timeout_result(request, package_context, work_item_results)

        checker_payload = {
            "cycle": 1,
            "work_package": payload.get("work_package"),
            "requirement": request.requirement,
            "model": request.checker_model,
            "developer_model": request.developer_model,
            "checker_model": request.checker_model,
            "test_cases": request.test_cases,
            "work_items": work_items,
            "work_item_results": work_item_results,
            "developer_results": developer_results,
            "package_context": package_context,
            "metadata": request.metadata,
            "context": request.context,
            "timeout_seconds": request.timeout_seconds,
            "remaining_seconds": self._remaining_seconds(started_at, request.timeout_seconds),
        }
        checker_result = self.checker_agent.run(checker_payload)
        review_passed = bool(checker_result.get("review_passed"))
        tests_passed = self._tests_passed(checker_result, request.test_cases)
        all_items_done = all(item["status"] == "done" for item in work_item_results)
        package_passed = all_items_done and review_passed and tests_passed and bool(checker_result.get("success", True))

        artifacts = {
            "request": asdict(request),
            "execution_mode": "package-develop-then-review",
            "work_package": payload.get("work_package"),
            "work_item_results": work_item_results,
            "checker_result": checker_result,
            "context_artifacts": payload.get("context_artifacts") or [],
            "confirmed_decisions": payload.get("confirmed_decisions") or [],
            "test_results": checker_result.get("test_results", []),
            **self._subagent_success_metadata(),
        }
        return ExecutionResult(
            success=package_passed,
            message=checker_result.get("summary") or (
                "Package execution passed" if package_passed else "Package execution has gaps"
            ),
            artifacts=artifacts,
            error=None if package_passed else "package_review_failed",
        )

    def _report_work_item_progress(self, progress_report: dict[str, Any]) -> Optional[ExecutionResult]:
        """Notify the controller after one work item finishes so it can persist state."""
        if self.progress_callback is None:
            return None
        try:
            self.progress_callback(progress_report)
        except Exception as exc:
            return ExecutionResult(
                success=False,
                message=f"Progress callback failed after work item completion: {exc}",
                artifacts={
                    "progress_report": progress_report,
                    "execution_mode": "package-develop-then-review",
                },
                error="progress_callback_failed",
            )
        return None

    def execute_and_complete(self, subtask_id: str) -> dict[str, Any]:
        """Run a specific subtask from task-manager and persist the final status."""
        subtask = self._claim_specific_subtask(subtask_id)
        if not subtask:
            return {"success": False, "message": f"SubTask not found: {subtask_id}"}

        result = self.execute(subtask)
        self.complete(
            subtask_id,
            result={
                "status": "success" if result.success else "failed",
                "message": result.message,
            },
            artifacts=result.artifacts,
        )
        return {
            "success": result.success,
            "subtask_id": subtask_id,
            "message": result.message,
            "artifacts": result.artifacts,
        }

    def _claim_specific_subtask(self, subtask_id: str) -> Optional[dict[str, Any]]:
        task = self.tm._find_task_by_subtask_id(subtask_id)
        if task is None:
            return None

        subtask = task.get_subtask(subtask_id)
        if subtask is None:
            return None

        if subtask["status"] == "pending":
            self.tm.update_subtask(subtask_id, "in_progress")
            task = self.tm._find_task_by_subtask_id(subtask_id)
            if task is None:
                return None
            subtask = task.get_subtask(subtask_id)
        return subtask

    def _normalize_request(self, payload: dict[str, Any] | TaskExecutionRequest) -> TaskExecutionRequest:
        if isinstance(payload, TaskExecutionRequest):
            return payload

        data = dict(payload)
        metadata = dict(data.get("metadata") or {})
        context = dict(data.get("context") or {})
        constraints = dict(data.get("constraints") or {})
        iteration = dict(data.get("iteration") or {})

        requirement = (
            data.get("requirement")
            or metadata.get("requirement")
            or data.get("objective")
            or ""
        ).strip()
        if not requirement:
            raise ValueError("Task execution requires a non-empty requirement/objective")

        raw_test_cases = (
            data.get("test_cases")
            or metadata.get("test_cases")
            or constraints.get("test_cases")
            or []
        )
        test_cases = self._normalize_test_cases(raw_test_cases)

        max_cycles = int(
            self._first_defined(
                data.get("max_cycles"),
                metadata.get("max_cycles"),
                iteration.get("max"),
                3,
            )
        )
        timeout_seconds = int(
            self._first_defined(
                data.get("timeout_seconds"),
                metadata.get("timeout_seconds"),
                constraints.get("timeout_seconds"),
                1800,
            )
        )
        developer_model = self._first_defined(
            data.get("developer_model"),
            metadata.get("developer_model"),
            data.get("model"),
            metadata.get("model"),
        )
        checker_model = self._first_defined(
            data.get("checker_model"),
            metadata.get("checker_model"),
            metadata.get("review_model"),
            metadata.get("test_model"),
        )

        return TaskExecutionRequest(
            requirement=requirement,
            test_cases=test_cases,
            max_cycles=max_cycles,
            timeout_seconds=timeout_seconds,
            developer_model=developer_model,
            checker_model=checker_model,
            unit_type=data.get("unit_type") or metadata.get("unit_type") or "task-execution-loop",
            subtask_id=data.get("subtask_id"),
            task_id=data.get("task_id"),
            objective=data.get("objective"),
            acceptance=data.get("acceptance") or metadata.get("acceptance"),
            metadata=metadata,
            context=context,
            files=dict(data.get("files") or {}),
            raw_payload=data,
            subagent_authorized=bool(
                self._first_defined(
                    data.get("subagent_authorized"),
                    metadata.get("subagent_authorized"),
                    context.get("subagent_authorized"),
                    False,
                )
            ),
            inline_fallback_authorized=bool(
                self._first_defined(
                    data.get("inline_fallback_authorized"),
                    metadata.get("inline_fallback_authorized"),
                    context.get("inline_fallback_authorized"),
                    False,
                )
            ),
            dispatch_mode=str(
                self._first_defined(
                    data.get("dispatch_mode"),
                    metadata.get("dispatch_mode"),
                    context.get("dispatch_mode"),
                    "subagent",
                )
            ),
        )

    def _is_package_payload(self, payload: dict[str, Any]) -> bool:
        metadata = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}
        execution_mode = str(
            self._first_defined(
                payload.get("execution_mode"),
                metadata.get("execution_mode"),
                "",
            )
        )
        return bool(payload.get("work_items")) or execution_mode == "package-develop-then-review"

    def _normalize_package_request(self, payload: dict[str, Any]) -> TaskExecutionRequest:
        metadata = dict(payload.get("metadata") or {})
        context = dict(payload.get("context") or {})
        requirement = (
            payload.get("requirement")
            or metadata.get("requirement")
            or payload.get("work_package")
            or ""
        )
        if not str(requirement).strip():
            raise ValueError("Package execution requires a non-empty requirement or work_package")

        return TaskExecutionRequest(
            requirement=str(requirement).strip(),
            test_cases=self._normalize_test_cases(payload.get("test_cases") or metadata.get("test_cases") or []),
            max_cycles=1,
            timeout_seconds=int(
                self._first_defined(
                    payload.get("timeout_seconds"),
                    metadata.get("timeout_seconds"),
                    1800,
                )
            ),
            developer_model=self._first_defined(payload.get("developer_model"), metadata.get("developer_model")),
            checker_model=self._first_defined(payload.get("checker_model"), metadata.get("checker_model")),
            unit_type="task-execution-loop",
            task_id=payload.get("task_id"),
            metadata=metadata,
            context=context,
            raw_payload=payload,
            subagent_authorized=bool(
                self._first_defined(
                    payload.get("subagent_authorized"),
                    metadata.get("subagent_authorized"),
                    context.get("subagent_authorized"),
                    False,
                )
            ),
            inline_fallback_authorized=bool(
                self._first_defined(
                    payload.get("inline_fallback_authorized"),
                    metadata.get("inline_fallback_authorized"),
                    context.get("inline_fallback_authorized"),
                    False,
                )
            ),
            dispatch_mode=str(
                self._first_defined(
                    payload.get("dispatch_mode"),
                    metadata.get("dispatch_mode"),
                    context.get("dispatch_mode"),
                    "subagent",
                )
            ),
        )

    def _preflight_dispatch(self, request: TaskExecutionRequest) -> Optional[ExecutionResult]:
        """Enforce sub-agent authorization and adapter wiring before work starts."""
        project_authorization = self._find_project_subagent_authorization(request)
        if not request.subagent_authorized and project_authorization is None:
            return ExecutionResult(
                success=False,
                message=(
                    "task-executor requires explicit user authorization before "
                    "starting developer/checker sub-agent execution. Authorization "
                    "may be supplied in the request or pre-approved in AGENTS.md."
                ),
                artifacts={
                    "request": asdict(request),
                    "subagent_mode": "authorization_required",
                    "required_user_prompt": (
                        "本任务需要使用 task-executor 的 sub-agent 模式：启动 "
                        "developer sub-agent 和 checker sub-agent 进行开发/检查循环。"
                        "是否授权本次任务序列使用 sub-agent 模式？"
                    ),
                },
                error="subagent_authorization_required",
            )

        if request.dispatch_mode == "inline" or request.inline_fallback_authorized:
            return ExecutionResult(
                success=False,
                message=(
                    "task-executor is configured to require real developer/checker "
                    "sub-agents. Inline fallback execution is not allowed."
                ),
                artifacts={
                    "request": asdict(request),
                    "subagent_mode": "inline_fallback_disallowed",
                    "authorization_source": (
                        str(project_authorization) if project_authorization is not None else "request"
                    ),
                },
                error="inline_fallback_disallowed",
            )

        missing_adapters = self._uses_null_agents()
        if missing_adapters:
            return ExecutionResult(
                success=False,
                message=(
                    "task-executor has no concrete developer/checker sub-agent adapter. "
                    "Refusing to run placeholder or inline fallback agents."
                ),
                artifacts={
                    "request": asdict(request),
                    "subagent_mode": "adapter_missing",
                    "missing_adapters": missing_adapters,
                    "authorization_source": (
                        str(project_authorization) if project_authorization is not None else "request"
                    ),
                },
                error="subagent_adapter_missing",
            )
        return None

    def _find_project_subagent_authorization(self, request: TaskExecutionRequest) -> Optional[Path]:
        """Return the nearest AGENTS.md that pre-approves task-executor sub-agents."""
        for start in self._authorization_search_roots(request):
            for directory in (start, *start.parents):
                candidate = directory / AGENTS_AUTHORIZATION_FILE
                if not candidate.is_file():
                    continue
                if self._agents_file_authorizes_subagents(candidate):
                    return candidate
        return None

    def _authorization_search_roots(self, request: TaskExecutionRequest) -> list[Path]:
        roots: list[Path] = []
        seen: set[Path] = set()
        for container in (request.raw_payload, request.metadata, request.context):
            for key in ("project_root", "workspace_root", "repository_root", "repo_root", "cwd"):
                value = container.get(key) if isinstance(container, dict) else None
                if not value:
                    continue
                try:
                    path = Path(str(value)).expanduser().resolve()
                except OSError:
                    continue
                if path not in seen:
                    roots.append(path)
                    seen.add(path)

        cwd = Path.cwd().resolve()
        if cwd not in seen:
            roots.append(cwd)
        return roots

    def _agents_file_authorizes_subagents(self, path: Path) -> bool:
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            text = path.read_text(encoding="utf-8-sig", errors="ignore")

        normalized = text.lower()
        has_subagent_rule = any(term in normalized for term in SUBAGENT_TERMS)
        has_approval = any(term in normalized for term in SUBAGENT_APPROVAL_TERMS)
        mentions_executor = "task-executor" in normalized or "task executor" in normalized
        return has_subagent_rule and has_approval and mentions_executor

    def _subagent_success_metadata(self) -> dict[str, str]:
        return {
            "subagent_mode": "used",
            "developer_agent": "real",
            "checker_agent": "real",
        }

    def _uses_null_agents(self) -> list[str]:
        missing: list[str] = []
        if isinstance(self.developer_agent, NullDeveloperAgent):
            missing.append("developer_agent")
        if isinstance(self.checker_agent, NullCheckerAgent):
            missing.append("checker_agent")
        return missing

    def _normalize_test_cases(self, raw_test_cases: list[Any]) -> list[dict[str, Any]]:
        normalized: list[dict[str, Any]] = []
        for index, item in enumerate(raw_test_cases, start=1):
            if isinstance(item, str):
                normalized.append(
                    {
                        "name": f"test-{index}",
                        "description": item,
                    }
                )
                continue
            if isinstance(item, dict):
                normalized.append(
                    {
                        "name": item.get("name") or f"test-{index}",
                        "description": item.get("description") or item.get("command") or "",
                        **item,
                    }
                )
                continue
            raise TypeError(f"Unsupported test case type: {type(item)!r}")
        return normalized

    def _first_defined(self, *values: Any) -> Any:
        for value in values:
            if value is not None:
                return value
        return None

    def _extract_feedback(self, check_result: dict[str, Any]) -> list[str]:
        feedback = check_result.get("feedback") or []
        if isinstance(feedback, str):
            return [feedback]
        values = [str(item) for item in feedback if str(item).strip()]
        if values:
            return values
        summary = check_result.get("summary")
        return [summary] if summary else []

    def _tests_passed(self, check_result: dict[str, Any], requested_test_cases: list[dict[str, Any]]) -> bool:
        if "tests_passed" in check_result:
            return bool(check_result["tests_passed"])

        test_results = check_result.get("test_results") or []
        if not requested_test_cases:
            return bool(check_result.get("review_passed"))
        if len(test_results) < len(requested_test_cases):
            return False
        return all(bool(item.get("passed")) for item in test_results)

    def _remaining_seconds(self, started_at: float, timeout_seconds: int) -> int:
        elapsed = time.monotonic() - started_at
        remaining = timeout_seconds - int(elapsed)
        return max(0, remaining)

    def _is_timed_out(self, started_at: float, timeout_seconds: int) -> bool:
        return (time.monotonic() - started_at) >= timeout_seconds

    def _build_timeout_result(
        self,
        request: TaskExecutionRequest,
        completed_cycles: int,
        attempts: list[dict[str, Any]],
    ) -> ExecutionResult:
        return ExecutionResult(
            success=False,
            message=f"Execution timed out after {completed_cycles} completed cycle(s)",
            artifacts={
                "request": asdict(request),
                "attempts": attempts,
                "completed_cycles": completed_cycles,
            },
            error="timeout",
        )

    def _build_package_timeout_result(
        self,
        request: TaskExecutionRequest,
        package_context: dict[str, Any],
        work_item_results: list[dict[str, Any]],
    ) -> ExecutionResult:
        return ExecutionResult(
            success=False,
            message=f"Package execution timed out after {len(work_item_results)} completed work item(s)",
            artifacts={
                "request": asdict(request),
                "execution_mode": "package-develop-then-review",
                "package_context": package_context,
                "work_item_results": work_item_results,
            },
            error="timeout",
        )
