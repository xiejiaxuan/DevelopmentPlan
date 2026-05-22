"""task-manager tests."""

from __future__ import annotations

import os
import json
import subprocess
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", ".."))

from task_manager import TaskManager


@pytest.fixture
def tmp_db():
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as file:
        db_path = file.name
    yield db_path
    os.unlink(db_path)


@pytest.fixture
def tm(tmp_db, monkeypatch, tmp_path):
    monkeypatch.setenv("NY_HARNESS_LOG_DIR", str(tmp_path / "logs"))
    return TaskManager(db_path=tmp_db)


def complete_default_requirement_review(tm, task_id):
    current = tm.get_current_subtask(task_id)
    assert current["unit_type"] == "requirement-review"
    tm.poll_pending_subtask(task_id, worker="agent-plan")
    tm.complete_subtask(current["subtask_id"])


class TestTaskCRUD:
    def test_create_task(self, tm):
        result = tm.create_task(
            "修复登录 bug",
            project="game-server",
            ticket="#37294",
            project_path="../target-project",
            tags=["login", "bug"],
            related_paths=["Assets/Game/Scripts/Login"],
        )
        assert "task_id" in result
        assert result["current_subtask_unit_type"] == "requirement-review"
        assert result["recommended_skill"] == "requirement-map"
        assert result["next_action"].startswith("Run requirement-map")

        task = tm.get_task(result["task_id"])
        assert task is not None
        assert task.objective == "修复登录 bug"
        assert task.project == "game-server"
        assert task.ticket == "#37294"
        assert task.project_path == "../target-project"
        assert task.tags == ["login", "bug"]
        assert task.status == "in_progress"
        assert task.phase == "planning"
        assert task.permissions["can_write_code"] is False
        assert task.permissions["can_write_docs"] is True
        assert len(task.subtasks) == 2
        default_subtask = task.subtasks[0]
        assert default_subtask["title"] == "需求评审"
        assert default_subtask["unit_type"] == "requirement-review"
        assert default_subtask["metadata"]["recommended_skill"] == "requirement-map"
        assert default_subtask["permissions"]["can_write_code"] is False
        assert default_subtask["permissions"]["can_write_tests"] is False
        assert default_subtask["permissions"]["can_write_docs"] is True
        assert default_subtask["permissions"]["can_auto_advance"] is False
        delivery_subtask = task.subtasks[-1]
        assert delivery_subtask["title"] == "交付测试"
        assert delivery_subtask["unit_type"] == "delivery-test"
        assert delivery_subtask["permissions"]["can_write_code"] is False
        assert delivery_subtask["permissions"]["can_auto_advance"] is False
        assert delivery_subtask["metadata"]["user_confirm_required"] is True
        assert task.current_subtask_id == default_subtask["subtask_id"]
        assert len(task.history) == 3

    def test_create_child_task_links_to_parent(self, tm):
        parent_id = tm.create_task("总单任务", title="总单")["task_id"]
        child_id = tm.create_task("子单任务", title="子单", parent_task_id=parent_id)["task_id"]

        parent = tm.get_task(parent_id)
        child = tm.get_task(child_id)
        assert child.parent_task_id == parent_id
        assert child_id in parent.child_task_ids

        links = tm.get_task_links(parent_id)
        assert links["success"] is True
        assert links["children"][0]["task_id"] == child_id
        assert links["children"][0]["title"] == "子单"

    def test_related_task_links_are_symmetric_and_searchable(self, tm):
        first_id = tm.create_task("结婚总单", title="结婚总单")["task_id"]
        second_id = tm.create_task("结婚编辑器", title="结婚编辑器")["task_id"]

        result = tm.link_task(first_id, second_id, relation="related", actor="tester")
        assert result["success"] is True

        first = tm.get_task(first_id)
        second = tm.get_task(second_id)
        assert second_id in first.related_task_ids
        assert first_id in second.related_task_ids
        assert first_id in {task["task_id"] for task in tm.search_tasks(second_id)}

        removed = tm.unlink_task(first_id, second_id, relation="related", actor="tester")
        assert removed["success"] is True
        assert second_id not in tm.get_task(first_id).related_task_ids
        assert first_id not in tm.get_task(second_id).related_task_ids

    def test_create_task_rejects_missing_parent(self, tm):
        with pytest.raises(ValueError, match="Parent task not found"):
            tm.create_task("子单任务", parent_task_id="missing")

    def test_get_task_not_found(self, tm):
        assert tm.get_task("non-existent-id") is None

    def test_search_tasks_full_text(self, tm):
        result = tm.create_task(
            "修复登录问题",
            project="client",
            ticket="#31593#31759",
            tags=["ui"],
            context={"scene": "UILoginView"},
        )
        tm.create_task("优化性能")

        assert len(tm.search_tasks("登录")) == 1
        assert len(tm.search_tasks("UILoginView")) == 1
        assert len(tm.search_tasks("#31759")) == 1
        assert tm.get_task(result["task_id"]).ticket == "#31759"
        assert tm.search_tasks("client")[0]["task_id"] == result["task_id"]

    def test_resolve_development_task_selects_high_confidence_existing_task(self, tm):
        task_id = tm.create_task(
            "修复登录问题",
            project="client",
            ticket="#31759",
            tags=["login"],
        )["task_id"]

        result = tm.resolve_development_task(
            "修复登录按钮无响应",
            project="client",
            ticket="#31759",
            tags=["login"],
        )

        assert result["success"] is True
        assert result["action"] == "selected"
        assert result["task_id"] == task_id
        assert result["confidence"] >= 0.7
        assert result["current_subtask"]["unit_type"] == "requirement-review"
        assert tm.get_task(task_id).history[-1]["type"] == "development_task_selected"

    def test_resolve_development_task_creates_when_no_related_task(self, tm):
        result = tm.resolve_development_task(
            "新增背包筛选功能",
            project="client",
            tags=["inventory"],
        )

        assert result["success"] is True
        assert result["action"] == "created"
        assert result["task_id"]
        task = tm.get_task(result["task_id"])
        assert task.objective == "新增背包筛选功能"
        assert task.project == "client"
        assert task.tags == ["inventory"]
        assert task.metadata["created_by"] == "resolve_development_task"

    def test_resolve_development_task_asks_when_multiple_high_confidence_candidates(self, tm):
        first_id = tm.create_task("修复登录问题", project="client", tags=["login"])["task_id"]
        second_id = tm.create_task("登录按钮修复", project="client", tags=["login"])["task_id"]

        result = tm.resolve_development_task(
            "登录修复",
            project="client",
            tags=["login"],
        )

        assert result["success"] is False
        assert result["action"] == "needs_user_selection"
        assert {item["task_id"] for item in result["candidates"]} == {first_id, second_id}

    def test_invalid_ticket_is_rejected(self, tm):
        with pytest.raises(ValueError):
            tm.create_task("测试任务", ticket="37294")

    def test_rejects_question_mark_corrupted_text(self, tm):
        with pytest.raises(ValueError, match="shell-encoding-corrupted"):
            tm.create_task("??????")

    def test_list_tasks(self, tm):
        task_id = tm.create_task("任务1")["task_id"]
        tm.create_task("任务2")
        tm.update_phase(task_id, "executing")

        assert len(tm.list_tasks()) == 2
        assert len(tm.list_tasks(phase="executing")) == 1

    def test_chinese_text_roundtrips_without_question_mark_replacement(self, tm, tmp_path):
        result = tm.create_task(
            "创建结婚系统需求评审",
            project="中文项目",
            title="结婚需求",
            context={"原始需求": "玩家达到亲密度条件后可以结婚"},
            tags=["结婚", "需求评审"],
        )

        task = tm.get_task(result["task_id"])
        serialized = json.dumps(task.to_dict(), ensure_ascii=False)
        assert task.objective == "创建结婚系统需求评审"
        assert task.project == "中文项目"
        assert task.title == "结婚需求"
        assert task.context["原始需求"] == "玩家达到亲密度条件后可以结婚"
        assert "?" not in serialized
        assert len(tm.search_tasks("结婚")) == 1

        log_dir = tmp_path / "logs" / "task-manager"
        log_content = "\n".join(path.read_text(encoding="utf-8") for path in log_dir.glob("*.log"))
        assert "结婚需求" in log_content
        assert "中文项目" in log_content
        assert "???" not in log_content

    def test_old_task_permissions_are_normalized_on_read(self, tm):
        task_id = tm.create_task("旧任务")["task_id"]
        raw = tm.db.get(task_id)
        raw["permissions"] = {"can_write_code": True}
        raw.pop("title", None)
        tm.db.update(task_id, raw)

        task = tm.get_task(task_id)
        assert task.permissions["can_write_code"] is True
        assert task.permissions["can_write_docs"] is True
        assert "allowed_operations" in task.permissions
        assert "code:write" in task.permissions["allowed_operations"]
        assert task.title == "旧任务"


