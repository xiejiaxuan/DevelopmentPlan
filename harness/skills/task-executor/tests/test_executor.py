"""Tests for the task-executor loop."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest


CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(CURRENT_DIR)))

sys.path.insert(0, os.path.join(PROJECT_ROOT, "skills", "task-executor", "src"))
sys.path.insert(0, os.path.join(PROJECT_ROOT, "tools"))
sys.path.insert(0, os.path.join(PROJECT_ROOT, "skills", "task-manager", "src"))

from executor import TaskExecutionRequest, TaskExecutor


SUBAGENT_AUTH = {"subagent_authorized": True}


class StaticDeveloperAgent:
    def __init__(self):
        self.calls = 0
        self.models = []

    def run(self, payload):
        self.calls += 1
        self.models.append(payload.get("model"))
        return {
            "success": True,
            "summary": f"developer cycle {payload['cycle']}",
            "artifacts": {"attempt": self.calls, "feedback_seen": list(payload["feedback_history"])},
        }


class SequentialCheckerAgent:
    def __init__(self, outcomes):
        self._outcomes = list(outcomes)
        self.calls = 0
        self.models = []

    def run(self, payload):
        self.calls += 1
        self.models.append(payload.get("model"))
        outcome = dict(self._outcomes[self.calls - 1])
        outcome.setdefault("summary", f"checker cycle {payload['cycle']}")
        outcome.setdefault("artifacts", {"cycle": payload["cycle"]})
        return outcome


class SlowDeveloperAgent:
    def run(self, payload):
        time.sleep(0.02)
        return {
            "success": True,
            "summary": "slow developer",
            "artifacts": {"cycle": payload["cycle"]},
        }


class PassingCheckerAgent:
    def __init__(self):
        self.models = []

    def run(self, payload):
        self.models.append(payload.get("model"))
        test_results = [
            {"name": case["name"], "passed": True}
            for case in payload["test_cases"]
        ]
        return {
            "success": True,
            "review_passed": True,
            "tests_passed": True,
            "summary": "all checks passed",
            "test_results": test_results,
            "artifacts": {"review": "ok"},
        }


class FailingCheckerAgent:
    def __init__(self):
        self.models = []

    def run(self, payload):
        self.models.append(payload.get("model"))
        return {
            "success": False,
            "review_passed": False,
            "tests_passed": False,
            "summary": "tests failed",
            "feedback": [f"fix cycle {payload['cycle']}"],
            "test_results": [
                {"name": case["name"], "passed": False}
                for case in payload["test_cases"]
            ],
        }


class TestTaskExecutorDirectExecution:
    def test_list_executors_contains_supported_unit_types(self):
        executor = TaskExecutor()
        executors = executor.list_executors()

        assert "task-execution-loop" in executors
        assert "code-develop" in executors
        assert "code-review" in executors
        assert "testing" in executors

    def test_get_executor_returns_self_for_supported_unit_type(self):
        executor = TaskExecutor()

        assert executor.get_executor("code-develop") is executor
        assert executor.get_executor("non-existent") is None

    def test_execute_requires_explicit_subagent_authorization(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        executor = TaskExecutor(
            developer_agent=StaticDeveloperAgent(),
            checker_agent=PassingCheckerAgent(),
        )

        result = executor.execute({"requirement": "实现登录功能"})

        assert result.success is False
        assert result.error == "subagent_authorization_required"
        assert result.artifacts["subagent_mode"] == "authorization_required"
        assert "是否授权" in result.artifacts["required_user_prompt"]

    def test_execute_accepts_project_agents_md_subagent_authorization(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "AGENTS.md").write_text(
            "# Project Rules\n\n"
            "task-executor 已通过 sub-agent 申请，必须使用 developer/checker sub-agent。\n",
            encoding="utf-8",
        )
        executor = TaskExecutor(
            developer_agent=StaticDeveloperAgent(),
            checker_agent=PassingCheckerAgent(),
        )

        result = executor.execute({"requirement": "实现登录功能"})

        assert result.success is True
        assert result.artifacts["subagent_mode"] == "used"
        assert result.artifacts["developer_agent"] == "real"
        assert result.artifacts["checker_agent"] == "real"

    def test_execute_finds_agents_md_from_payload_project_root(self, tmp_path, monkeypatch):
        project_root = tmp_path / "project"
        project_root.mkdir()
        (project_root / "AGENTS.md").write_text(
            "# Project Rules\n\n"
            "task-executor sub-agent approved and mandatory.\n",
            encoding="utf-8",
        )
        outside_project = tmp_path / "outside"
        outside_project.mkdir()
        monkeypatch.chdir(outside_project)
        executor = TaskExecutor(
            developer_agent=StaticDeveloperAgent(),
            checker_agent=PassingCheckerAgent(),
        )

        result = executor.execute(
            {
                "requirement": "实现登录功能",
                "context": {"project_root": str(project_root)},
            }
        )

        assert result.success is True
        assert result.artifacts["subagent_mode"] == "used"

    def test_execute_rejects_inline_fallback_even_when_authorized(self):
        executor = TaskExecutor(
            developer_agent=StaticDeveloperAgent(),
            checker_agent=PassingCheckerAgent(),
        )

        result = executor.execute(
            {
                "requirement": "实现登录功能",
                "dispatch_mode": "inline",
                "inline_fallback_authorized": True,
                **SUBAGENT_AUTH,
            }
        )

        assert result.success is False
        assert result.error == "inline_fallback_disallowed"
        assert result.artifacts["subagent_mode"] == "inline_fallback_disallowed"

    def test_execute_refuses_placeholder_agents_even_when_authorized(self):
        executor = TaskExecutor()

        result = executor.execute(
            {
                "requirement": "实现登录功能",
                **SUBAGENT_AUTH,
            }
        )

        assert result.success is False
        assert result.error == "subagent_adapter_missing"
        assert result.artifacts["subagent_mode"] == "adapter_missing"
        assert "developer_agent" in result.artifacts["missing_adapters"]
        assert "checker_agent" in result.artifacts["missing_adapters"]

    def test_execute_direct_request_succeeds_after_checker_feedback_loop(self):
        developer = StaticDeveloperAgent()
        checker = SequentialCheckerAgent(
            [
                {
                    "success": False,
                    "review_passed": False,
                    "tests_passed": False,
                    "summary": "first review failed",
                    "feedback": ["address review comments"],
                    "test_results": [{"name": "pytest", "passed": False}],
                },
                {
                    "success": True,
                    "review_passed": True,
                    "tests_passed": True,
                    "summary": "review and tests passed",
                    "feedback": [],
                    "test_results": [{"name": "pytest", "passed": True}],
                },
            ]
        )
        executor = TaskExecutor(developer_agent=developer, checker_agent=checker)

        result = executor.execute(
            {
                "requirement": "实现登录功能",
                "test_cases": [{"name": "pytest", "command": "pytest tests/test_login.py -q"}],
                "max_cycles": 3,
                "timeout_seconds": 30,
                "developer_model": "gpt-dev",
                "checker_model": "gpt-check",
                **SUBAGENT_AUTH,
            }
        )

        assert result.success is True
        assert developer.calls == 2
        assert checker.calls == 2
        assert developer.models == ["gpt-dev", "gpt-dev"]
        assert checker.models == ["gpt-check", "gpt-check"]
        assert result.artifacts["completed_cycle"] == 2
        assert result.artifacts["attempts"][0]["checker"]["review_passed"] is False
        assert result.artifacts["attempts"][1]["checker"]["tests_passed"] is True

    def test_execute_direct_request_stops_at_max_cycles(self):
        executor = TaskExecutor(
            developer_agent=StaticDeveloperAgent(),
            checker_agent=FailingCheckerAgent(),
        )

        result = executor.execute(
            {
                "requirement": "实现登录功能",
                "test_cases": ["pytest tests/test_login.py -q"],
                "max_cycles": 2,
                "timeout_seconds": 30,
                **SUBAGENT_AUTH,
            }
        )

        assert result.success is False
        assert result.error == "max_cycles_exceeded"
        assert len(result.artifacts["attempts"]) == 2

    def test_execute_direct_request_can_timeout(self):
        executor = TaskExecutor(
            developer_agent=SlowDeveloperAgent(),
            checker_agent=PassingCheckerAgent(),
        )

        result = executor.execute(
            {
                "requirement": "实现登录功能",
                "test_cases": [{"name": "pytest"}],
                "max_cycles": 2,
                "timeout_seconds": 0,
                **SUBAGENT_AUTH,
            }
        )

        assert result.success is False
        assert result.error == "timeout"

    def test_execute_rejects_unsupported_unit_type(self):
        executor = TaskExecutor(
            developer_agent=StaticDeveloperAgent(),
            checker_agent=PassingCheckerAgent(),
        )

        result = executor.execute(
            {
                "requirement": "实现登录功能",
                "unit_type": "debug-rootcause",
                **SUBAGENT_AUTH,
            }
        )

        assert result.success is False
        assert "Unsupported unit_type" in result.error

    def test_execute_accepts_task_execution_request(self):
        developer = StaticDeveloperAgent()
        checker = PassingCheckerAgent()
        executor = TaskExecutor(developer_agent=developer, checker_agent=checker)

        request = TaskExecutionRequest(
            requirement="实现登录功能",
            test_cases=[{"name": "pytest"}],
            max_cycles=1,
            timeout_seconds=30,
            developer_model="gpt-5.4",
            checker_model="gpt-5.4-mini",
            subagent_authorized=True,
        )

        result = executor.execute(request)

        assert result.success is True
        assert developer.models == ["gpt-5.4"]
        assert checker.models == ["gpt-5.4-mini"]

    def test_execute_reads_models_from_task_manager_friendly_metadata(self):
        developer = StaticDeveloperAgent()
        checker = PassingCheckerAgent()
        executor = TaskExecutor(developer_agent=developer, checker_agent=checker)

        result = executor.execute(
            {
                "objective": "实现登录功能",
                "unit_type": "code-develop",
                "metadata": {
                    "test_cases": [{"name": "pytest"}],
                    "developer_model": "claude-sonnet",
                    "checker_model": "o3",
                    "subagent_authorized": True,
                },
            }
        )

        assert result.success is True
        assert developer.models == ["claude-sonnet"]
        assert checker.models == ["o3"]

    def test_execute_package_runs_all_work_items_then_one_checker_review(self):
        developer = StaticDeveloperAgent()
        checker = PassingCheckerAgent()
        progress_reports = []
        executor = TaskExecutor(developer_agent=developer, checker_agent=checker)
        executor.progress_callback = progress_reports.append

        result = executor.execute(
            {
                "requirement": "Build package",
                "work_package": "block-001",
                "execution_mode": "package-develop-then-review",
                "work_items": [
                    {
                        "subtask_id": "sub-1",
                        "title": "Entry capability",
                        "objective": "Implement entry capability",
                        "unit_type": "code-develop",
                    },
                    {
                        "subtask_id": "sub-2",
                        "title": "State capability",
                        "objective": "Implement state capability",
                        "unit_type": "code-develop",
                    },
                ],
                "test_cases": [{"name": "unit", "command": "pytest -q"}],
                "developer_model": "gpt-dev",
                "checker_model": "gpt-check",
                **SUBAGENT_AUTH,
            }
        )

        assert result.success is True
        assert developer.calls == 2
        assert checker.models == ["gpt-check"]
        assert developer.models == ["gpt-dev", "gpt-dev"]
        assert result.artifacts["execution_mode"] == "package-develop-then-review"
        assert result.artifacts["work_item_results"][0]["subtask_id"] == "sub-1"
        assert result.artifacts["work_item_results"][1]["status"] == "done"
        assert result.artifacts["checker_result"]["review_passed"] is True
        assert [item["work_item_result"]["subtask_id"] for item in progress_reports] == ["sub-1", "sub-2"]
        assert progress_reports[0]["event"] == "work_item_completed"
        assert progress_reports[1]["work_item_index"] == 2

    def test_execute_package_stops_when_progress_callback_fails(self):
        def failing_callback(_payload):
            raise RuntimeError("state write failed")

        executor = TaskExecutor(
            developer_agent=StaticDeveloperAgent(),
            checker_agent=PassingCheckerAgent(),
            progress_callback=failing_callback,
        )

        result = executor.execute(
            {
                "requirement": "Build package",
                "work_package": "block-001",
                "execution_mode": "package-develop-then-review",
                "work_items": [
                    {
                        "subtask_id": "sub-1",
                        "title": "Entry capability",
                        "objective": "Implement entry capability",
                        "unit_type": "code-develop",
                    },
                ],
                **SUBAGENT_AUTH,
            }
        )

        assert result.success is False
        assert result.error == "progress_callback_failed"
        assert result.artifacts["progress_report"]["work_item_result"]["subtask_id"] == "sub-1"

    def test_execute_package_requires_work_items(self):
        executor = TaskExecutor(
            developer_agent=StaticDeveloperAgent(),
            checker_agent=PassingCheckerAgent(),
        )

        result = executor.execute(
            {
                "requirement": "Build package",
                "execution_mode": "package-develop-then-review",
                "work_items": [],
                **SUBAGENT_AUTH,
            }
        )

        assert result.success is False
        assert result.error == "empty_work_items"

class TestTaskExecutorTaskManagerIntegration:
    @pytest.fixture
    def tmp_db(self):
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as file_obj:
            db_path = file_obj.name
        yield db_path
        os.unlink(db_path)

    @pytest.fixture
    def executor(self, tmp_db):
        return TaskExecutor(
            db_path=tmp_db,
            developer_agent=StaticDeveloperAgent(),
            checker_agent=PassingCheckerAgent(),
        )

    @pytest.fixture
    def tm(self, tmp_db):
        from task_manager import TaskManager

        return TaskManager(db_path=tmp_db)

    def complete_default_requirement_review(self, tm, task_id):
        current = tm.get_current_subtask(task_id)
        assert current["unit_type"] == "requirement-review"
        tm.poll_pending_subtask(task_id, worker="agent-plan")
        tm.complete_subtask(current["subtask_id"])

    def test_poll_returns_none_when_no_subtask_exists(self, executor):
        assert executor.poll() is None

    def test_complete_marks_failed_subtask_as_failed(self, executor, tm):
        task_id = tm.create_task("测试任务")["task_id"]
        self.complete_default_requirement_review(tm, task_id)
        subtask_id = tm.add_subtask(task_id, "开发", unit_type="code-develop")["subtask_id"]

        claimed = executor.poll(task_id)
        assert claimed["subtask_id"] == subtask_id
        assert claimed["status"] == "in_progress"

        complete_result = executor.complete(
            subtask_id,
            result={"status": "failed", "message": "review failed"},
            artifacts={"attempts": []},
        )

        task = tm.get_task(task_id)
        subtask = task.get_subtask(subtask_id)

        assert complete_result["status"] == "failed"
        assert subtask["status"] == "failed"
        assert subtask["error"] == "review failed"

    def test_execute_and_complete_only_consumes_requested_subtask(self, executor, tm):
        task_id = tm.create_task("测试任务")["task_id"]
        first_id = tm.add_subtask(task_id, "第一个任务", unit_type="code-develop")["subtask_id"]
        second_id = tm.add_subtask(
            task_id,
            "第二个任务",
            unit_type="code-develop",
            metadata={
                "test_cases": [{"name": "pytest", "command": "pytest -q"}],
                "max_cycles": 2,
                "timeout_seconds": 30,
                "subagent_authorized": True,
            },
        )["subtask_id"]

        result = executor.execute_and_complete(second_id)

        task = tm.get_task(task_id)
        first = task.get_subtask(first_id)
        second = task.get_subtask(second_id)

        assert result["success"] is True
        assert result["subtask_id"] == second_id
        assert first["status"] == "pending"
        assert second["status"] == "done"

    def test_execute_and_complete_uses_task_manager_friendly_metadata(self, executor, tm):
        task_id = tm.create_task("测试任务")["task_id"]
        subtask_id = tm.add_subtask(
            task_id,
            objective="实现装备重铸功能",
            acceptance="所有测试通过",
            unit_type="code-develop",
            metadata={
                "test_cases": [
                    {"name": "unit", "command": "pytest tests/test_reforge.py -q"},
                    {"name": "lint", "command": "ruff check ."},
                ],
                "max_cycles": 3,
                "timeout_seconds": 60,
                "developer_model": "gpt-dev",
                "checker_model": "gpt-check",
                "subagent_authorized": True,
            },
        )["subtask_id"]

        result = executor.execute_and_complete(subtask_id)

        task = tm.get_task(task_id)
        completed = task.get_subtask(subtask_id)

        assert result["success"] is True
        assert completed["status"] == "done"
        assert completed["artifacts"]["request"]["test_cases"][0]["name"] == "unit"
        assert completed["artifacts"]["request"]["developer_model"] == "gpt-dev"
        assert completed["artifacts"]["request"]["checker_model"] == "gpt-check"
        assert completed["artifacts"]["completed_cycle"] == 1


class TestImportCompatibility:
    def test_module_can_be_imported_directly_from_skill_src(self):
        src_path = Path(PROJECT_ROOT) / "skills" / "task-executor" / "src"

        code = "\n".join(
            [
                "import sys",
                f"sys.path.insert(0, r'{src_path}')",
                "import task_executor",
                "print(task_executor.TaskExecutor.__name__)",
            ]
        )

        completed = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            check=True,
        )
        result = completed.stdout.strip()

        assert result == "TaskExecutor"
