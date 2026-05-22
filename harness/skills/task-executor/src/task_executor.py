"""Compatibility module for importing task-executor as `task_executor`."""

from executor import (
    CheckerAgent,
    DeveloperAgent,
    ExecutionResult,
    TaskExecutionRequest,
    TaskExecutor,
)

__all__ = [
    "CheckerAgent",
    "DeveloperAgent",
    "ExecutionResult",
    "TaskExecutionRequest",
    "TaskExecutor",
]
