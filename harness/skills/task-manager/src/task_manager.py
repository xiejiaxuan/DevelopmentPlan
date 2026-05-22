"""Task Manager core logic."""

from __future__ import annotations

import json
import re
from typing import Any, Optional

from tools.config import get_task_db_path
from tools.task_logger import TaskLogger
from tools.sqlite_client import SQLiteClient
from tools.task_state import (
    DEFAULT_PERMISSIONS,
    Phase,
    SubTaskStatus,
    TaskStatus,
    create_task_data,
    is_valid_ticket,
    normalize_ticket,
)

from task_models import Task


OPERATION_PERMISSION_MAP = {
    "code:write": "can_write_code",
    "docs:write": "can_write_docs",
    "tests:write": "can_write_tests",
    "config:write": "can_modify_config",
    "assets:write": "can_modify_assets",
    "pr:submit": "can_submit_pr",
}

DEVELOPMENT_TASK_HIGH_CONFIDENCE = 0.7
DEVELOPMENT_TASK_CANDIDATE_CONFIDENCE = 0.35
DEVELOPMENT_TASK_AMBIGUITY_MARGIN = 0.15
TASK_RESOLUTION_ACTIVE_STATUSES = {
    TaskStatus.PENDING.value,
    TaskStatus.IN_PROGRESS.value,
}


def _tokenize_for_match(text: str) -> set[str]:
    tokens = {
        token.lower()
        for token in re.findall(r"[A-Za-z0-9_#-]+|[\u4e00-\u9fff]{2,}", text or "")
        if token.strip()
    }
    for chunk in re.findall(r"[\u4e00-\u9fff]{2,}", text or ""):
        tokens.update(chunk[index : index + 2] for index in range(0, max(len(chunk) - 1, 0)))
    return tokens


def _task_search_text(task: dict[str, Any]) -> str:
    searchable = {
        "task_id": task.get("task_id"),
        "title": task.get("title"),
        "objective": task.get("objective"),
        "project": task.get("project"),
        "ticket": task.get("ticket"),
        "project_path": task.get("project_path"),
        "tags": task.get("tags"),
        "related_paths": task.get("related_paths"),
        "context": task.get("context"),
        "metadata": task.get("metadata"),
    }
    return json.dumps(searchable, ensure_ascii=False).lower()


