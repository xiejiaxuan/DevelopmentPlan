"""
执行器基类
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional, Dict, Any


@dataclass
class ExecutionResult:
    """执行结果"""
    success: bool
    message: str
    artifacts: Dict[str, Any] = None
    error: Optional[str] = None

    def __post_init__(self):
        if self.artifacts is None:
            self.artifacts = {}


class BaseExecutor(ABC):
    """执行器基类"""

    # 支持的 unit_type
    SUPPORTED_TYPES: list = []

    @abstractmethod
    def execute(self, subtask: dict) -> ExecutionResult:
        """
        执行 SubTask

        Args:
            subtask: SubTask 数据，包含:
                - objective: 目标描述
                - acceptance: 验收标准
                - unit_type: 执行单元类型
                - files: 相关文件

        Returns:
            ExecutionResult: 执行结果
        """
        pass

    def can_handle(self, unit_type: str) -> bool:
        """检查是否支持该类型"""
        return unit_type in self.SUPPORTED_TYPES
