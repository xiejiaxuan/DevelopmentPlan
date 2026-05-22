"""Path configuration helpers."""

from __future__ import annotations

import os
from pathlib import Path


DEFAULT_DATA_DIR = Path.home() / ".ny-harness" / "data"
DEFAULT_LOG_DIR = Path.home() / ".ny-harness" / "logs"


def get_data_dir() -> Path:
    custom_dir = os.environ.get("NY_HARNESS_DATA_DIR")
    if custom_dir:
        return Path(custom_dir)
    return DEFAULT_DATA_DIR


def get_task_db_path() -> str:
    return str(get_data_dir() / "tasks.db")


def get_task_plan_dir() -> Path:
    return get_data_dir() / "task-plans"


def ensure_data_dir():
    get_data_dir().mkdir(parents=True, exist_ok=True)
    get_task_plan_dir().mkdir(parents=True, exist_ok=True)


def get_log_dir() -> Path:
    custom_dir = os.environ.get("NY_HARNESS_LOG_DIR")
    if custom_dir:
        return Path(custom_dir)
    return DEFAULT_LOG_DIR


def get_task_manager_log_dir() -> Path:
    return get_log_dir() / "task-manager"


def ensure_log_dir():
    get_task_manager_log_dir().mkdir(parents=True, exist_ok=True)
