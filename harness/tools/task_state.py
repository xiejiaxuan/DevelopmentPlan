"""Task and subtask state definitions for task-manager."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime
from enum import Enum
import re
from typing import Any, Optional


class TaskStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    CANCELLED = "cancelled"


class SubTaskStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    FAILED = "failed"
    BLOCKED = "blocked"
    CANCELLED = "cancelled"


class Phase(str, Enum):
    PLANNING = "planning"
    EXECUTING = "executing"
    REVIEWING = "reviewing"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


DEFAULT_PERMISSIONS = {
    "can_read": True,
    "can_search": True,
    "can_run_commands": True,
    "can_update_task": True,
    "can_write_code": False,
    "can_write_tests": False,
    "can_write_docs": False,
    "can_modify_config": False,
    "can_modify_assets": False,
    "can_submit_pr": False,
    "can_auto_advance": True,
    "allowed_operations": ["read", "search", "run", "task:update"],
}


DEFAULT_SUBTASK_PERMISSIONS = {
    "can_read": True,
    "can_search": True,
    "can_run_commands": True,
    "can_update_task": True,
    "can_write_code": False,
    "can_write_tests": False,
    "can_write_docs": False,
    "can_modify_config": False,
    "can_modify_assets": False,
    "can_submit_pr": False,
    "can_auto_advance": True,
    "allowed_operations": ["read", "search", "run", "task:update"],
}


SUBTASK_PERMISSION_PRESETS = {
    "requirement-review": {
        "can_write_code": False,
        "can_write_tests": False,
        "can_write_docs": True,
        "can_modify_config": False,
        "can_auto_advance": False,
    },
    "requirement-detail": {
        "can_write_code": False,
        "can_write_tests": False,
        "can_write_docs": True,
        "can_modify_config": False,
        "can_modify_assets": False,
        "can_submit_pr": False,
        "can_auto_advance": False,
    },
    "delivery-test": {
        "can_write_code": False,
        "can_write_tests": False,
        "can_write_docs": True,
        "can_modify_config": False,
        "can_modify_assets": False,
        "can_submit_pr": False,
        "can_auto_advance": False,
    },
    "code-develop": {
        "can_write_code": True,
        "can_write_tests": True,
        "can_write_docs": True,
        "can_modify_config": True,
    },
    "code-review": {
        "can_write_code": False,
        "can_write_tests": False,
        "can_write_docs": True,
        "can_modify_config": False,
    },
    "debug-rootcause": {
        "can_write_code": False,
        "can_write_tests": False,
        "can_write_docs": True,
        "can_modify_config": False,
    },
    "testing": {
        "can_write_code": False,
        "can_write_tests": True,
        "can_write_docs": True,
        "can_modify_config": False,
    },
}


PHASE_PERMISSION_PRESETS = {
    Phase.PLANNING.value: {
        "can_write_code": False,
        "can_write_tests": False,
        "can_write_docs": True,
        "can_modify_config": False,
        "can_modify_assets": False,
        "can_submit_pr": False,
    },
    Phase.EXECUTING.value: {
        "can_write_code": True,
        "can_write_tests": True,
        "can_write_docs": True,
        "can_modify_config": True,
        "can_modify_assets": False,
        "can_submit_pr": False,
    },
    Phase.REVIEWING.value: {
        "can_write_code": False,
        "can_write_tests": False,
        "can_write_docs": True,
        "can_modify_config": False,
        "can_modify_assets": False,
        "can_submit_pr": False,
    },
    Phase.COMPLETED.value: {
        "can_write_code": False,
        "can_write_tests": False,
        "can_write_docs": False,
        "can_modify_config": False,
        "can_modify_assets": False,
        "can_submit_pr": False,
    },
    Phase.CANCELLED.value: {
        "can_write_code": False,
        "can_write_tests": False,
        "can_write_docs": False,
        "can_modify_config": False,
        "can_modify_assets": False,
        "can_submit_pr": False,
    },
}


def utcnow() -> str:
    return datetime.utcnow().isoformat()


def is_valid_ticket(ticket: Optional[str]) -> bool:
    if ticket in (None, ""):
        return True
    return bool(re.fullmatch(r"(#\d+)+", ticket))


def normalize_ticket(ticket: Optional[str]) -> Optional[str]:
    if ticket is None:
        return None
    ticket = ticket.strip()
    if not ticket:
        return None
    if is_valid_ticket(ticket):
        return re.findall(r"#\d+", ticket)[-1]
    return ticket


def build_permissions(overrides: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    permissions = deepcopy(DEFAULT_PERMISSIONS)
    if overrides:
        permissions.update(overrides)
    allowed = permissions.get("allowed_operations", [])
    permissions["allowed_operations"] = list(dict.fromkeys(allowed))
    return permissions


def build_subtask_permissions(
    unit_type: Optional[str] = None,
    overrides: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    permissions = deepcopy(DEFAULT_SUBTASK_PERMISSIONS)
    if unit_type:
        permissions.update(SUBTASK_PERMISSION_PRESETS.get(unit_type, {}))
    if overrides:
        permissions.update(overrides)
    return _rebuild_allowed_operations(permissions)


def normalize_permissions(
    permissions: Optional[dict[str, Any]],
    *,
    phase: Optional[str] = None,
) -> dict[str, Any]:
    original = permissions or {}
    merged = build_permissions(original)
    if phase:
        preset = PHASE_PERMISSION_PRESETS.get(phase, {})
        for key, value in preset.items():
            if key not in original:
                merged[key] = value
    return _rebuild_allowed_operations(merged)


def apply_phase_permissions(permissions: dict[str, Any], phase: str) -> dict[str, Any]:
    updated = deepcopy(permissions)
    preset = PHASE_PERMISSION_PRESETS.get(phase, {})
    updated.update(preset)
    return _rebuild_allowed_operations(updated)


def _rebuild_allowed_operations(updated: dict[str, Any]) -> dict[str, Any]:
    updated = deepcopy(updated)

    allowed = set(updated.get("allowed_operations", []))
    if updated.get("can_write_code"):
        allowed.add("code:write")
    else:
        allowed.discard("code:write")

    if updated.get("can_write_tests"):
        allowed.add("tests:write")
    else:
        allowed.discard("tests:write")

    if updated.get("can_write_docs"):
        allowed.add("docs:write")
    else:
        allowed.discard("docs:write")

    if updated.get("can_modify_config"):
        allowed.add("config:write")
    else:
        allowed.discard("config:write")

    if updated.get("can_modify_assets"):
        allowed.add("assets:write")
    else:
        allowed.discard("assets:write")

    if updated.get("can_submit_pr"):
        allowed.add("pr:submit")
    else:
        allowed.discard("pr:submit")

    updated["allowed_operations"] = sorted(allowed)
    return updated


def create_flow_event(
    event_type: str,
    message: str,
    payload: Optional[dict[str, Any]] = None,
    actor: str = "system",
) -> dict[str, Any]:
    return {
        "event_id": create_event_id(),
        "type": event_type,
        "message": message,
        "actor": actor,
        "payload": payload or {},
        "timestamp": utcnow(),
    }


def create_task_data(
    task_id: str,
    objective: str,
    project: Optional[str] = None,
    *,
    ticket: Optional[str] = None,
    project_path: Optional[str] = None,
    title: Optional[str] = None,
    tags: Optional[list[str]] = None,
    related_paths: Optional[list[str]] = None,
    context: Optional[dict[str, Any]] = None,
    metadata: Optional[dict[str, Any]] = None,
    permissions: Optional[dict[str, Any]] = None,
    parent_task_id: Optional[str] = None,
    related_task_ids: Optional[list[str]] = None,
) -> dict[str, Any]:
    initial_permissions = apply_phase_permissions(build_permissions(permissions), Phase.PLANNING.value)
    ticket = normalize_ticket(ticket)
    requirement_review_subtask = create_subtask_data(
        subtask_id=create_event_id(),
        title="需求评审",
        objective="Run requirement-map overview to create coarse requirement blocks and source excerpts for later detail analysis.",
        acceptance="产出可评审的需求分析或方案，并由用户明确确认是否可以进入后续开发拆分。",
        unit_type="requirement-review",
        metadata={"recommended_skill": "requirement-map", "entrypoint": True, "entry_mode": "overview"},
        priority=100,
        permissions={
            "can_write_code": False,
            "can_write_tests": False,
            "can_write_docs": True,
            "can_modify_config": False,
            "can_modify_assets": False,
            "can_submit_pr": False,
            "can_auto_advance": False,
        },
    )
    delivery_test_subtask = create_subtask_data(
        subtask_id=create_event_id(),
        title="交付测试",
        objective="等待用户对已交付内容进行验收测试；只有用户明确反馈通过后，才能结束任务。",
        acceptance="用户明确告知交付测试已通过。",
        unit_type="delivery-test",
        metadata={"terminal_gate": True, "user_confirm_required": True},
        priority=-1000000,
        permissions={
            "can_write_code": False,
            "can_write_tests": False,
            "can_write_docs": True,
            "can_modify_config": False,
            "can_modify_assets": False,
            "can_submit_pr": False,
            "can_auto_advance": False,
        },
    )
    return {
        "task_id": task_id,
        "title": title or objective,
        "objective": objective,
        "project": project,
        "ticket": ticket,
        "project_path": project_path,
        "phase": Phase.PLANNING.value,
        "status": TaskStatus.IN_PROGRESS.value,
        "permissions": initial_permissions,
        "current_subtask_id": requirement_review_subtask["subtask_id"],
        "current_subtask_index": 0,
        "iteration": {"current": 0, "max": 5},
        "locked_files": [],
        "related_paths": related_paths or [],
        "parent_task_id": parent_task_id,
        "child_task_ids": [],
        "related_task_ids": list(dict.fromkeys(related_task_ids or [])),
        "tags": tags or [],
        "context": context or {},
        "metadata": metadata or {},
        "subtasks": [requirement_review_subtask, delivery_test_subtask],
        "subtask_groups": [],
        "history": [
            create_flow_event(
                "task_created",
                f"Task created: {objective[:80]}",
                payload={"phase": Phase.PLANNING.value, "status": TaskStatus.IN_PROGRESS.value},
            ),
            create_flow_event(
                "subtask_added",
                "Default requirement review subtask added",
                payload={
                    "subtask_id": requirement_review_subtask["subtask_id"],
                    "unit_type": requirement_review_subtask["unit_type"],
                    "recommended_skill": "requirement-map",
                },
            ),
            create_flow_event(
                "subtask_added",
                "Default delivery test subtask added",
                payload={
                    "subtask_id": delivery_test_subtask["subtask_id"],
                    "unit_type": delivery_test_subtask["unit_type"],
                    "user_confirm_required": True,
                },
            ),
        ],
        "artifacts": {},
        "created_at": utcnow(),
        "updated_at": utcnow(),
    }


def normalize_task_data(data: dict[str, Any]) -> dict[str, Any]:
    normalized = deepcopy(data)
    phase = normalized.get("phase", Phase.PLANNING.value)
    normalized["title"] = normalized.get("title") or normalized.get("objective", "")
    normalized["ticket"] = normalize_ticket(normalized.get("ticket"))
    normalized["project_path"] = normalized.get("project_path")
    normalized["current_subtask_id"] = normalized.get("current_subtask_id")
    normalized["current_subtask_index"] = normalized.get("current_subtask_index")
    normalized["related_paths"] = normalized.get("related_paths") or []
    normalized["parent_task_id"] = normalized.get("parent_task_id")
    normalized["child_task_ids"] = list(dict.fromkeys(normalized.get("child_task_ids") or []))
    normalized["related_task_ids"] = list(dict.fromkeys(normalized.get("related_task_ids") or []))
    normalized["tags"] = normalized.get("tags") or []
    normalized["context"] = normalized.get("context") or {}
    normalized["metadata"] = normalized.get("metadata") or {}
    normalized["subtask_groups"] = normalized.get("subtask_groups") or []
    normalized["history"] = normalized.get("history") or []
    normalized["artifacts"] = normalized.get("artifacts") or {}
    normalized["permissions"] = normalize_permissions(normalized.get("permissions"), phase=phase)

    subtasks = []
    for subtask in normalized.get("subtasks", []):
        subtasks.append(normalize_subtask_data(subtask))
    normalized["subtasks"] = subtasks
    return normalized


def create_subtask_data(
    subtask_id: str,
    objective: str,
    acceptance: Optional[str] = None,
    unit_type: Optional[str] = None,
    *,
    title: Optional[str] = None,
    files: Optional[dict[str, Any]] = None,
    steps: Optional[list[dict[str, Any]]] = None,
    metadata: Optional[dict[str, Any]] = None,
    depends_on: Optional[list[str]] = None,
    priority: Optional[int] = None,
    permissions: Optional[dict[str, Any]] = None,
    requirement_slice: Optional[dict[str, Any]] = None,
    scope: Optional[dict[str, Any]] = None,
    constraints: Optional[dict[str, Any]] = None,
    requirement_refs: Optional[list[str]] = None,
    group_id: Optional[str] = None,
    group_title: Optional[str] = None,
    group_order: Optional[int] = None,
    group_kind: Optional[str] = None,
    order: Optional[int] = None,
    is_group_entry: bool = False,
) -> dict[str, Any]:
    return {
        "subtask_id": subtask_id,
        "title": title or objective,
        "objective": objective,
        "acceptance": acceptance,
        "unit_type": unit_type,
        "status": SubTaskStatus.PENDING.value,
        "worker": None,
        "artifacts": {},
        "files": files or {},
        "steps": steps or [],
        "metadata": metadata or {},
        "depends_on": depends_on or [],
        "priority": priority if priority is not None else 0,
        "permissions": build_subtask_permissions(unit_type, permissions),
        "requirement_slice": requirement_slice or {},
        "scope": scope or {},
        "constraints": constraints or {},
        "requirement_refs": requirement_refs or [],
        "group_id": group_id,
        "group_title": group_title,
        "group_order": group_order if group_order is not None else 0,
        "group_kind": group_kind,
        "order": order if order is not None else 0,
        "is_group_entry": is_group_entry,
        "error": None,
        "created_at": utcnow(),
        "started_at": None,
        "completed_at": None,
    }


def normalize_subtask_data(data: dict[str, Any]) -> dict[str, Any]:
    normalized = deepcopy(data)
    normalized["title"] = normalized.get("title") or normalized.get("objective", "")
    normalized["artifacts"] = normalized.get("artifacts") or {}
    normalized["files"] = normalized.get("files") or {}
    normalized["steps"] = normalized.get("steps") or []
    normalized["metadata"] = normalized.get("metadata") or {}
    normalized["depends_on"] = normalized.get("depends_on") or []
    normalized["priority"] = normalized.get("priority", 0)
    normalized["permissions"] = build_subtask_permissions(
        normalized.get("unit_type"),
        normalized.get("permissions"),
    )
    normalized["requirement_slice"] = normalized.get("requirement_slice") or {}
    normalized["scope"] = normalized.get("scope") or {}
    normalized["constraints"] = normalized.get("constraints") or {}
    normalized["requirement_refs"] = normalized.get("requirement_refs") or []
    normalized["group_id"] = normalized.get("group_id")
    normalized["group_title"] = normalized.get("group_title")
    normalized["group_order"] = normalized.get("group_order", 0)
    normalized["group_kind"] = normalized.get("group_kind")
    normalized["order"] = normalized.get("order", 0)
    normalized["is_group_entry"] = bool(normalized.get("is_group_entry", False))
    normalized["worker"] = normalized.get("worker")
    normalized["error"] = normalized.get("error")
    normalized["started_at"] = normalized.get("started_at")
    normalized["completed_at"] = normalized.get("completed_at")
    return normalized


def can_transition_to(from_status: str, to_status: str) -> bool:
    valid_transitions = {
        SubTaskStatus.PENDING.value: [
            SubTaskStatus.IN_PROGRESS.value,
            SubTaskStatus.FAILED.value,
            SubTaskStatus.BLOCKED.value,
        ],
        SubTaskStatus.IN_PROGRESS.value: [
            SubTaskStatus.DONE.value,
            SubTaskStatus.FAILED.value,
            SubTaskStatus.PENDING.value,
            SubTaskStatus.BLOCKED.value,
        ],
        SubTaskStatus.FAILED.value: [
            SubTaskStatus.PENDING.value,
            SubTaskStatus.IN_PROGRESS.value,
        ],
        SubTaskStatus.BLOCKED.value: [
            SubTaskStatus.PENDING.value,
            SubTaskStatus.IN_PROGRESS.value,
            SubTaskStatus.FAILED.value,
        ],
        SubTaskStatus.DONE.value: [],
    }
    return to_status in valid_transitions.get(from_status, [])


def create_event_id() -> str:
    from uuid import uuid4

    return str(uuid4())