class TestTaskEventsAndUpdates:
    def test_update_task_with_patch(self, tm):
        task_id = tm.create_task("测试任务")["task_id"]
        result = tm.update_task(
            task_id,
            {
                "title": "登录专项修复",
                "ticket": "#40001",
                "context": {"branch": "login-fix"},
                "metadata": {"source": "script"},
            },
            actor="script",
        )

        assert result["success"] is True
        task = tm.get_task(task_id)
        assert task.title == "登录专项修复"
        assert task.ticket == "#40001"
        assert task.context["branch"] == "login-fix"
        assert task.history[-1]["type"] == "task_updated"
        assert task.history[-1]["actor"] == "script"

    def test_invalid_ticket_patch_is_rejected(self, tm):
        task_id = tm.create_task("测试任务")["task_id"]
        result = tm.update_task(task_id, {"ticket": "40001"})
        assert result["success"] is False

    def test_update_task_rejects_corrupted_text(self, tm):
        task_id = tm.create_task("测试任务")["task_id"]
        result = tm.update_task(task_id, {"title": "??????"})
        assert result["success"] is False
        assert "shell-encoding-corrupted" in result["message"]

    def test_delete_task(self, tm):
        task_id = tm.create_task("待删除任务", title="删除接口验证")["task_id"]

        result = tm.delete_task(task_id, actor="tester")
        assert result["success"] is True
        assert tm.get_task(task_id) is None
        assert tm.search_tasks("删除接口验证") == []

        second = tm.delete_task(task_id, actor="tester")
        assert second["success"] is False

    def test_append_event(self, tm):
        task_id = tm.create_task("测试任务")["task_id"]
        result = tm.append_event(
            task_id,
            "checkpoint",
            "进入实现阶段",
            payload={"phase": "executing"},
            actor="agent",
        )

        assert result["success"] is True
        task = tm.get_task(task_id)
        assert len(task.history) == 4
        assert task.history[-1]["type"] == "checkpoint"
        assert task.history[-1]["payload"]["phase"] == "executing"

    def test_logs_are_written(self, tm, tmp_path):
        task_id = tm.create_task("测试任务")["task_id"]
        tm.update_task(task_id, {"title": "测试任务-已更新"})

        log_dir = tmp_path / "logs" / "task-manager"
        files = list(log_dir.glob("*.log"))
        assert len(files) == 1
        content = files[0].read_text(encoding="utf-8")
        assert "task_created" in content
        assert "task_updated" in content
        assert task_id in content


