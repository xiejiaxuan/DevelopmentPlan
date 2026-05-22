"""Task and subtask data models."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from tools.sqlite_client import SQLiteClient
from tools.task_state import (
    Phase,
    SubTaskStatus,
    TaskStatus,
    apply_phase_permissions,
    create_flow_event,
    create_subtask_data,
    normalize_task_data,
    utcnow,
)


@dataclass
class Task:
    task_id: str
    title: str
    objective: str
    project: Optional[str] = None
    ticket: Optional[str] = None
    project_path: Optional[str] = None
    phase: str = Phase.PLANNING.value
    status: str = TaskStatus.PENDING.value
    permissions: dict = field(default_factory=dict)
    current_subtask_id: Optional[str] = None
    current_subtask_index: Optional[int] = None
    iteration: dict = field(default_factory=lambda: {"current": 0, "max": 5})
    locked_files: list = field(default_factory=list)
    related_paths: list = field(default_factory=list)
    parent_task_id: Optional[str] = None
    child_task_ids: list = field(default_factory=list)
    related_task_ids: list = field(default_factory=list)
    tags: list = field(default_factory=list)
    context: dict = field(default_factory=dict)
    metadata: dict = field(default_factory=dict)
    subtasks: list = field(default_factory=list)
    subtask_groups: list = field(default_factory=list)
    history: list = field(default_factory=list)
    artifacts: dict = field(default_factory=dict)
    created_at: str = ""
    updated_at: str = ""

    @classmethod
    def from_dict(cls, data: dict) -> "Task":
        normalized = normalize_task_data(data)
        return cls(**{key: value for key, value in normalized.items() if key in cls.__dataclass_fields__})

    def to_dict(self) -> dict:
        return {
            "task_id": self.task_id,
            "title": self.title,
            "objective": self.objective,
            "project": self.project,
            "ticket": self.ticket,
            "project_path": self.project_path,
            "phase": self.phase,
            "status": self.status,
            "permissions": self.permissions,
            "current_subtask_id": self.current_subtask_id,
            "current_subtask_index": self.current_subtask_index,
            "iteration": self.iteration,
            "locked_files": self.locked_files,
            "related_paths": self.related_paths,
            "parent_task_id": self.parent_task_id,
            "child_task_ids": self.child_task_ids,
            "related_task_ids": self.related_task_ids,
            "tags": self.tags,
            "context": self.context,
            "metadata": self.metadata,
            "subtasks": self.subtasks,
            "subtask_groups": self.subtask_groups,
            "history": self.history,
            "artifacts": self.artifacts,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    def touch(self) -> None:
        self.updated_at = utcnow()

    def add_event(
        self,
        event_type: str,
        message: str,
        payload: Optional[dict[str, Any]] = None,
        actor: str = "system",
    ) -> dict[str, Any]:
        event = create_flow_event(event_type, message, payload=payload, actor=actor)
        self.history.append(event)
        self.touch()
        return event

    def apply_phase(self, phase: str) -> None:
        self.phase = phase
        self.permissions = apply_phase_permissions(self.permissions, phase)
        self.touch()

    def merge_permissions(self, updates: dict[str, Any]) -> dict[str, Any]:
        self.permissions.update(updates)
        self.touch()
        return self.permissions

    def add_subtask(
        self,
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
        insert_before_delivery: bool = True,
        group_id: Optional[str] = None,
        group_title: Optional[str] = None,
        group_order: Optional[int] = None,
        group_kind: Optional[str] = None,
        order: Optional[int] = None,
        is_group_entry: bool = False,
        before_subtask_id: Optional[str] = None,
        after_subtask_id: Optional[str] = None,
        at_index: Optional[int] = None,
    ) -> dict:
        subtask = create_subtask_data(
            subtask_id=SQLiteClient.new_id(),
            title=title,
            objective=objective,
            acceptance=acceptance,
            unit_type=unit_type,
            files=files,
            steps=steps,
            metadata=metadata,
            depends_on=depends_on,
            priority=priority,
            permissions=permissions,
            requirement_slice=requirement_slice,
            scope=scope,
            constraints=constraints,
            requirement_refs=requirement_refs,
            group_id=group_id,
            group_title=group_title,
            group_order=group_order,
            group_kind=group_kind,
            order=order,
            is_group_entry=is_group_entry,
        )
        insert_at = self._resolve_insert_index(
            before_subtask_id=before_subtask_id,
            after_subtask_id=after_subtask_id,
            at_index=at_index,
        )
        if insert_before_delivery and subtask.get("unit_type") != "delivery-test":
            for index, existing in enumerate(self.subtasks):
                if existing.get("unit_type") == "delivery-test":
                    if insert_at is None or insert_at > index:
                        insert_at = index
                    break
        if insert_at is None:
            self.subtasks.append(subtask)
        else:
            self.subtasks.insert(insert_at, subtask)
        self.touch()
        return subtask

    def get_subtask(self, subtask_id: str) -> Optional[dict]:
        for subtask in self.subtasks:
            if subtask["subtask_id"] == subtask_id:
                return subtask
        return None

    def get_subtask_index(self, subtask_id: str) -> Optional[int]:
        for index, subtask in enumerate(self.subtasks):
            if subtask["subtask_id"] == subtask_id:
                return index
        return None

    def create_subtask_group(
        self,
        group_id: str,
        title: str,
        *,
        order: int = 0,
        group_kind: str = "requirement-block",
        source_artifact: Optional[str] = None,
        detail_artifact: Optional[str] = None,
        status: str = "pending_detail",
        metadata: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        existing = self.get_subtask_group(group_id)
        payload = {
            "group_id": group_id,
            "title": title,
            "order": order,
            "group_kind": group_kind,
            "source_artifact": source_artifact,
            "detail_artifact": detail_artifact,
            "status": status,
            "metadata": metadata or {},
            "created_at": utcnow(),
            "updated_at": utcnow(),
        }
        if existing is not None:
            existing.update({key: value for key, value in payload.items() if key != "created_at"})
            existing["updated_at"] = utcnow()
            self.touch()
            return existing
        self.subtask_groups.append(payload)
        self.subtask_groups.sort(key=lambda item: (item.get("order", 0), item.get("created_at", "")))
        self.touch()
        return payload

    def get_subtask_group(self, group_id: str) -> Optional[dict[str, Any]]:
        for group in self.subtask_groups:
            if group.get("group_id") == group_id:
                return group
        return None

    def set_group_status(self, group_id: str, status: str, *, detail_artifact: Optional[str] = None) -> bool:
        group = self.get_subtask_group(group_id)
        if group is None:
            return False
        group["status"] = status
        if detail_artifact is not None:
            group["detail_artifact"] = detail_artifact
        group["updated_at"] = utcnow()
        self.touch()
        return True

    def list_subtasks(self, status: Optional[str] = None) -> list[dict]:
        if status is None:
            return self.subtasks
        return [subtask for subtask in self.subtasks if subtask["status"] == status]

    def update_subtask_status(
        self,
        subtask_id: str,
        status: str,
        artifacts: Optional[dict] = None,
        error: Optional[str] = None,
        worker: Optional[str] = None,
    ) -> bool:
        subtask = self.get_subtask(subtask_id)
        if subtask is None:
            return False

        subtask["status"] = status
        if artifacts:
            subtask["artifacts"].update(artifacts)
        if error is not None:
            subtask["error"] = error
        if worker is not None:
            subtask["worker"] = worker
        if status == SubTaskStatus.IN_PROGRESS.value and not subtask.get("started_at"):
            subtask["started_at"] = utcnow()
        if status in {SubTaskStatus.DONE.value, SubTaskStatus.FAILED.value}:
            subtask["completed_at"] = utcnow()
        self.touch()
        return True

    def update_subtask_fields(self, subtask_id: str, patch: dict[str, Any]) -> bool:
        subtask = self.get_subtask(subtask_id)
        if subtask is None:
            return False
        subtask.update(patch)
        self.touch()
        return True

    def get_pending_subtask(self) -> Optional[dict]:
        candidates = [
            subtask
            for subtask in self.subtasks
            if subtask["status"] == SubTaskStatus.PENDING.value
            and not subtask.get("metadata", {}).get("deleted")
        ]
        if not candidates:
            return None
        candidates.sort(
            key=lambda item: (
                1 if item.get("unit_type") == "delivery-test" else 0,
                item.get("group_order", 0),
                item.get("order", 0),
                0 if item.get("is_group_entry") else 1,
                -item.get("priority", 0),
                item["created_at"],
            )
        )
        return candidates[0]

    def delete_subtask(self, subtask_id: str, *, reason: Optional[str] = None, hard: bool = False) -> Optional[dict]:
        index = self.get_subtask_index(subtask_id)
        if index is None:
            return None
        subtask = self.subtasks[index]
        if hard:
            deleted = self.subtasks.pop(index)
        else:
            subtask["status"] = SubTaskStatus.CANCELLED.value
            subtask["completed_at"] = utcnow()
            subtask.setdefault("metadata", {})
            subtask["metadata"].update({"deleted": True, "deleted_at": utcnow(), "delete_reason": reason})
            deleted = subtask
        if self.current_subtask_id == subtask_id:
            next_subtask = self.get_pending_subtask()
            self.set_current_subtask(next_subtask["subtask_id"] if next_subtask else None)
        self.touch()
        return deleted

    def move_subtask(
        self,
        subtask_id: str,
        *,
        before_subtask_id: Optional[str] = None,
        after_subtask_id: Optional[str] = None,
        at_index: Optional[int] = None,
        group_id: Optional[str] = None,
    ) -> bool:
        current_index = self.get_subtask_index(subtask_id)
        if current_index is None:
            return False
        subtask = self.subtasks.pop(current_index)
        insert_at = self._resolve_insert_index(
            before_subtask_id=before_subtask_id,
            after_subtask_id=after_subtask_id,
            at_index=at_index,
        )
        if insert_at is None:
            insert_at = len(self.subtasks)
        if group_id is not None:
            subtask["group_id"] = group_id
        self.subtasks.insert(max(0, min(insert_at, len(self.subtasks))), subtask)
        self.set_current_subtask(self.current_subtask_id)
        self.touch()
        return True

    def _resolve_insert_index(
        self,
        *,
        before_subtask_id: Optional[str] = None,
        after_subtask_id: Optional[str] = None,
        at_index: Optional[int] = None,
    ) -> Optional[int]:
        provided = [value is not None for value in (before_subtask_id, after_subtask_id, at_index)]
        if sum(provided) > 1:
            raise ValueError("Provide only one insert position.")
        if at_index is not None:
            return max(0, min(at_index, len(self.subtasks)))
        if before_subtask_id is not None:
            index = self.get_subtask_index(before_subtask_id)
            if index is None:
                raise ValueError("before_subtask_id not found.")
            return index
        if after_subtask_id is not None:
            index = self.get_subtask_index(after_subtask_id)
            if index is None:
                raise ValueError("after_subtask_id not found.")
            return index + 1
        return None

    def get_current_subtask(self) -> Optional[dict]:
        if self.current_subtask_id:
            return self.get_subtask(self.current_subtask_id)
        return None

    def set_current_subtask(self, subtask_id: Optional[str]) -> None:
        self.current_subtask_id = subtask_id
        self.current_subtask_index = None
        if subtask_id is not None:
            for index, subtask in enumerate(self.subtasks):
                if subtask["subtask_id"] == subtask_id:
                    self.current_subtask_index = index
                    break
        self.touch()

    def all_subtasks_done(self) -> bool:
        active = [subtask for subtask in self.subtasks if subtask["status"] != SubTaskStatus.CANCELLED.value]
        return bool(active) and all(subtask["status"] == SubTaskStatus.DONE.value for subtask in active)

    def any_subtask_failed(self) -> bool:
        return any(subtask["status"] == SubTaskStatus.FAILED.value for subtask in self.subtasks)

    def get_summary(self) -> dict:
        total = len(self.subtasks)
        done = sum(1 for subtask in self.subtasks if subtask["status"] == SubTaskStatus.DONE.value)
        failed = sum(1 for subtask in self.subtasks if subtask["status"] == SubTaskStatus.FAILED.value)
        in_progress = sum(
            1 for subtask in self.subtasks if subtask["status"] == SubTaskStatus.IN_PROGRESS.value
        )
        blocked = sum(1 for subtask in self.subtasks if subtask["status"] == SubTaskStatus.BLOCKED.value)
        cancelled = sum(1 for subtask in self.subtasks if subtask["status"] == SubTaskStatus.CANCELLED.value)
        return {
            "total_subtasks": total,
            "done": done,
            "failed": failed,
            "in_progress": in_progress,
            "blocked": blocked,
            "cancelled": cancelled,
            "pending": total - done - failed - in_progress - blocked - cancelled,
        }
