"""Tests for planning-pipeline."""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT_ROOT / "skills" / "planning-pipeline" / "src"))
sys.path.insert(0, str(PROJECT_ROOT / "skills" / "task-plan" / "src"))
sys.path.insert(0, str(PROJECT_ROOT / "skills" / "task-manager" / "src"))
sys.path.insert(0, str(PROJECT_ROOT / "skills" / "task-plan" / "tests"))
sys.path.insert(0, str(PROJECT_ROOT / "tools"))

from pipeline import PlanningPipeline
from planner import Planner
from sample_agent_outputs import build_agent_outputs
from task_manager import TaskManager


@pytest.fixture
def tmp_db():
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as file_obj:
        db_path = file_obj.name
    yield db_path
    os.unlink(db_path)


@pytest.fixture
def plan_json(tmp_path):
    planner = Planner(project_path=str(tmp_path))
    cleanup, insights, synthesized = build_agent_outputs()
    plan = planner.create_scope_plan_from_agent_outputs(
        "Implement equipment reforging",
        title="Equipment Reforging",
        ticket="#31760",
        cleanup_output=cleanup,
        insights_output=insights,
        synthesized_output=synthesized,
    )
    paths = planner.save_scope_plan(plan, output_dir=str(tmp_path / "plan"))
    return paths["json_path"]


@pytest.fixture
def pipeline(tmp_path, tmp_db):
    planner = Planner(project_path=str(tmp_path), db_path=tmp_db)
    return PlanningPipeline(project_path=str(tmp_path), db_path=tmp_db, planner=planner)


@pytest.fixture
def test_plan_json(tmp_path):
    data = {
        "schema_version": "1.0",
        "unit_cases": [
            {
                "id": "UT-001",
                "priority": "P0",
                "target": "Variable lifecycle",
                "assertions": ["Stage variables are initialized before UI consumption"],
                "execution_skill": "test-lua",
                "suggested_command": "python -m src.cli run tests/unit",
            }
        ],
        "flow_cases": [
            {
                "id": "FT-001",
                "priority": "P0",
                "flow": "Main success flow",
                "assertions": ["The user can enter the target feature and complete the main flow"],
                "tool": "UnityMCP",
            }
        ],
        "coverage_map": [],
        "blockers": [],
        "quality_gate": {"passed": True, "failed_items": [], "blocking_failures": []},
    }
    path = tmp_path / "test-plan.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return str(path)


def test_compose_writes_delivery_plan(plan_json, test_plan_json, pipeline):
    delivery = pipeline.compose(plan_json, test_plan_json=test_plan_json)

    assert delivery["summary"]["subtask_count"] > 0
    assert delivery["quality_gate"]["passed"] is True
    assert delivery["bindings"]
    assert delivery["paths"]["json_path"].endswith("delivery-plan.json")
    assert Path(delivery["paths"]["json_path"]).parent == Path(plan_json).parent
    assert Path(delivery["paths"]["json_path"]).exists()
    assert Path(delivery["paths"]["markdown_path"]).exists()


def test_apply_writes_task_manager_with_delivery_context(plan_json, test_plan_json, tmp_db, pipeline):
    delivery = pipeline.compose(plan_json, test_plan_json=test_plan_json)

    result = pipeline.apply(delivery["paths"]["json_path"], project="ny-client")

    tm = TaskManager(db_path=tmp_db)
    task = tm.get_task(result["task_id"])
    assert task is not None
    assert task.context["delivery_plan_path"].endswith("delivery-plan.json")
    assert task.context["plan_state_path"].endswith("plan.json")
    assert task.context["test_plan_path"].endswith("test-plan.json")
    assert task.context["plan_doc_path"].endswith("plan.md")
    assert task.context["output_dir"]
    assert any(item["unit_type"] == "testing" for item in task.subtasks)


def test_apply_change_inserts_confirmed_change_before_delivery_test(plan_json, test_plan_json, tmp_db, pipeline):
    tm = TaskManager(db_path=tmp_db)
    task_id = tm.create_task("Existing development task", title="Existing development task")["task_id"]
    delivery_id = tm.get_task(task_id).subtasks[-1]["subtask_id"]

    delivery = pipeline.compose(plan_json, test_plan_json=test_plan_json)
    result = pipeline.apply_change(task_id, delivery["paths"]["json_path"])

    task = tm.get_task(task_id)
    assert result["success"] is True
    assert result["subtask_ids"]
    assert task.subtasks[-1]["subtask_id"] == delivery_id
    assert task.current_subtask_id == result["subtask_ids"][0]