class TestTaskManagerCLI:
    def test_cli_preserves_chinese_output_and_deletes_task(self, tmp_db, tmp_path):
        cli_path = os.path.join(
            os.path.dirname(__file__),
            "..",
            "src",
            "cli.py",
        )
        env = os.environ.copy()
        env["NY_HARNESS_LOG_DIR"] = str(tmp_path / "logs")

        create = subprocess.run(
            [
                sys.executable,
                cli_path,
                "--db-path",
                tmp_db,
                "create",
                "创建结婚系统需求评审",
                "--title",
                "结婚需求",
                "--project",
                "中文项目",
            ],
            env=env,
            capture_output=True,
            check=True,
        )
        create_text = create.stdout.decode("utf-8")
        assert "结婚需求" not in create_text
        assert "创建结婚系统需求评审" in create_text
        assert "???" not in create_text

        task_id = json.loads(create_text)["task_id"]
        get = subprocess.run(
            [sys.executable, cli_path, "--db-path", tmp_db, "get", task_id],
            env=env,
            capture_output=True,
            check=True,
        )
        get_text = get.stdout.decode("utf-8")
        assert "结婚需求" in get_text
        assert "中文项目" in get_text
        assert "???" not in get_text

        delete = subprocess.run(
            [sys.executable, cli_path, "--db-path", tmp_db, "delete", task_id],
            env=env,
            capture_output=True,
            check=True,
        )
        assert json.loads(delete.stdout.decode("utf-8"))["success"] is True

        missing = subprocess.run(
            [sys.executable, cli_path, "--db-path", tmp_db, "get", task_id],
            env=env,
            capture_output=True,
            check=True,
        )
        assert json.loads(missing.stdout.decode("utf-8")) == {"error": "Task not found"}

    def test_cli_create_reads_objective_from_utf8_file(self, tmp_db, tmp_path):
        cli_path = os.path.join(
            os.path.dirname(__file__),
            "..",
            "src",
            "cli.py",
        )
        objective_file = tmp_path / "objective.txt"
        objective_file.write_text("创建结婚系统需求评审", encoding="utf-8")

        create = subprocess.run(
            [
                sys.executable,
                cli_path,
                "--db-path",
                tmp_db,
                "create",
                "--objective-file",
                str(objective_file),
                "--title",
                "结婚需求",
            ],
            capture_output=True,
            check=True,
        )

        create_text = create.stdout.decode("utf-8")
        assert "创建结婚系统需求评审" in create_text
        assert "???" not in create_text

    def test_cli_create_rejects_corrupted_text(self, tmp_db):
        cli_path = os.path.join(
            os.path.dirname(__file__),
            "..",
            "src",
            "cli.py",
        )

        create = subprocess.run(
            [
                sys.executable,
                cli_path,
                "--db-path",
                tmp_db,
                "create",
                "??????",
            ],
            capture_output=True,
        )

        assert create.returncode == 2
        payload = json.loads(create.stdout.decode("utf-8"))
        assert payload["success"] is False
        assert "shell-encoding-corrupted" in payload["message"]

    def test_cli_resolve_development_task_creates_task(self, tmp_db, tmp_path):
        cli_path = os.path.join(
            os.path.dirname(__file__),
            "..",
            "src",
            "cli.py",
        )
        objective_file = tmp_path / "objective.txt"
        objective_file.write_text("新增背包筛选功能", encoding="utf-8")

        resolved = subprocess.run(
            [
                sys.executable,
                cli_path,
                "--db-path",
                tmp_db,
                "resolve-development-task",
                "--objective-file",
                str(objective_file),
                "--project",
                "client",
                "--tags",
                '["inventory"]',
            ],
            capture_output=True,
            check=True,
        )

        payload = json.loads(resolved.stdout.decode("utf-8"))
        assert payload["success"] is True
        assert payload["action"] == "created"
        assert payload["task"]["objective"] == "新增背包筛选功能"
        assert payload["task"]["project"] == "client"
        assert payload["task"]["tags"] == ["inventory"]

    def test_cli_links_parent_and_child_tasks(self, tmp_db):
        cli_path = os.path.join(
            os.path.dirname(__file__),
            "..",
            "src",
            "cli.py",
        )

        parent = subprocess.run(
            [sys.executable, cli_path, "--db-path", tmp_db, "create", "parent", "--title", "Parent"],
            capture_output=True,
            check=True,
        )
        parent_id = json.loads(parent.stdout.decode("utf-8"))["task_id"]

        child = subprocess.run(
            [
                sys.executable,
                cli_path,
                "--db-path",
                tmp_db,
                "create",
                "child",
                "--title",
                "Child",
                "--parent-task-id",
                parent_id,
            ],
            capture_output=True,
            check=True,
        )
        child_id = json.loads(child.stdout.decode("utf-8"))["task_id"]

        links = subprocess.run(
            [sys.executable, cli_path, "--db-path", tmp_db, "links", parent_id],
            capture_output=True,
            check=True,
        )
        payload = json.loads(links.stdout.decode("utf-8"))
        assert payload["children"][0]["task_id"] == child_id
        assert payload["children"][0]["title"] == "Child"


    def test_cli_outline_exports_task_state(self, tmp_db):
        cli_path = os.path.join(
            os.path.dirname(__file__),
            "..",
            "src",
            "cli.py",
        )
        create = subprocess.run(
            [
                sys.executable,
                cli_path,
                "--db-path",
                tmp_db,
                "create",
                "Build marriage feature",
                "--title",
                "Marriage feature",
            ],
            capture_output=True,
            check=True,
        )
        task_id = json.loads(create.stdout.decode("utf-8"))["task_id"]

        outline = subprocess.run(
            [sys.executable, cli_path, "--db-path", tmp_db, "outline", task_id],
            capture_output=True,
            check=True,
        )

        payload = json.loads(outline.stdout.decode("utf-8"))
        assert payload["success"] is True
        assert payload["task_id"] == task_id
        assert payload["task_name"] == "Marriage feature"
        assert payload["completion"]["total_subtasks"] == 2
        assert payload["groups"][0]["subtasks"][0]["unit_type"] == "requirement-review"