def _iter_text_values(value: Any, path: str = "value"):
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from _iter_text_values(item, f"{path}.{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _iter_text_values(item, f"{path}[{index}]")


def _validate_text_not_corrupted(payload: dict[str, Any], *, operation: str) -> None:
    for path, text in _iter_text_values(payload):
        if "\ufffd" in text or "???" in text:
            raise ValueError(
                f"{operation} rejected because {path} appears to contain shell-encoding-corrupted text. "
                "Use a UTF-8 file input or raw stdin input instead of a PowerShell text pipeline."
            )


def _summarize_subtasks(subtasks: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(subtasks)
    counts = {
        "done": 0,
        "failed": 0,
        "in_progress": 0,
        "blocked": 0,
        "cancelled": 0,
        "pending": 0,
    }
    for subtask in subtasks:
        status = subtask.get("status")
        if status in counts:
            counts[status] += 1
        else:
            counts["pending"] += 1
    return {"total": total, **counts}


def _group_requirement_content(group: dict[str, Any]) -> str:
    metadata = group.get("metadata") or {}
    for key in ("requirement", "responsibility", "objective", "summary", "description"):
        value = metadata.get(key)
        if value:
            return str(value)
    return str(group.get("title") or "")


def _outline_subtask_entry(subtask: dict[str, Any], index: int, current_subtask_id: Optional[str]) -> dict[str, Any]:
    artifacts = subtask.get("artifacts") or {}
    completion_notes = []
    if artifacts:
        completion_notes.append("已有执行产物")
    if subtask.get("error"):
        completion_notes.append(f"错误：{subtask.get('error')}")
    if subtask.get("completed_at"):
        completion_notes.append(f"完成时间：{subtask.get('completed_at')}")
    if subtask.get("started_at") and not subtask.get("completed_at"):
        completion_notes.append(f"开始时间：{subtask.get('started_at')}")
    requirement_content = subtask.get("objective") or subtask.get("title") or ""
    requirement_slice = subtask.get("requirement_slice") or {}
    if isinstance(requirement_slice, dict):
        requirement_content = requirement_slice.get("objective") or requirement_slice.get("summary") or requirement_content
    return {
        "no": index,
        "subtask_id": subtask.get("subtask_id"),
        "task_name": subtask.get("title") or subtask.get("objective"),
        "group_id": subtask.get("group_id"),
        "group_title": subtask.get("group_title"),
        "unit_type": subtask.get("unit_type"),
        "requirement_content": requirement_content,
        "acceptance": subtask.get("acceptance"),
        "status": subtask.get("status"),
        "is_current": subtask.get("subtask_id") == current_subtask_id,
        "completion": "; ".join(completion_notes) if completion_notes else _status_completion_label(subtask.get("status")),
        "worker": subtask.get("worker"),
    }


def _status_completion_label(status: Optional[str]) -> str:
    labels = {
        SubTaskStatus.PENDING.value: "未开始",
        SubTaskStatus.IN_PROGRESS.value: "进行中",
        SubTaskStatus.DONE.value: "已完成",
        SubTaskStatus.FAILED.value: "失败",
        SubTaskStatus.BLOCKED.value: "阻塞",
        SubTaskStatus.CANCELLED.value: "已取消",
    }
    return labels.get(status or "", status or "未知")


class TaskManager:
    """Persist and manage tasks, subtasks, permissions, and workflow history."""

    def __init__(self, db_path: Optional[str] = None):
        self.db = SQLiteClient(db_path or get_task_db_path())
        self.logger = TaskLogger()

    def create_task(
        self,
        objective: str,
        project: Optional[str] = None,
        *,
        title: Optional[str] = None,
        ticket: Optional[str] = None,
        project_path: Optional[str] = None,
        tags: Optional[list[str]] = None,
        related_paths: Optional[list[str]] = None,
        parent_task_id: Optional[str] = None,
        related_task_ids: Optional[list[str]] = None,
        context: Optional[dict[str, Any]] = None,
        metadata: Optional[dict[str, Any]] = None,
        permissions: Optional[dict[str, Any]] = None,
    ) -> dict:
        _validate_text_not_corrupted(
            {
                "objective": objective,
                "project": project,
                "title": title,
                "tags": tags,
                "related_paths": related_paths,
                "parent_task_id": parent_task_id,
                "related_task_ids": related_task_ids,
                "context": context,
                "metadata": metadata,
            },
            operation="create_task",
        )
        ticket = normalize_ticket(ticket)
        if not is_valid_ticket(ticket):
            self.logger.error("task_create_failed", "Invalid ticket format", payload={"ticket": ticket})
            raise ValueError("Invalid ticket format. Expected '#37294' or '#31593#31759'.")
        if parent_task_id and self.get_task(parent_task_id) is None:
            raise ValueError("Parent task not found.")
        for related_id in related_task_ids or []:
            if self.get_task(related_id) is None:
                raise ValueError(f"Related task not found: {related_id}")
        task_id = self.db.new_id()
        data = create_task_data(
            task_id,
            objective,
            project,
            ticket=ticket,
            title=title,
            project_path=project_path,
            tags=tags,
            related_paths=related_paths,
            parent_task_id=parent_task_id,
            related_task_ids=related_task_ids,
            context=context,
            metadata=metadata,
            permissions=permissions,
        )
        self.db.insert(task_id, data)
        self._attach_new_task_links(task_id, parent_task_id=parent_task_id, related_task_ids=related_task_ids or [])
        self.logger.info(
            "task_created",
            f"Task created: {title or objective}",
            task_id=task_id,
            payload={"project": project, "ticket": ticket},
        )
        return {
            "task_id": task_id,
            "message": f"Task created: {objective[:50]}",
            "current_subtask_id": data["current_subtask_id"],
            "current_subtask_unit_type": "requirement-review",
            "recommended_skill": "requirement-map",
            "next_action": "Run requirement-map overview to create coarse requirement blocks before detail analysis.",
        }

    def get_task(self, task_id: str) -> Optional[Task]:
        data = self.db.get(task_id)
        if not data:
            return None
        task = Task.from_dict(data)
        if task.to_dict() != data:
            self.db.update(task_id, task.to_dict())
        return task

    def get_task_data(self, task_id: str) -> Optional[dict]:
        task = self.get_task(task_id)
        return task.to_dict() if task else None

    def search_tasks(self, query: str) -> list[dict]:
        return self.db.search(query)

    def resolve_development_task(
        self,
        objective: str,
        *,
        project: Optional[str] = None,
        ticket: Optional[str] = None,
        project_path: Optional[str] = None,
        tags: Optional[list[str]] = None,
        context: Optional[dict[str, Any]] = None,
        metadata: Optional[dict[str, Any]] = None,
        confidence_threshold: float = DEVELOPMENT_TASK_HIGH_CONFIDENCE,
        ambiguity_margin: float = DEVELOPMENT_TASK_AMBIGUITY_MARGIN,
        actor: str = "agent",
    ) -> dict[str, Any]:
        """Bind a development/fix conversation to an existing task or create one."""
        _validate_text_not_corrupted(
            {
                "objective": objective,
                "project": project,
                "ticket": ticket,
                "project_path": project_path,
                "tags": tags,
                "context": context,
                "metadata": metadata,
            },
            operation="resolve_development_task",
        )
        normalized_ticket = normalize_ticket(ticket)
        if not is_valid_ticket(normalized_ticket):
            raise ValueError("Invalid ticket format. Expected '#37294' or '#31593#31759'.")

        candidates = self._rank_development_task_candidates(
            objective,
            project=project,
            ticket=normalized_ticket,
            project_path=project_path,
            tags=tags,
            context=context,
        )
        high_confidence = [
            candidate
            for candidate in candidates
            if candidate["confidence"] >= confidence_threshold
        ]
        if len(high_confidence) == 1:
            return self._select_development_task(high_confidence[0], objective=objective, actor=actor)
        if len(high_confidence) > 1:
            top = high_confidence[0]
            second = high_confidence[1]
            if top["confidence"] - second["confidence"] >= ambiguity_margin:
                return self._select_development_task(top, objective=objective, actor=actor)
            return {
                "success": False,
                "action": "needs_user_selection",
                "message": "Multiple related development tasks matched. Ask the user which task should be used.",
                "objective": objective,
                "candidates": high_confidence,
            }
        related_candidates = [
            candidate
            for candidate in candidates
            if candidate["confidence"] >= DEVELOPMENT_TASK_CANDIDATE_CONFIDENCE
        ]
        if len(related_candidates) > 1:
            return {
                "success": False,
                "action": "needs_user_selection",
                "message": "Multiple possible development tasks matched below auto-selection confidence. Ask the user which task should be used.",
                "objective": objective,
                "candidates": related_candidates,
            }

        created = self.create_task(
            objective,
            project=project,
            title=objective[:80],
            ticket=normalized_ticket,
            project_path=project_path,
            tags=tags,
            context=context,
            metadata={
                **(metadata or {}),
                "created_by": "resolve_development_task",
                "task_binding_required": True,
            },
        )
        task = self.get_task(created["task_id"])
        return {
            "success": True,
            "action": "created",
            "task_id": created["task_id"],
            "task": task.to_dict() if task else None,
            "current_subtask": self.get_current_subtask(created["task_id"]),
            "permissions": self.get_permissions(created["task_id"]),
            "next_action": (
                "Use requirement-review for a lightweight plan or requirement-map, then write approved "
                "development/fix subtasks and execute them through task-executor."
            ),
        }

    def list_tasks(self, status: Optional[str] = None, phase: Optional[str] = None) -> list[dict]:
        tasks = [Task.from_dict(task).to_dict() for task in self.db.get_all()]
        if status is not None:
            tasks = [task for task in tasks if task.get("status") == status]
        if phase is not None:
            tasks = [task for task in tasks if task.get("phase") == phase]
        return tasks

    def link_task(
        self,
        task_id: str,
        target_task_id: str,
        *,
        relation: str = "related",
        actor: str = "system",
    ) -> dict:
        task = self.get_task(task_id)
        target = self.get_task(target_task_id)
        if task is None or target is None:
            self.logger.error(
                "task_link_failed",
                "Task not found",
                task_id=task_id,
                payload={"target_task_id": target_task_id, "relation": relation},
            )
            return {"success": False, "message": "Task not found"}
        if task_id == target_task_id:
            return {"success": False, "message": "Cannot link a task to itself"}
        if relation == "child":
            self._set_parent_child(parent=task, child=target, actor=actor)
        elif relation == "parent":
            self._set_parent_child(parent=target, child=task, actor=actor)
        elif relation == "related":
            self._add_unique(task.related_task_ids, target.task_id)
            self._add_unique(target.related_task_ids, task.task_id)
            task.add_event("task_linked", "Task linked", payload={"target_task_id": target.task_id, "relation": relation}, actor=actor)
            target.add_event("task_linked", "Task linked", payload={"target_task_id": task.task_id, "relation": relation}, actor=actor)
        else:
            return {"success": False, "message": "Unsupported relation. Use child, parent, or related."}

        self.db.update(task.task_id, task.to_dict())
        self.db.update(target.task_id, target.to_dict())
        self.logger.info(
            "task_linked",
            "Task link updated",
            task_id=task_id,
            payload={"target_task_id": target_task_id, "relation": relation, "actor": actor},
        )
        return {"success": True, "task_id": task_id, "target_task_id": target_task_id, "relation": relation}

    def unlink_task(
        self,
        task_id: str,
        target_task_id: str,
        *,
        relation: Optional[str] = None,
        actor: str = "system",
    ) -> dict:
        task = self.get_task(task_id)
        target = self.get_task(target_task_id)
        if task is None or target is None:
            return {"success": False, "message": "Task not found"}
        relations = [relation] if relation else ["child", "parent", "related"]
        changed = False
        if "child" in relations and target_task_id in task.child_task_ids:
            task.child_task_ids.remove(target_task_id)
            if target.parent_task_id == task_id:
                target.parent_task_id = None
            changed = True
        if "parent" in relations and task.parent_task_id == target_task_id:
            task.parent_task_id = None
            if task_id in target.child_task_ids:
                target.child_task_ids.remove(task_id)
            changed = True
        if "related" in relations:
            changed = self._remove_if_present(task.related_task_ids, target_task_id) or changed
            changed = self._remove_if_present(target.related_task_ids, task_id) or changed
        if not changed:
            return {"success": False, "message": "Task link not found"}
        task.add_event("task_unlinked", "Task link removed", payload={"target_task_id": target_task_id, "relation": relation or "any"}, actor=actor)
        target.add_event("task_unlinked", "Task link removed", payload={"target_task_id": task_id, "relation": relation or "any"}, actor=actor)
        self.db.update(task.task_id, task.to_dict())
        self.db.update(target.task_id, target.to_dict())
        return {"success": True, "task_id": task_id, "target_task_id": target_task_id, "relation": relation or "any"}

    def get_task_links(self, task_id: str) -> dict:
        task = self.get_task(task_id)
        if task is None:
            return {"success": False, "message": "Task not found"}

        def summarize(linked_id: Optional[str]) -> Optional[dict]:
            if not linked_id:
                return None
            linked = self.get_task(linked_id)
            if linked is None:
                return {"task_id": linked_id, "missing": True}
            return {
                "task_id": linked.task_id,
                "title": linked.title,
                "ticket": linked.ticket,
                "status": linked.status,
                "phase": linked.phase,
            }

        return {
            "success": True,
            "task_id": task_id,
            "parent": summarize(task.parent_task_id),
            "children": [summarize(item) for item in task.child_task_ids],
            "related": [summarize(item) for item in task.related_task_ids],
        }

    def _rank_development_task_candidates(
        self,
        objective: str,
        *,
        project: Optional[str],
        ticket: Optional[str],
        project_path: Optional[str],
        tags: Optional[list[str]],
        context: Optional[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        query_tokens = _tokenize_for_match(
            " ".join(
                [
                    objective or "",
                    project or "",
                    ticket or "",
                    project_path or "",
                    " ".join(tags or []),
                    json.dumps(context or {}, ensure_ascii=False),
                ]
            )
        )
        candidates: list[dict[str, Any]] = []
        for task in self.list_tasks():
            if task.get("status") not in TASK_RESOLUTION_ACTIVE_STATUSES:
                continue
            score, reasons = self._score_development_task_match(
                task,
                objective=objective,
                query_tokens=query_tokens,
                project=project,
                ticket=ticket,
                project_path=project_path,
                tags=tags,
            )
            if score <= 0:
                continue
            candidates.append(
                {
                    "task_id": task["task_id"],
                    "title": task.get("title"),
                    "objective": task.get("objective"),
                    "project": task.get("project"),
                    "ticket": task.get("ticket"),
                    "status": task.get("status"),
                    "phase": task.get("phase"),
                    "current_subtask_id": task.get("current_subtask_id"),
                    "confidence": round(min(score, 1.0), 3),
                    "match_reasons": reasons,
                }
            )
        candidates.sort(key=lambda item: (-item["confidence"], item.get("updated_at", ""), item["task_id"]))
        return candidates

    def _score_development_task_match(
        self,
        task: dict[str, Any],
        *,
        objective: str,
        query_tokens: set[str],
        project: Optional[str],
        ticket: Optional[str],
        project_path: Optional[str],
        tags: Optional[list[str]],
    ) -> tuple[float, list[str]]:
        score = 0.0
        reasons: list[str] = []
        haystack = _task_search_text(task)

        if ticket and task.get("ticket") == ticket:
            score += 0.75
            reasons.append("ticket_exact")
        if project and str(task.get("project") or "").lower() == project.lower():
            score += 0.1
            reasons.append("project_exact")
        if project_path and str(task.get("project_path") or "").lower() == project_path.lower():
            score += 0.15
            reasons.append("project_path_exact")

        task_tags = {str(item).lower() for item in task.get("tags") or []}
        requested_tags = {str(item).lower() for item in tags or []}
        tag_overlap = task_tags & requested_tags
        if tag_overlap:
            score += min(0.15, 0.05 * len(tag_overlap))
            reasons.append("tag_overlap")

        if objective and objective.lower() in haystack:
            score += 0.45
            reasons.append("objective_substring")

        task_tokens = _tokenize_for_match(haystack)
        if query_tokens and task_tokens:
            overlap = query_tokens & task_tokens
            if overlap:
                ratio = len(overlap) / max(len(query_tokens), 1)
                score += min(0.35, ratio * 0.45)
                reasons.append("keyword_overlap")

        return score, reasons

    def _select_development_task(self, candidate: dict[str, Any], *, objective: str, actor: str) -> dict[str, Any]:
        task_id = candidate["task_id"]
        task = self.get_task(task_id)
        if task is not None:
            task.add_event(
                "development_task_selected",
                "Development conversation bound to existing task",
                payload={"objective": objective, "confidence": candidate["confidence"], "match_reasons": candidate["match_reasons"]},
                actor=actor,
            )
            self.db.update(task_id, task.to_dict())
        return {
            "success": True,
            "action": "selected",
            "task_id": task_id,
            "confidence": candidate["confidence"],
            "candidate": candidate,
            "task": task.to_dict() if task else None,
            "current_subtask": self.get_current_subtask(task_id),
            "permissions": self.get_permissions(task_id),
            "next_action": (
                "Use this as the conversation task. Code changes must happen from an approved "
                "development/fix subtask and be executed through task-executor."
            ),
        }

    def update_task(self, task_id: str, patch: dict[str, Any], *, actor: str = "system") -> dict:
        try:
            _validate_text_not_corrupted({"patch": patch}, operation="update_task")
        except ValueError as exc:
            self.logger.error("task_update_failed", str(exc), task_id=task_id)
            return {"success": False, "message": str(exc)}

        task = self.get_task(task_id)
        if task is None:
            self.logger.error("task_update_failed", "Task not found", task_id=task_id)
            return {"success": False, "message": "Task not found"}

        for key, value in patch.items():
            if key in {"task_id", "created_at"}:
                continue
            if key == "ticket":
                value = normalize_ticket(value)
                if not is_valid_ticket(value):
                    self.logger.error(
                        "task_update_failed",
                        "Invalid ticket format",
                        task_id=task_id,
                        payload={"ticket": value},
                    )
                    return {"success": False, "message": "Invalid ticket format"}
            if hasattr(task, key):
                setattr(task, key, value)

        task.touch()
        task.add_event("task_updated", "Task fields updated", payload={"patch": patch}, actor=actor)
        self.db.update(task_id, task.to_dict())
        self.logger.info("task_updated", "Task updated", task_id=task_id, payload={"patch": patch, "actor": actor})
        return {"success": True, "task_id": task_id}

    def update_phase(self, task_id: str, phase: str, *, actor: str = "system") -> dict:
        task = self.get_task(task_id)
        if task is None:
            self.logger.error("phase_update_failed", "Task not found", task_id=task_id, payload={"phase": phase})
            return {"success": False, "message": "Task not found"}

        task.apply_phase(phase)
        task.add_event("phase_changed", f"Phase changed to {phase}", payload={"phase": phase}, actor=actor)
        self.db.update(task_id, task.to_dict())
        self.logger.info("phase_changed", f"Phase changed to {phase}", task_id=task_id, payload={"actor": actor})
        return {"success": True, "phase": phase}

    def update_permissions(self, task_id: str, **permission_updates: Any) -> dict:
        task = self.get_task(task_id)
        if task is None:
            self.logger.error("permissions_update_failed", "Task not found", task_id=task_id)
            return {"success": False, "message": "Task not found"}

        clean_updates = {key: value for key, value in permission_updates.items() if value is not None}
        task.merge_permissions(clean_updates)
        task.add_event(
            "permissions_updated",
            "Task permissions updated",
            payload={"permissions": clean_updates},
        )
        self.db.update(task_id, task.to_dict())
        self.logger.info(
            "permissions_updated",
            "Task permissions updated",
            task_id=task_id,
            payload={"permissions": clean_updates},
        )
        return {"success": True, "permissions": task.permissions}

    def append_event(
        self,
        task_id: str,
        event_type: str,
        message: str,
        payload: Optional[dict[str, Any]] = None,
        actor: str = "system",
    ) -> dict:
        try:
            _validate_text_not_corrupted(
                {"message": message, "payload": payload, "actor": actor},
                operation="append_event",
            )
        except ValueError as exc:
            self.logger.error("event_append_failed", str(exc), task_id=task_id, payload={"event_type": event_type})
            return {"success": False, "message": str(exc)}

        task = self.get_task(task_id)
        if task is None:
            self.logger.error("event_append_failed", "Task not found", task_id=task_id, payload={"event_type": event_type})
            return {"success": False, "message": "Task not found"}
        event = task.add_event(event_type, message, payload=payload, actor=actor)
        self.db.update(task_id, task.to_dict())
        self.logger.info(event_type, message, task_id=task_id, payload={"actor": actor, "payload": payload or {}})
        return {"success": True, "event": event}

    def close_task(self, task_id: str, *, actor: str = "system") -> dict:
        task = self.get_task(task_id)
        if task is None:
            self.logger.error("task_close_failed", "Task not found", task_id=task_id)
            return {"success": False, "message": "Task not found"}

        task.status = TaskStatus.DONE.value
        task.set_current_subtask(None)
        task.apply_phase(Phase.COMPLETED.value)
        task.add_event("task_closed", "Task closed", payload=task.get_summary(), actor=actor)
        self.db.update(task_id, task.to_dict())
        self.logger.info("task_closed", "Task closed", task_id=task_id, payload={"actor": actor})

        summary = task.get_summary()
        return {
            "success": True,
            "summary": summary,
            "message": f"Task closed. Done: {summary['done']}/{summary['total_subtasks']}",
        }

    def delete_task(self, task_id: str, *, actor: str = "system") -> dict:
        task = self.get_task(task_id)
        if task is None:
            self.logger.error("task_delete_failed", "Task not found", task_id=task_id)
            return {"success": False, "message": "Task not found"}

        deleted = self.db.delete(task_id)
        if not deleted:
            self.logger.error("task_delete_failed", "Task delete failed", task_id=task_id)
            return {"success": False, "message": "Task delete failed"}

        self.logger.info(
            "task_deleted",
            f"Task deleted: {task.title}",
            task_id=task_id,
            payload={"actor": actor, "title": task.title, "ticket": task.ticket},
        )
        return {"success": True, "task_id": task_id, "message": "Task deleted"}

    def add_subtask(
        self,
        task_id: str,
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
        try:
            _validate_text_not_corrupted(
                {
                    "objective": objective,
                    "acceptance": acceptance,
                    "unit_type": unit_type,
                    "title": title,
                    "files": files,
                    "steps": steps,
                    "metadata": metadata,
                    "requirement_slice": requirement_slice,
                    "scope": scope,
                    "constraints": constraints,
                    "requirement_refs": requirement_refs,
                    "group_id": group_id,
                    "group_title": group_title,
                    "group_kind": group_kind,
                },
                operation="add_subtask",
            )
        except ValueError as exc:
            self.logger.error("subtask_add_failed", str(exc), task_id=task_id)
            return {"success": False, "message": str(exc)}

        task = self.get_task(task_id)
        if task is None:
            self.logger.error("subtask_add_failed", "Task not found", task_id=task_id)
            return {"success": False, "message": "Task not found"}

        current_before_add = task.get_current_subtask()
        try:
            subtask = task.add_subtask(
                objective,
                acceptance,
                unit_type,
                title=title,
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
                insert_before_delivery=insert_before_delivery,
                group_id=group_id,
                group_title=group_title,
                group_order=group_order,
                group_kind=group_kind,
                order=order,
                is_group_entry=is_group_entry,
                before_subtask_id=before_subtask_id,
                after_subtask_id=after_subtask_id,
                at_index=at_index,
            )
        except ValueError as exc:
            return {"success": False, "message": str(exc)}
        should_enter_new_subtask = task.current_subtask_id is None
        if current_before_add is not None:
            current_done_gate = (
                current_before_add.get("status") == SubTaskStatus.DONE.value
                and current_before_add.get("permissions", {}).get("can_auto_advance") is False
            )
            delivery_bugfix = (
                current_before_add.get("unit_type") == "delivery-test"
                and subtask.get("unit_type") != "delivery-test"
            )
            should_enter_new_subtask = should_enter_new_subtask or current_done_gate or delivery_bugfix

        if should_enter_new_subtask:
            task.set_current_subtask(subtask["subtask_id"])
        task.status = TaskStatus.IN_PROGRESS.value
        task.add_event(
            "subtask_added",
            f"Subtask added: {subtask['title']}",
            payload={"subtask_id": subtask["subtask_id"], "unit_type": unit_type},
        )
        self.db.update(task_id, task.to_dict())
        self.logger.info(
            "subtask_added",
            f"Subtask added: {subtask['title']}",
            task_id=task_id,
            payload={"subtask_id": subtask["subtask_id"], "unit_type": unit_type},
        )
        return {
            "success": True,
            "subtask_id": subtask["subtask_id"],
            "message": f"Subtask added: {objective[:50]}",
        }

    def create_subtask_group(
        self,
        task_id: str,
        group_id: str,
        title: str,
        *,
        order: int = 0,
        group_kind: str = "requirement-block",
        source_artifact: Optional[str] = None,
        detail_artifact: Optional[str] = None,
        status: str = "pending_detail",
        metadata: Optional[dict[str, Any]] = None,
        actor: str = "system",
    ) -> dict:
        try:
            _validate_text_not_corrupted(
                {
                    "group_id": group_id,
                    "title": title,
                    "group_kind": group_kind,
                    "source_artifact": source_artifact,
                    "detail_artifact": detail_artifact,
                    "metadata": metadata,
                },
                operation="create_subtask_group",
            )
        except ValueError as exc:
            return {"success": False, "message": str(exc)}
        task = self.get_task(task_id)
        if task is None:
            return {"success": False, "message": "Task not found"}
        group = task.create_subtask_group(
            group_id,
            title,
            order=order,
            group_kind=group_kind,
            source_artifact=source_artifact,
            detail_artifact=detail_artifact,
            status=status,
            metadata=metadata,
        )
        task.add_event("subtask_group_upserted", f"Subtask group upserted: {title}", payload=group, actor=actor)
        self.db.update(task_id, task.to_dict())
        return {"success": True, "group": group}

    def list_subtask_groups(self, task_id: str) -> list[dict]:
        task = self.get_task(task_id)
        if task is None:
            return []
        return sorted(task.subtask_groups, key=lambda item: (item.get("order", 0), item.get("created_at", "")))

    def set_group_status(
        self,
        task_id: str,
        group_id: str,
        status: str,
        *,
        detail_artifact: Optional[str] = None,
        actor: str = "system",
    ) -> dict:
        task = self.get_task(task_id)
        if task is None:
            return {"success": False, "message": "Task not found"}
        if not task.set_group_status(group_id, status, detail_artifact=detail_artifact):
            return {"success": False, "message": "Subtask group not found"}
        task.add_event(
            "subtask_group_status_updated",
            f"Subtask group status updated: {group_id}",
            payload={"group_id": group_id, "status": status, "detail_artifact": detail_artifact},
            actor=actor,
        )
        self.db.update(task_id, task.to_dict())
        return {"success": True, "group_id": group_id, "status": status}

    def delete_subtask(self, subtask_id: str, *, reason: Optional[str] = None, hard: bool = False, actor: str = "system") -> dict:
        task = self._find_task_by_subtask_id(subtask_id)
        if task is None:
            return {"success": False, "message": "Subtask not found"}
        deleted = task.delete_subtask(subtask_id, reason=reason, hard=hard)
        if deleted is None:
            return {"success": False, "message": "Subtask not found"}
        task.add_event(
            "subtask_deleted",
            f"Subtask deleted: {subtask_id}",
            payload={"subtask_id": subtask_id, "hard": hard, "reason": reason},
            actor=actor,
        )
        self._recompute_task_status(task)
        self.db.update(task.task_id, task.to_dict())
        return {"success": True, "subtask_id": subtask_id, "hard": hard}

    def move_subtask(
        self,
        subtask_id: str,
        *,
        before_subtask_id: Optional[str] = None,
        after_subtask_id: Optional[str] = None,
        at_index: Optional[int] = None,
        group_id: Optional[str] = None,
        actor: str = "system",
    ) -> dict:
        task = self._find_task_by_subtask_id(subtask_id)
        if task is None:
            return {"success": False, "message": "Subtask not found"}
        try:
            moved = task.move_subtask(
                subtask_id,
                before_subtask_id=before_subtask_id,
                after_subtask_id=after_subtask_id,
                at_index=at_index,
                group_id=group_id,
            )
        except ValueError as exc:
            return {"success": False, "message": str(exc)}
        if not moved:
            return {"success": False, "message": "Subtask not found"}
        task.add_event(
            "subtask_moved",
            f"Subtask moved: {subtask_id}",
            payload={
                "subtask_id": subtask_id,
                "before_subtask_id": before_subtask_id,
                "after_subtask_id": after_subtask_id,
                "at_index": at_index,
                "group_id": group_id,
            },
            actor=actor,
        )
        self.db.update(task.task_id, task.to_dict())
        return {"success": True, "subtask_id": subtask_id}

    def insert_subtasks_batch(self, task_id: str, items: list[dict[str, Any]], *, actor: str = "system") -> dict:
        added: list[str] = []
        for item in items:
            result = self.add_subtask(
                task_id,
                item["objective"],
                acceptance=item.get("acceptance"),
                unit_type=item.get("unit_type"),
                title=item.get("title"),
                files=item.get("files"),
                steps=item.get("steps"),
                metadata=item.get("metadata"),
                depends_on=item.get("depends_on"),
                priority=item.get("priority"),
                permissions=item.get("permissions"),
                requirement_slice=item.get("requirement_slice"),
                scope=item.get("scope"),
                constraints=item.get("constraints"),
                requirement_refs=item.get("requirement_refs"),
                insert_before_delivery=item.get("insert_before_delivery", True),
                group_id=item.get("group_id"),
                group_title=item.get("group_title"),
                group_order=item.get("group_order"),
                group_kind=item.get("group_kind"),
                order=item.get("order"),
                is_group_entry=bool(item.get("is_group_entry", False)),
                before_subtask_id=item.get("before_subtask_id"),
                after_subtask_id=item.get("after_subtask_id"),
                at_index=item.get("at_index"),
            )
            if not result.get("success"):
                return {"success": False, "message": result.get("message"), "added": added}
            added.append(result["subtask_id"])
        self.append_event(
            task_id,
            "subtasks_batch_inserted",
            f"Batch inserted {len(added)} subtasks",
            payload={"subtask_ids": added},
            actor=actor,
        )
        return {"success": True, "subtask_ids": added, "count": len(added)}

    def list_subtasks(self, task_id: str, status: Optional[str] = None) -> list[dict]:
        task = self.get_task(task_id)
        if task is None:
            return []
        return task.list_subtasks(status=status)

    def get_current_subtask(self, task_id: str) -> Optional[dict]:
        task = self.get_task(task_id)
        if task is None:
            return None
        current = task.get_current_subtask()
        if current is not None:
            return current
        pending = task.get_pending_subtask()
        if pending is not None:
            task.set_current_subtask(pending["subtask_id"])
            self.db.update(task.task_id, task.to_dict())
            return task.get_current_subtask()
        return None

    def poll_pending_subtask(self, task_id: Optional[str] = None, *, worker: Optional[str] = None) -> Optional[dict]:
        if task_id:
            task = self.get_task(task_id)
            if task is None:
                return None
            return self._claim_pending_subtask(task, worker=worker)

        for task_data in self.db.get_all():
            task = Task.from_dict(task_data)
            claimed = self._claim_pending_subtask(task, worker=worker)
            if claimed is not None:
                return claimed
        return None

    def update_subtask(
        self,
        subtask_id: str,
        status: str,
        artifacts: Optional[dict] = None,
        error: Optional[str] = None,
        worker: Optional[str] = None,
    ) -> dict:
        task = self._find_task_by_subtask_id(subtask_id)
        if task is None:
            self.logger.error("subtask_update_failed", "Subtask not found", payload={"subtask_id": subtask_id})
            return {"success": False, "message": "Subtask not found"}

        subtask_before_update = task.get_subtask(subtask_id)
        can_auto_advance = bool(
            (subtask_before_update or {}).get("permissions", {}).get("can_auto_advance", True)
        )
        task.update_subtask_status(subtask_id, status, artifacts, error, worker=worker)
        if status == SubTaskStatus.IN_PROGRESS.value:
            task.set_current_subtask(subtask_id)
        elif task.current_subtask_id == subtask_id and status in {
            SubTaskStatus.DONE.value,
            SubTaskStatus.FAILED.value,
            SubTaskStatus.BLOCKED.value,
        }:
            if can_auto_advance:
                next_subtask = task.get_pending_subtask()
                task.set_current_subtask(next_subtask["subtask_id"] if next_subtask else None)
            else:
                task.set_current_subtask(subtask_id)
        task.add_event(
            "subtask_updated",
            f"Subtask updated: {subtask_id}",
            payload={"subtask_id": subtask_id, "status": status},
        )
        self._recompute_task_status(task)
        self.db.update(task.task_id, task.to_dict())
        self.logger.info(
            "subtask_updated",
            f"Subtask updated: {subtask_id}",
            task_id=task.task_id,
            payload={"subtask_id": subtask_id, "status": status, "worker": worker},
        )
        return {"success": True, "subtask_id": subtask_id, "status": status}

    def patch_subtask(self, subtask_id: str, patch: dict[str, Any]) -> dict:
        task = self._find_task_by_subtask_id(subtask_id)
        if task is None:
            self.logger.error("subtask_patch_failed", "Subtask not found", payload={"subtask_id": subtask_id})
            return {"success": False, "message": "Subtask not found"}

        task.update_subtask_fields(subtask_id, patch)
        task.add_event(
            "subtask_patched",
            f"Subtask patched: {subtask_id}",
            payload={"subtask_id": subtask_id, "patch": patch},
        )
        self.db.update(task.task_id, task.to_dict())
        self.logger.info(
            "subtask_patched",
            f"Subtask patched: {subtask_id}",
            task_id=task.task_id,
            payload={"subtask_id": subtask_id, "patch": patch},
        )
        return {"success": True, "subtask_id": subtask_id}

    def complete_subtask(self, subtask_id: str, artifacts: Optional[dict] = None) -> dict:
        return self.update_subtask(subtask_id, SubTaskStatus.DONE.value, artifacts=artifacts)

    def fail_subtask(self, subtask_id: str, error: str) -> dict:
        return self.update_subtask(subtask_id, SubTaskStatus.FAILED.value, error=error)

    def get_task_permissions(self, task_id: str) -> dict:
        task = self.get_task(task_id)
        return task.permissions if task else DEFAULT_PERMISSIONS.copy()

    def get_permissions(self, task_id: str) -> dict:
        task_permissions = self.get_task_permissions(task_id)
        current_subtask = self.get_current_subtask(task_id)
        if current_subtask is None:
            return task_permissions
        if current_subtask.get("status") == SubTaskStatus.DONE.value:
            return task_permissions
        effective = dict(task_permissions)
        effective.update(current_subtask.get("permissions", {}))
        return effective

    def migrate_permissions(self) -> dict:
        migrated = 0
        total = 0
        for task_data in self.db.get_all():
            total += 1
            task = Task.from_dict(task_data)
            normalized = task.to_dict()
            if normalized != task_data:
                self.db.update(task.task_id, normalized)
                migrated += 1
        self.logger.info("permissions_migrated", "Historical task permissions migrated", payload={"total": total, "migrated": migrated})
        return {"success": True, "total": total, "migrated": migrated}

    def can_write_code(self, task_id: str) -> bool:
        return self.get_permissions(task_id).get("can_write_code", False)

    def can_perform(self, task_id: str, operation: str) -> bool:
        permissions = self.get_permissions(task_id)
        mapped_permission = OPERATION_PERMISSION_MAP.get(operation)
        if mapped_permission:
            return bool(permissions.get(mapped_permission, False))
        return operation in permissions.get("allowed_operations", [])

    def get_task_summary(self, task_id: str) -> Optional[dict]:
        task = self.get_task(task_id)
        return task.get_summary() if task else None

    def get_task_outline(self, task_id: str) -> Optional[dict]:
        task = self.get_task(task_id)
        if task is None:
            return None
        task_data = task.to_dict()
        groups_by_id = {group.get("group_id"): group for group in task_data.get("subtask_groups", [])}
        grouped: dict[str, dict[str, Any]] = {}
        ungrouped = {
            "group_id": None,
            "group_no": "未分组",
            "group_title": "未分组",
            "group_status": None,
            "requirement_content": "",
            "completion": _summarize_subtasks([]),
            "subtasks": [],
        }
        sorted_groups = sorted(
            groups_by_id.values(),
            key=lambda item: (item.get("order", 0), str(item.get("group_id", ""))),
        )
        for index, group in enumerate(sorted_groups, start=1):
            group_id = group.get("group_id")
            grouped[group_id] = {
                "group_id": group_id,
                "group_no": f"G{index:02d}",
                "group_title": group.get("title", group_id),
                "group_status": group.get("status"),
                "requirement_content": _group_requirement_content(group),
                "source_artifact": group.get("source_artifact"),
                "detail_artifact": group.get("detail_artifact"),
                "completion": _summarize_subtasks([]),
                "subtasks": [],
            }

        for index, subtask in enumerate(task_data.get("subtasks", []), start=1):
            entry = _outline_subtask_entry(subtask, index, task_data.get("current_subtask_id"))
            group_id = subtask.get("group_id")
            if group_id in grouped:
                grouped[group_id]["subtasks"].append(entry)
            else:
                ungrouped["subtasks"].append(entry)

        groups = list(grouped.values())
        if ungrouped["subtasks"]:
            groups.insert(0, ungrouped)
        for group in groups:
            group["completion"] = _summarize_subtasks(group["subtasks"])
        return {
            "success": True,
            "task_id": task_data["task_id"],
            "ticket": task_data.get("ticket"),
            "task_name": task_data.get("title"),
            "objective": task_data.get("objective"),
            "phase": task_data.get("phase"),
            "status": task_data.get("status"),
            "current_subtask_id": task_data.get("current_subtask_id"),
            "completion": task.get_summary(),
            "groups": groups,
        }

    def _claim_pending_subtask(self, task: Task, *, worker: Optional[str] = None) -> Optional[dict]:
        subtask = task.get_pending_subtask()
        if subtask is None:
            return None
        task.set_current_subtask(subtask["subtask_id"])
        task.update_subtask_status(
            subtask["subtask_id"],
            SubTaskStatus.IN_PROGRESS.value,
            worker=worker,
        )
        task.status = TaskStatus.IN_PROGRESS.value
        task.add_event(
            "subtask_claimed",
            f"Subtask claimed: {subtask['subtask_id']}",
            payload={"subtask_id": subtask["subtask_id"], "worker": worker},
        )
        self.db.update(task.task_id, task.to_dict())
        return task.get_subtask(subtask["subtask_id"])

    def _recompute_task_status(self, task: Task) -> None:
        if task.all_subtasks_done():
            task.status = TaskStatus.DONE.value
            task.set_current_subtask(None)
        elif task.any_subtask_failed():
            task.status = TaskStatus.IN_PROGRESS.value
        elif any(subtask["status"] == SubTaskStatus.IN_PROGRESS.value for subtask in task.subtasks):
            task.status = TaskStatus.IN_PROGRESS.value
        elif task.subtasks:
            task.status = TaskStatus.IN_PROGRESS.value
        else:
            task.status = TaskStatus.PENDING.value

    def _find_task_by_subtask_id(self, subtask_id: str) -> Optional[Task]:
        for task_data in self.db.get_all():
            task = Task.from_dict(task_data)
            if task.get_subtask(subtask_id):
                return task
        return None

    def _attach_new_task_links(
        self,
        task_id: str,
        *,
        parent_task_id: Optional[str],
        related_task_ids: list[str],
    ) -> None:
        if parent_task_id:
            task = self.get_task(task_id)
            parent = self.get_task(parent_task_id)
            if task is not None and parent is not None:
                self._set_parent_child(parent=parent, child=task, actor="system")
                self.db.update(parent.task_id, parent.to_dict())
                self.db.update(task.task_id, task.to_dict())
        for related_id in related_task_ids:
            if related_id and related_id != task_id:
                self.link_task(task_id, related_id, relation="related", actor="system")

    def _set_parent_child(self, *, parent: Task, child: Task, actor: str) -> None:
        if child.parent_task_id and child.parent_task_id != parent.task_id:
            old_parent = self.get_task(child.parent_task_id)
            if old_parent is not None:
                self._remove_if_present(old_parent.child_task_ids, child.task_id)
                old_parent.add_event(
                    "task_unlinked",
                    "Child task moved to another parent",
                    payload={"child_task_id": child.task_id},
                    actor=actor,
                )
                self.db.update(old_parent.task_id, old_parent.to_dict())
        child.parent_task_id = parent.task_id
        self._add_unique(parent.child_task_ids, child.task_id)
        parent.add_event(
            "task_linked",
            "Child task linked",
            payload={"child_task_id": child.task_id, "relation": "child"},
            actor=actor,
        )
        child.add_event(
            "task_linked",
            "Parent task linked",
            payload={"parent_task_id": parent.task_id, "relation": "parent"},
            actor=actor,
        )

    @staticmethod
    def _add_unique(items: list[str], value: str) -> None:
        if value not in items:
            items.append(value)

    @staticmethod
    def _remove_if_present(items: list[str], value: str) -> bool:
        if value in items:
            items.remove(value)
            return True
        return False
