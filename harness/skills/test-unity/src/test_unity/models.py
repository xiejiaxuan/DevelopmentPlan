"""
Unity 自动化测试数据模型
"""

from dataclasses import dataclass, field
from typing import Optional, List
from enum import Enum
import uuid
from datetime import datetime


class StepStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    PASSED = "passed"
    FAILED = "failed"
    TIMEOUT = "timeout"
    SKIPPED = "skipped"


class FlowStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    PASSED = "passed"
    FAILED = "failed"
    TIMEOUT = "timeout"


@dataclass
class StepResult:
    step_id: str
    name: str
    action: str
    status: StepStatus = StepStatus.PENDING
    duration: float = 0.0
    message: str = ""
    error: str = ""

    def to_dict(self) -> dict:
        return {
            "step_id": self.step_id,
            "name": self.name,
            "action": self.action,
            "status": self.status.value,
            "duration": self.duration,
            "message": self.message,
            "error": self.error,
        }


@dataclass
class FlowResult:
    flow_id: str
    flow_name: str
    status: FlowStatus = FlowStatus.PENDING
    total: int = 0
    passed: int = 0
    failed: int = 0
    duration: float = 0.0
    steps: List[StepResult] = field(default_factory=list)
    created_at: str = ""
    error: str = ""

    def __post_init__(self):
        if not self.created_at:
            self.created_at = datetime.utcnow().isoformat()

    def add_step(self, step: StepResult):
        self.steps.append(step)
        self.total += 1
        if step.status == StepStatus.PASSED:
            self.passed += 1
        elif step.status in (StepStatus.FAILED, StepStatus.TIMEOUT):
            self.failed += 1

    @property
    def all_passed(self) -> bool:
        return self.total > 0 and self.failed == 0 and self.status == FlowStatus.PASSED

    def to_dict(self) -> dict:
        return {
            "flow_id": self.flow_id,
            "flow_name": self.flow_name,
            "status": self.status.value,
            "total": self.total,
            "passed": self.passed,
            "failed": self.failed,
            "duration": self.duration,
            "created_at": self.created_at,
            "error": self.error,
            "steps": [s.to_dict() for s in self.steps],
        }


@dataclass
class FlowStep:
    id: str
    action: str
    params: dict = field(default_factory=dict)
    timeout: float = 30.0
    description: str = ""
    on_fail: str = "abort"


@dataclass
class FlowDef:
    name: str
    description: str = ""
    timeout: float = 120.0
    steps: List[FlowStep] = field(default_factory=list)


def create_flow_result(flow_name: str) -> FlowResult:
    return FlowResult(
        flow_id=str(uuid.uuid4()),
        flow_name=flow_name,
    )
