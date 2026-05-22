"""
代码审查执行器
"""
from typing import Dict, List
from .base import BaseExecutor, ExecutionResult


class ReviewExecutor(BaseExecutor):
    """代码审查"""

    SUPPORTED_TYPES = ["code-review"]

    def execute(self, subtask: dict) -> ExecutionResult:
        objective = subtask.get("objective", "")
        files = subtask.get("files", {})

        files_to_review = files.get("modify", []) or files.get("create", [])

        try:
            # 1. 阅读代码
            # 2. 检查规范
            # 3. 检查逻辑
            # 4. 提出建议
            # 5. 输出报告

            report = self._review(objective, files_to_review)

            return ExecutionResult(
                success=True,
                message="代码审查完成",
                artifacts={
                    "report": report,
                    "issues": report.get("issues", []),
                    "suggestions": report.get("suggestions", []),
                }
            )

        except Exception as e:
            return ExecutionResult(
                success=False,
                message="代码审查失败",
                error=str(e)
            )

    def _review(self, objective: str, files: List[str]) -> Dict:
        """
        执行代码审查

        返回审查报告：
        {
            "issues": [...],
            "suggestions": [...],
            "approved": bool,
        }
        """
        # TODO: 集成代码审查工具
        return {
            "issues": [],
            "suggestions": [],
            "approved": True,
            "note": f"需要审查: {objective}",
        }