class TestSubTask:
    def test_add_subtask_with_full_payload(self, tm):
        task_id = tm.create_task("测试任务")["task_id"]
        subtask_result = tm.add_subtask(
            task_id,
            objective="定位问题",
            acceptance="输出报告",
            unit_type="debug-rootcause",
            title="根因分析",
            files={"modify": ["Assets/Game/Scripts/Login/LoginController.cs"]},
            steps=[{"order": 1, "action": "read", "description": "read code"}],
            metadata={"source": "task-plan"},
            priority=10,
            permissions={"can_write_code": False, "can_write_docs": True},
        )

        assert subtask_result["success"] is True
        task = tm.get_task(task_id)
        subtask = task.subtasks[1]
        assert subtask["title"] == "根因分析"
        assert subtask["files"]["modify"] == ["Assets/Game/Scripts/Login/LoginController.cs"]
        assert subtask["steps"][0]["action"] == "read"
        assert subtask["metadata"]["source"] == "task-plan"
        assert subtask["priority"] == 10
        assert subtask["permissions"]["can_write_code"] is False
        assert subtask["permissions"]["can_write_docs"] is True
        assert task.subtasks[-1]["unit_type"] == "delivery-test"

    def test_task_tracks_current_subtask(self, tm):
        task_id = tm.create_task("测试任务")["task_id"]
        complete_default_requirement_review(tm, task_id)
        first_id = tm.add_subtask(task_id, "开发", unit_type="code-develop")["subtask_id"]
        second_id = tm.add_subtask(task_id, "检视", unit_type="code-review")["subtask_id"]

        task = tm.get_task(task_id)
        assert task.current_subtask_id == first_id
        assert tm.get_current_subtask(task_id)["subtask_id"] == first_id

        tm.poll_pending_subtask(task_id, worker="agent-1")
        tm.complete_subtask(first_id)

        task = tm.get_task(task_id)
        assert task.current_subtask_id == second_id
        assert tm.get_current_subtask(task_id)["subtask_id"] == second_id

    def test_poll_pending_subtask_claims_high_priority(self, tm):
        task_id = tm.create_task("测试任务")["task_id"]
        tm.add_subtask(task_id, "低优先级", priority=1)
        tm.add_subtask(task_id, "高优先级", priority=10)

        subtask = tm.poll_pending_subtask(task_id, worker="agent-1")
        assert subtask is not None
        assert subtask["unit_type"] == "requirement-review"
        assert subtask["status"] == "in_progress"
        assert subtask["worker"] == "agent-1"

        tm.complete_subtask(subtask["subtask_id"])
        subtask = tm.poll_pending_subtask(task_id, worker="agent-1")
        assert subtask["objective"] == "高优先级"

    def test_complete_subtask(self, tm):
        task_id = tm.create_task("测试任务")["task_id"]
        complete_default_requirement_review(tm, task_id)
        subtask_id = tm.add_subtask(task_id, "子任务")["subtask_id"]

        tm.poll_pending_subtask(task_id)
        result = tm.complete_subtask(subtask_id, artifacts={"report": "done"})
        assert result["success"] is True

        task = tm.get_task(task_id)
        subtask = task.get_subtask(subtask_id)
        assert subtask["status"] == "done"
        assert subtask["artifacts"]["report"] == "done"
        assert subtask["completed_at"] is not None

    def test_patch_subtask(self, tm):
        task_id = tm.create_task("测试任务")["task_id"]
        complete_default_requirement_review(tm, task_id)
        subtask_id = tm.add_subtask(task_id, "子任务")["subtask_id"]

        result = tm.patch_subtask(subtask_id, {"metadata": {"retry": 1}, "priority": 5})
        assert result["success"] is True

        task = tm.get_task(task_id)
        subtask = task.get_subtask(subtask_id)
        assert subtask["metadata"]["retry"] == 1
        assert subtask["priority"] == 5

    def test_create_group_and_group_entry_order(self, tm):
        task_id = tm.create_task("测试任务")["task_id"]
        complete_default_requirement_review(tm, task_id)

        group = tm.create_subtask_group(
            task_id,
            "block-001",
            "入口与状态",
            order=10,
            source_artifact="output/requirement-map/demo/blocks/block-001.json",
        )
        assert group["success"] is True

        detail_id = tm.add_subtask(
            task_id,
            "详细分析入口与状态",
            unit_type="requirement-detail",
            title="详细分析：入口与状态",
            group_id="block-001",
            group_title="入口与状态",
            group_order=10,
            order=0,
            is_group_entry=True,
            metadata={"recommended_skill": "requirement-map", "block_id": "block-001"},
        )["subtask_id"]
        develop_id = tm.add_subtask(
            task_id,
            "实现入口与状态",
            unit_type="code-develop",
            group_id="block-001",
            group_order=10,
            order=10,
        )["subtask_id"]

        task = tm.get_task(task_id)
        assert task.subtask_groups[0]["group_id"] == "block-001"
        assert task.get_subtask(detail_id)["is_group_entry"] is True
        assert [item["subtask_id"] for item in task.subtasks[1:3]] == [detail_id, develop_id]

    def test_delete_current_subtask_softly_advances(self, tm):
        task_id = tm.create_task("测试任务")["task_id"]
        complete_default_requirement_review(tm, task_id)
        first_id = tm.add_subtask(task_id, "第一个", unit_type="code-develop")["subtask_id"]
        second_id = tm.add_subtask(task_id, "第二个", unit_type="code-develop")["subtask_id"]

        assert tm.get_current_subtask(task_id)["subtask_id"] == first_id
        result = tm.delete_subtask(first_id, reason="scope changed")
        assert result["success"] is True

        task = tm.get_task(task_id)
        deleted = task.get_subtask(first_id)
        assert deleted["status"] == "cancelled"
        assert deleted["metadata"]["deleted"] is True
        assert task.current_subtask_id == second_id

    def test_batch_insert_subtasks_preserves_group_fields(self, tm):
        task_id = tm.create_task("测试任务")["task_id"]
        complete_default_requirement_review(tm, task_id)

        result = tm.insert_subtasks_batch(
            task_id,
            [
                {
                    "title": "详细分析：A",
                    "objective": "详细分析 A",
                    "unit_type": "requirement-detail",
                    "group_id": "block-a",
                    "group_order": 20,
                    "order": 0,
                    "is_group_entry": True,
                },
                {
                    "title": "实现：A",
                    "objective": "实现 A",
                    "unit_type": "code-develop",
                    "group_id": "block-a",
                    "group_order": 20,
                    "order": 10,
                },
            ],
        )
        assert result["success"] is True

        task = tm.get_task(task_id)
        inserted = [task.get_subtask(item) for item in result["subtask_ids"]]
        assert inserted[0]["group_id"] == "block-a"
        assert inserted[0]["is_group_entry"] is True
        assert inserted[1]["order"] == 10


    def test_task_outline_exports_grouped_subtasks_and_status(self, tm):
        task_id = tm.create_task("Build marriage feature", title="Marriage feature")["task_id"]
        complete_default_requirement_review(tm, task_id)
        tm.create_subtask_group(
            task_id,
            "block-001",
            "Entry and state",
            order=10,
            metadata={"responsibility": "Entry UI and marriage state flow"},
            source_artifact="output/requirement-map/demo/blocks/block-001.json",
        )
        detail_id = tm.add_subtask(
            task_id,
            "Analyze entry and state flow",
            unit_type="requirement-detail",
            title="Detail analysis: entry and state",
            group_id="block-001",
            group_title="Entry and state",
            group_order=10,
            order=0,
            is_group_entry=True,
        )["subtask_id"]
        tm.add_subtask(
            task_id,
            "Implement entry and state flow",
            acceptance="Entry UI reflects the marriage state.",
            unit_type="code-develop",
            title="Develop entry and state",
            group_id="block-001",
            group_title="Entry and state",
            group_order=10,
            order=10,
            requirement_slice={"summary": "Entry UI, status display, and state transition handling"},
        )
        tm.poll_pending_subtask(task_id, worker="agent-detail")

        outline = tm.get_task_outline(task_id)

        assert outline["success"] is True
        assert outline["task_name"] == "Marriage feature"
        assert outline["completion"]["total_subtasks"] == 4
        assert outline["current_subtask_id"] == detail_id
        group = next(item for item in outline["groups"] if item["group_id"] == "block-001")
        assert group["group_no"] == "G01"
        assert group["group_title"] == "Entry and state"
        assert group["requirement_content"] == "Entry UI and marriage state flow"
        assert group["source_artifact"] == "output/requirement-map/demo/blocks/block-001.json"
        assert group["completion"]["total"] == 2
        assert group["completion"]["in_progress"] == 1
        assert group["subtasks"][0]["subtask_id"] == detail_id
        assert group["subtasks"][0]["is_current"] is True
        assert group["subtasks"][1]["requirement_content"] == "Entry UI, status display, and state transition handling"
        assert group["subtasks"][1]["status"] == "pending"


