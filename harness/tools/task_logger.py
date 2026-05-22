"""Daily task-manager logger."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Optional

from tools.config import ensure_log_dir, get_task_manager_log_dir


class TaskLogger:
    def __init__(self) -> None:
        ensure_log_dir()
        self.log_dir = get_task_manager_log_dir()

    def info(
        self,
        event: str,
        message: str,
        *,
        task_id: Optional[str] = None,
        payload: Optional[dict[str, Any]] = None,
    ) -> None:
        self._write("INFO", event, message, task_id=task_id, payload=payload)

    def error(
        self,
        event: str,
        message: str,
        *,
        task_id: Optional[str] = None,
        payload: Optional[dict[str, Any]] = None,
    ) -> None:
        self._write("ERROR", event, message, task_id=task_id, payload=payload)

    def _write(
        self,
        level: str,
        event: str,
        message: str,
        *,
        task_id: Optional[str],
        payload: Optional[dict[str, Any]],
    ) -> None:
        record = {
            "timestamp": datetime.utcnow().isoformat(),
            "level": level,
            "event": event,
            "task_id": task_id,
            "message": message,
            "payload": payload or {},
        }
        log_path = get_task_manager_log_dir() / f"{datetime.utcnow():%Y-%m-%d}.log"
        with log_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
