"""Planner and task-manager integration tests."""

from __future__ import annotations

import os
import sys
import tempfile

import pytest

current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(os.path.dirname(os.path.dirname(current_dir)))

sys.path.insert(0, os.path.join(project_root, "skills", "task-plan", "src"))
sys.path.insert(0, os.path.join(project_root, "tools"))
sys.path.insert(0, os.path.join(project_root, "skills", "task-manager", "src"))

from planner import Planner
from sample_agent_outputs import build_agent_outputs
from task_manager import TaskManager


@pytest.fixture
def tmp_db():
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as file:
        db_path = file.name
    yield db_path
    os.unlink(db_path)


@pytest.fixture
def planner(tmp_db):
    return Planner(db_path=tmp_db)


@pytest.fixture
def tm(tmp_db):
    return TaskManager(db_path=tmp_db)


class TestPlanTaskIntegration:
    def test_scope_plan_stops_before_subtasks(self, planner):
        cleanup, insights, synthesized = build_agent_outputs()
        plan = planner.create_scope_plan_from_agent_outputs(
            "Implement equipment reforging",
            title="Equipment Reforging",
            cleanup_output=cleanup,
            insights_output=insights,
            synthesized_output=synthesized,
        )
        assert plan.stage == "scope_planned"
        assert plan.confirmed is False
        assert len(plan.subtasks) == 0

    def test_confirm_and_apply_writes_ir_and_blocks_to_task_context(self, planner, tm):
        cleanup, insights, synthesized = build_agent_outputs()
        plan = planner.create_scope_plan_from_agent_outputs(
            "Implement equipment reforging",
            title="Equipment Reforging",
            ticket="#31760",
            source_type="redmine",
            unknowns=["Whether to add an independent UI"],
            cleanup_output=cleanup,
            insights_output=insights,
            synthesized_output=synthesized,
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            result = planner.save_scope_plan(plan, output_dir=temp_dir)
            confirmed_plan, saved_paths = planner.confirm_scope_plan(result["json_path"], save=True)
            apply_result = planner.apply_plan(saved_paths["json_path"], project="ny-client")
            task = tm.get_task(apply_result["task_id"])

        assert confirmed_plan.confirmed is True
        assert task.context["requirement_input"]["ticket"] == "#31760"
        assert task.context["requirement_ir_path"].endswith("requirement.ir.json")
        assert task.context["block_paths"]
        assert task.context["plan_html_path"].endswith("plan.html")
        assert task.context["plan_index_path"].endswith("plan.index.json")
        assert task.context["output_dir"]
        first_subtask = next(item for item in task.subtasks if item["unit_type"] != "requirement-review")
        assert first_subtask["requirement_refs"]
        assert first_subtask["requirement_refs"][0].startswith("block:")

    def test_apply_requires_confirmation(self, planner):
        cleanup, insights, synthesized = build_agent_outputs()
        plan = planner.create_scope_plan_from_agent_outputs(
            "Add feature",
            cleanup_output=cleanup,
            insights_output=insights,
            synthesized_output=synthesized,
        )
        paths = planner.save_scope_plan(plan)
        with pytest.raises(ValueError):
            planner.apply_plan(paths["json_path"])