class TestPhaseAndPermissions:
    def test_phase_transition_updates_permissions(self, tm):
        task_id = tm.create_task("测试任务")["task_id"]
        complete_default_requirement_review(tm, task_id)

        tm.update_phase(task_id, "executing")
        task = tm.get_task(task_id)
        assert task.phase == "executing"
        assert task.permissions["can_write_code"] is True
        assert task.permissions["can_write_docs"] is True
        assert tm.can_perform(task_id, "code:write") is True

        tm.update_phase(task_id, "reviewing")
        task = tm.get_task(task_id)
        assert task.phase == "reviewing"
        assert task.permissions["can_write_code"] is False
        assert task.permissions["can_write_docs"] is True
        assert tm.can_perform(task_id, "code:write") is False
        assert tm.can_perform(task_id, "docs:write") is True

    def test_current_subtask_permissions_override_task_permissions(self, tm):
        task_id = tm.create_task("测试任务")["task_id"]
        complete_default_requirement_review(tm, task_id)
        tm.update_phase(task_id, "executing")
        tm.add_subtask(task_id, "开发", unit_type="code-develop")
        tm.add_subtask(task_id, "检视", unit_type="code-review")

        current = tm.get_current_subtask(task_id)
        assert current["unit_type"] == "code-develop"
        assert tm.can_perform(task_id, "code:write") is True

        tm.poll_pending_subtask(task_id)
        tm.complete_subtask(current["subtask_id"])
        current = tm.get_current_subtask(task_id)
        assert current["unit_type"] == "code-review"
        assert current["permissions"]["can_write_code"] is False
        assert tm.can_perform(task_id, "code:write") is False

    def test_subtasks_are_inserted_before_delivery_test(self, tm):
        task_id = tm.create_task("测试任务")["task_id"]
        complete_default_requirement_review(tm, task_id)

        first_id = tm.add_subtask(task_id, "开发", unit_type="code-develop")["subtask_id"]
        second_id = tm.add_subtask(task_id, "检视", unit_type="code-review")["subtask_id"]

        task = tm.get_task(task_id)
        assert [item["subtask_id"] for item in task.subtasks] == [
            task.subtasks[0]["subtask_id"],
            first_id,
            second_id,
            task.subtasks[-1]["subtask_id"],
        ]
        assert task.subtasks[-1]["unit_type"] == "delivery-test"

    def test_delivery_test_bugfix_enters_inserted_subtask(self, tm):
        task_id = tm.create_task("测试任务")["task_id"]
        complete_default_requirement_review(tm, task_id)
        develop_id = tm.add_subtask(task_id, "开发", unit_type="code-develop")["subtask_id"]

        tm.poll_pending_subtask(task_id, worker="agent")
        tm.complete_subtask(develop_id)
        delivery = tm.get_current_subtask(task_id)
        assert delivery["unit_type"] == "delivery-test"

        bugfix_id = tm.add_subtask(
            task_id,
            "修复交付测试发现的问题",
            unit_type="code-develop",
            title="修复交付测试问题",
        )["subtask_id"]

        task = tm.get_task(task_id)
        assert task.current_subtask_id == bugfix_id
        assert task.subtasks[-2]["subtask_id"] == bugfix_id
        assert task.subtasks[-1]["unit_type"] == "delivery-test"

    def test_update_permissions(self, tm):
        task_id = tm.create_task("测试任务")["task_id"]
        complete_default_requirement_review(tm, task_id)
        result = tm.update_permissions(
            task_id,
            can_write_code=True,
            can_modify_config=True,
            allowed_operations=["read", "search", "code:write", "config:write"],
        )

        assert result["success"] is True
        task = tm.get_task(task_id)
        assert task.permissions["can_write_code"] is True
        assert task.permissions["can_modify_config"] is True
        assert tm.can_perform(task_id, "config:write") is True

    def test_can_write_code(self, tm):
        task_id = tm.create_task("测试任务")["task_id"]
        assert tm.can_write_code(task_id) is False
        complete_default_requirement_review(tm, task_id)
        tm.update_phase(task_id, "executing")
        assert tm.can_write_code(task_id) is True

    def test_migrate_permissions(self, tm):
        task_id = tm.create_task("测试任务")["task_id"]
        raw = tm.db.get(task_id)
        raw["permissions"] = {"can_write_code": False}
        tm.db.update(task_id, raw)

        result = tm.migrate_permissions()
        assert result["success"] is True
        assert result["migrated"] >= 1

        task = tm.get_task(task_id)
        assert "can_write_docs" in task.permissions


class TestCloseTask:
    def test_close_task(self, tm):
        task_id = tm.create_task("测试任务")["task_id"]
        tm.add_subtask(task_id, "子任务1")
        tm.add_subtask(task_id, "子任务2")

        subtask = tm.poll_pending_subtask(task_id)
        if subtask:
            tm.complete_subtask(subtask["subtask_id"])

        subtask = tm.poll_pending_subtask(task_id)
        if subtask:
            tm.complete_subtask(subtask["subtask_id"])

        close_result = tm.close_task(task_id, actor="script")
        assert close_result["success"] is True
        assert close_result["summary"]["done"] == 2

        task = tm.get_task(task_id)
        assert task.status == "done"
        assert task.phase == "completed"
        assert task.history[-1]["type"] == "task_closed"
