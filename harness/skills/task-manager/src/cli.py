"""Command line interface for task-manager."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

_CURRENT_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = _CURRENT_DIR.parents[2]
for candidate in (_PROJECT_ROOT, _CURRENT_DIR):
    path = str(candidate)
    if path not in sys.path:
        sys.path.insert(0, path)

from task_manager import TaskManager


def _parse_json(value: str | None):
    return json.loads(value) if value else None


def _read_json_file(path: str):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def _read_text_file(path: str) -> str:
    return Path(path).read_text(encoding="utf-8-sig").strip()


def _read_stdin_text() -> str:
    raw = sys.stdin.buffer.read()
    for encoding in ("utf-8-sig", "utf-16", "gb18030"):
        try:
            return raw.decode(encoding).strip()
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace").strip()


def _resolve_text_input(
    value: str | None,
    *,
    file_path: str | None = None,
    from_stdin: bool = False,
    field_name: str,
) -> str:
    sources = [source for source in (value is not None, file_path is not None, from_stdin) if source]
    if len(sources) > 1:
        raise SystemExit(f"{field_name} can only be provided by one of argument, file, or stdin.")
    if file_path is not None:
        return _read_text_file(file_path)
    if from_stdin:
        return _read_stdin_text()
    if value is None:
        raise SystemExit(f"Missing {field_name}. Provide it as an argument, --{field_name}-file, or --{field_name}-stdin.")
    return value


def _manager(args) -> TaskManager:
    return TaskManager(db_path=args.db_path)


def _configure_utf8_output() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="strict")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="strict")
    if os.name == "nt":
        try:
            import ctypes

            ctypes.windll.kernel32.SetConsoleOutputCP(65001)
            ctypes.windll.kernel32.SetConsoleCP(65001)
        except Exception:
            pass


def _print_json(payload) -> None:
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if hasattr(sys.stdout, "buffer"):
        sys.stdout.buffer.write(text.encode("utf-8"))
        sys.stdout.buffer.flush()
        return
    print(text, end="")


def cmd_create(args):
    objective = _resolve_text_input(
        args.objective,
        file_path=args.objective_file,
        from_stdin=args.objective_stdin,
        field_name="objective",
    )
    try:
        result = _manager(args).create_task(
            objective,
            args.project,
            title=args.title,
            ticket=args.ticket,
            project_path=args.project_path,
            tags=_parse_json(args.tags),
            related_paths=_parse_json(args.related_paths),
            parent_task_id=args.parent_task_id,
            related_task_ids=_parse_json(args.related_task_ids),
            context=_parse_json(args.context),
            metadata=_parse_json(args.metadata),
            permissions=_parse_json(args.permissions),
        )
    except ValueError as exc:
        _print_json({"success": False, "message": str(exc)})
        raise SystemExit(2)
    _print_json(result)


def cmd_get(args):
    payload = _manager(args).get_task_data(args.task_id) or {"error": "Task not found"}
    _print_json(payload)


def cmd_search(args):
    _print_json(_manager(args).search_tasks(args.query))


def cmd_resolve_development_task(args):
    objective = _resolve_text_input(
        args.objective,
        file_path=args.objective_file,
        from_stdin=args.objective_stdin,
        field_name="objective",
    )
    try:
        result = _manager(args).resolve_development_task(
            objective,
            project=args.project,
            ticket=args.ticket,
            project_path=args.project_path,
            tags=_parse_json(args.tags),
            context=_parse_json(args.context),
            metadata=_parse_json(args.metadata),
            actor=args.actor,
        )
    except ValueError as exc:
        _print_json({"success": False, "message": str(exc)})
        raise SystemExit(2)
    _print_json(result)


def cmd_list(args):
    _print_json(_manager(args).list_tasks(status=args.status, phase=args.phase))


def cmd_recent(args):
    tasks = _manager(args).list_tasks()
    _print_json(tasks[: args.limit])


def cmd_update_task(args):
    result = _manager(args).update_task(args.task_id, _parse_json(args.patch), actor=args.actor)
    _print_json(result)


def cmd_add_subtask(args):
    objective = _resolve_text_input(
        args.objective,
        file_path=args.objective_file,
        from_stdin=args.objective_stdin,
        field_name="objective",
    )
    result = _manager(args).add_subtask(
        args.task_id,
        objective,
        acceptance=args.acceptance,
        unit_type=args.unit_type,
        title=args.title,
        files=_parse_json(args.files),
        steps=_parse_json(args.steps),
        metadata=_parse_json(args.metadata),
        depends_on=_parse_json(args.depends_on),
        priority=args.priority,
        permissions=_parse_json(args.permissions),
        group_id=args.group_id,
        group_title=args.group_title,
        group_order=args.group_order,
        group_kind=args.group_kind,
        order=args.order,
        is_group_entry=args.is_group_entry,
        before_subtask_id=args.before,
        after_subtask_id=args.after,
        at_index=args.at_index,
    )
    _print_json(result)


def cmd_create_group(args):
    result = _manager(args).create_subtask_group(
        args.task_id,
        args.group_id,
        args.title,
        order=args.order,
        group_kind=args.group_kind,
        source_artifact=args.source_artifact,
        detail_artifact=args.detail_artifact,
        status=args.status,
        metadata=_parse_json(args.metadata),
        actor=args.actor,
    )
    _print_json(result)


def cmd_list_groups(args):
    _print_json(_manager(args).list_subtask_groups(args.task_id))


def cmd_set_group_status(args):
    _print_json(
        _manager(args).set_group_status(
            args.task_id,
            args.group_id,
            args.status,
            detail_artifact=args.detail_artifact,
            actor=args.actor,
        )
    )


def cmd_delete_subtask(args):
    _print_json(_manager(args).delete_subtask(args.subtask_id, reason=args.reason, hard=args.hard, actor=args.actor))


def cmd_move_subtask(args):
    _print_json(
        _manager(args).move_subtask(
            args.subtask_id,
            before_subtask_id=args.before,
            after_subtask_id=args.after,
            at_index=args.at_index,
            group_id=args.group_id,
            actor=args.actor,
        )
    )


def cmd_insert_subtasks_batch(args):
    items = _read_json_file(args.json_file)
    if isinstance(items, dict):
        items = items.get("subtasks", [])
    _print_json(_manager(args).insert_subtasks_batch(args.task_id, items, actor=args.actor))


def cmd_list_subtasks(args):
    _print_json(_manager(args).list_subtasks(args.task_id, status=args.status))


def cmd_get_current_subtask(args):
    current = _manager(args).get_current_subtask(args.task_id)
    _print_json(current or {"message": "No current subtask"})


def cmd_poll(args):
    subtask = _manager(args).poll_pending_subtask(args.task_id, worker=args.worker)
    _print_json(subtask or {"message": "No pending subtask"})


def cmd_update_subtask(args):
    result = _manager(args).update_subtask(
        args.subtask_id,
        args.status,
        artifacts=_parse_json(args.artifacts),
        error=args.error,
        worker=args.worker,
    )
    _print_json(result)


def cmd_patch_subtask(args):
    result = _manager(args).patch_subtask(args.subtask_id, _parse_json(args.patch))
    _print_json(result)


def cmd_complete(args):
    result = _manager(args).complete_subtask(args.subtask_id, artifacts=_parse_json(args.artifacts))
    _print_json(result)


def cmd_phase(args):
    result = _manager(args).update_phase(args.task_id, args.phase, actor=args.actor)
    _print_json(result)


def cmd_permissions(args):
    updates = _parse_json(args.patch) or {}
    for key in [
        "can_read",
        "can_search",
        "can_run_commands",
        "can_update_task",
        "can_write_code",
        "can_write_tests",
        "can_write_docs",
        "can_modify_config",
        "can_modify_assets",
        "can_submit_pr",
        "can_auto_advance",
        "allowed_operations",
    ]:
        value = getattr(args, key, None)
        if value is not None:
            if key == "allowed_operations":
                value = _parse_json(value)
            updates[key] = value
    _print_json(_manager(args).update_permissions(args.task_id, **updates))


def cmd_get_permissions(args):
    _print_json(_manager(args).get_permissions(args.task_id))


def cmd_can(args):
    payload = {
        "task_id": args.task_id,
        "operation": args.operation,
        "allowed": _manager(args).can_perform(args.task_id, args.operation),
    }
    _print_json(payload)


def cmd_event(args):
    result = _manager(args).append_event(
        args.task_id,
        args.event_type,
        args.message,
        payload=_parse_json(args.payload),
        actor=args.actor,
    )
    _print_json(result)


def cmd_close(args):
    _print_json(_manager(args).close_task(args.task_id, actor=args.actor))


def cmd_delete(args):
    _print_json(_manager(args).delete_task(args.task_id, actor=args.actor))


def cmd_link(args):
    _print_json(
        _manager(args).link_task(
            args.task_id,
            args.target_task_id,
            relation=args.relation,
            actor=args.actor,
        )
    )


def cmd_unlink(args):
    _print_json(
        _manager(args).unlink_task(
            args.task_id,
            args.target_task_id,
            relation=args.relation,
            actor=args.actor,
        )
    )


def cmd_links(args):
    _print_json(_manager(args).get_task_links(args.task_id))


def cmd_summary(args):
    summary = _manager(args).get_task_summary(args.task_id)
    _print_json(summary or {"error": "Task not found"})


def cmd_outline(args):
    outline = _manager(args).get_task_outline(args.task_id)
    _print_json(outline or {"error": "Task not found"})


def cmd_migrate_permissions(args):
    _print_json(_manager(args).migrate_permissions())


def main():
    _configure_utf8_output()
    parser = argparse.ArgumentParser(description="Task Manager CLI")
    parser.add_argument("--db-path", help="override task db path")
    sub = parser.add_subparsers(dest="command")

    p = sub.add_parser("create", help="创建任务")
    p.add_argument("objective", nargs="?", help="任务目标")
    p.add_argument("--objective-file", help="从 UTF-8 文件读取任务目标，避免 PowerShell 文本管道污染")
    p.add_argument("--objective-stdin", action="store_true", help="从 stdin 原始字节读取任务目标")
    p.add_argument("--project", "-p", help="项目名")
    p.add_argument("--title", help="任务标题")
    p.add_argument("--ticket", help="Redmine 单号，如 #37294 或 #31593#31759")
    p.add_argument("--project-path", help="项目路径")
    p.add_argument("--tags", help="JSON 数组")
    p.add_argument("--related-paths", help="JSON 数组")
    p.add_argument("--parent-task-id", help="父任务 ID")
    p.add_argument("--related-task-ids", help="JSON 数组，横向关联任务 ID")
    p.add_argument("--context", help="JSON 对象")
    p.add_argument("--metadata", help="JSON 对象")
    p.add_argument("--permissions", help="JSON 对象")

    p = sub.add_parser("get", help="获取任务")
    p.add_argument("task_id", help="任务 ID")

    p = sub.add_parser("search", help="搜索任务")
    p.add_argument("query", help="搜索关键字")

    p = sub.add_parser("resolve-development-task", help="开发/修复前解析或创建对话任务")
    p.add_argument("objective", nargs="?", help="开发或修复目标")
    p.add_argument("--objective-file", help="从 UTF-8 文件读取目标")
    p.add_argument("--objective-stdin", action="store_true", help="从 stdin 原始字节读取目标")
    p.add_argument("--project", "-p", help="项目名")
    p.add_argument("--ticket", help="Redmine 单号，如 #37294 或 #31593#31759")
    p.add_argument("--project-path", help="项目路径")
    p.add_argument("--tags", help="JSON 数组")
    p.add_argument("--context", help="JSON 对象")
    p.add_argument("--metadata", help="JSON 对象")
    p.add_argument("--actor", default="agent", help="操作人")

    p = sub.add_parser("list", help="列出任务")
    p.add_argument("--status", "-s", help="按状态过滤")
    p.add_argument("--phase", help="按阶段过滤")

    p = sub.add_parser("recent", help="列出最近任务")
    p.add_argument("--limit", type=int, default=10, help="返回数量")

    p = sub.add_parser("update-task", help="按 patch 更新任务")
    p.add_argument("task_id", help="任务 ID")
    p.add_argument("--patch", required=True, help="JSON patch")
    p.add_argument("--actor", default="system", help="操作人")

    p = sub.add_parser("add-subtask", help="添加子任务")
    p.add_argument("task_id", help="任务 ID")
    p.add_argument("objective", nargs="?", help="子任务目标")
    p.add_argument("--objective-file", help="从 UTF-8 文件读取子任务目标")
    p.add_argument("--objective-stdin", action="store_true", help="从 stdin 原始字节读取子任务目标")
    p.add_argument("--acceptance", "-a", help="验收标准")
    p.add_argument("--unit-type", "-u", help="执行单元类型")
    p.add_argument("--title", help="子任务标题")
    p.add_argument("--files", help="JSON 对象")
    p.add_argument("--steps", help="JSON 数组")
    p.add_argument("--metadata", help="JSON 对象")
    p.add_argument("--depends-on", help="JSON 数组")
    p.add_argument("--priority", type=int, help="优先级")
    p.add_argument("--permissions", help="JSON 对象")
    p.add_argument("--group-id", help="subTask 分组 ID")
    p.add_argument("--group-title", help="subTask 分组标题")
    p.add_argument("--group-order", type=int, help="分组排序")
    p.add_argument("--group-kind", help="分组类型")
    p.add_argument("--order", type=int, help="组内排序")
    p.add_argument("--is-group-entry", action="store_true", help="是否为分组入口任务")
    p.add_argument("--before", help="插入到指定 subTask 之前")
    p.add_argument("--after", help="插入到指定 subTask 之后")
    p.add_argument("--at-index", type=int, help="插入到指定索引")

    p = sub.add_parser("create-group", help="创建或更新 subTask 分组")
    p.add_argument("task_id", help="任务 ID")
    p.add_argument("--group-id", required=True, help="分组 ID")
    p.add_argument("--title", required=True, help="分组标题")
    p.add_argument("--order", type=int, default=0, help="分组排序")
    p.add_argument("--group-kind", default="requirement-block", help="分组类型")
    p.add_argument("--source-artifact", help="来源产物路径")
    p.add_argument("--detail-artifact", help="详细分析产物路径")
    p.add_argument("--status", default="pending_detail", help="分组状态")
    p.add_argument("--metadata", help="JSON 对象")
    p.add_argument("--actor", default="system", help="操作人")

    p = sub.add_parser("list-groups", help="列出 subTask 分组")
    p.add_argument("task_id", help="任务 ID")

    p = sub.add_parser("set-group-status", help="更新 subTask 分组状态")
    p.add_argument("task_id", help="任务 ID")
    p.add_argument("group_id", help="分组 ID")
    p.add_argument("status", help="分组状态")
    p.add_argument("--detail-artifact", help="详细分析产物路径")
    p.add_argument("--actor", default="system", help="操作人")

    p = sub.add_parser("delete-subtask", help="删除或软删除 subTask")
    p.add_argument("subtask_id", help="subTask ID")
    p.add_argument("--reason", help="删除原因")
    p.add_argument("--hard", action="store_true", help="物理删除")
    p.add_argument("--actor", default="system", help="操作人")

    p = sub.add_parser("move-subtask", help="移动 subTask")
    p.add_argument("subtask_id", help="subTask ID")
    p.add_argument("--before", help="移动到指定 subTask 之前")
    p.add_argument("--after", help="移动到指定 subTask 之后")
    p.add_argument("--at-index", type=int, help="移动到指定索引")
    p.add_argument("--group-id", help="同时更新分组 ID")
    p.add_argument("--actor", default="system", help="操作人")

    p = sub.add_parser("insert-subtasks-batch", help="从 JSON 文件批量插入 subTask")
    p.add_argument("task_id", help="任务 ID")
    p.add_argument("--json-file", required=True, help="包含 subTask 数组或 {subtasks: []} 的 UTF-8 JSON 文件")
    p.add_argument("--actor", default="system", help="操作人")

    p = sub.add_parser("list-subtasks", help="列出子任务")
    p.add_argument("task_id", help="任务 ID")
    p.add_argument("--status", help="按状态过滤")

    p = sub.add_parser("get-current-subtask", help="获取当前子任务")
    p.add_argument("task_id", help="任务 ID")

    p = sub.add_parser("poll", help="领取待执行子任务")
    p.add_argument("--task-id", "-t", help="任务 ID")
    p.add_argument("--worker", help="worker 标识")

    p = sub.add_parser("update-subtask", help="更新子任务状态")
    p.add_argument("subtask_id", help="子任务 ID")
    p.add_argument("--status", "-s", required=True, help="状态")
    p.add_argument("--artifacts", "-j", help="JSON 对象")
    p.add_argument("--error", "-e", help="错误信息")
    p.add_argument("--worker", help="worker 标识")

    p = sub.add_parser("patch-subtask", help="按 patch 更新子任务")
    p.add_argument("subtask_id", help="子任务 ID")
    p.add_argument("--patch", required=True, help="JSON patch")

    p = sub.add_parser("complete", help="完成子任务")
    p.add_argument("subtask_id", help="子任务 ID")
    p.add_argument("--artifacts", "-j", help="JSON 对象")

    p = sub.add_parser("phase", help="更新任务阶段")
    p.add_argument("task_id", help="任务 ID")
    p.add_argument("phase", help="planning/executing/reviewing/completed/cancelled")
    p.add_argument("--actor", default="system", help="操作人")

    p = sub.add_parser("permissions", help="更新任务权限")
    p.add_argument("task_id", help="任务 ID")
    p.add_argument("--patch", help="JSON patch")
    p.add_argument("--can-read", action=argparse.BooleanOptionalAction, default=None)
    p.add_argument("--can-search", action=argparse.BooleanOptionalAction, default=None)
    p.add_argument("--can-run-commands", action=argparse.BooleanOptionalAction, default=None)
    p.add_argument("--can-update-task", action=argparse.BooleanOptionalAction, default=None)
    p.add_argument("--can-write-code", action=argparse.BooleanOptionalAction, default=None)
    p.add_argument("--can-write-tests", action=argparse.BooleanOptionalAction, default=None)
    p.add_argument("--can-write-docs", action=argparse.BooleanOptionalAction, default=None)
    p.add_argument("--can-modify-config", action=argparse.BooleanOptionalAction, default=None)
    p.add_argument("--can-modify-assets", action=argparse.BooleanOptionalAction, default=None)
    p.add_argument("--can-submit-pr", action=argparse.BooleanOptionalAction, default=None)
    p.add_argument("--can-auto-advance", action=argparse.BooleanOptionalAction, default=None)
    p.add_argument("--allowed-operations", help="JSON 数组")

    p = sub.add_parser("get-permissions", help="获取任务权限")
    p.add_argument("task_id", help="任务 ID")

    p = sub.add_parser("can", help="检查某项操作是否允许")
    p.add_argument("task_id", help="任务 ID")
    p.add_argument("operation", help="如 code:write / docs:write / pr:submit")

    p = sub.add_parser("event", help="追加流程事件")
    p.add_argument("task_id", help="任务 ID")
    p.add_argument("event_type", help="事件类型")
    p.add_argument("message", help="事件说明")
    p.add_argument("--payload", help="JSON 对象")
    p.add_argument("--actor", default="system", help="操作人")

    p = sub.add_parser("close", help="关闭任务")
    p.add_argument("task_id", help="任务 ID")
    p.add_argument("--actor", default="system", help="操作人")

    p = sub.add_parser("delete", help="删除任务")
    p.add_argument("task_id", help="任务 ID")
    p.add_argument("--actor", default="system", help="操作人")

    p = sub.add_parser("link", help="关联两个任务")
    p.add_argument("task_id", help="源任务 ID")
    p.add_argument("target_task_id", help="目标任务 ID")
    p.add_argument("--relation", choices=["child", "parent", "related"], default="related", help="关联关系")
    p.add_argument("--actor", default="system", help="操作人")

    p = sub.add_parser("unlink", help="移除任务关联")
    p.add_argument("task_id", help="源任务 ID")
    p.add_argument("target_task_id", help="目标任务 ID")
    p.add_argument("--relation", choices=["child", "parent", "related"], help="关联关系；为空时移除任意匹配关系")
    p.add_argument("--actor", default="system", help="操作人")

    p = sub.add_parser("links", help="查看任务关联")
    p.add_argument("task_id", help="任务 ID")

    p = sub.add_parser("summary", help="任务摘要")
    p.add_argument("task_id", help="任务 ID")

    sub.add_parser("migrate-permissions", help="归一化并迁移历史任务权限")

    p = sub.add_parser("outline", help="export structured task outline")
    p.add_argument("task_id", help="task ID")

    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        return

    commands = {
        "create": cmd_create,
        "get": cmd_get,
        "search": cmd_search,
        "resolve-development-task": cmd_resolve_development_task,
        "list": cmd_list,
        "recent": cmd_recent,
        "update-task": cmd_update_task,
        "add-subtask": cmd_add_subtask,
        "create-group": cmd_create_group,
        "list-groups": cmd_list_groups,
        "set-group-status": cmd_set_group_status,
        "delete-subtask": cmd_delete_subtask,
        "move-subtask": cmd_move_subtask,
        "insert-subtasks-batch": cmd_insert_subtasks_batch,
        "list-subtasks": cmd_list_subtasks,
        "get-current-subtask": cmd_get_current_subtask,
        "poll": cmd_poll,
        "update-subtask": cmd_update_subtask,
        "patch-subtask": cmd_patch_subtask,
        "complete": cmd_complete,
        "phase": cmd_phase,
        "permissions": cmd_permissions,
        "get-permissions": cmd_get_permissions,
        "can": cmd_can,
        "event": cmd_event,
        "close": cmd_close,
        "delete": cmd_delete,
        "link": cmd_link,
        "unlink": cmd_unlink,
        "links": cmd_links,
        "summary": cmd_summary,
        "outline": cmd_outline,
        "migrate-permissions": cmd_migrate_permissions,
    }
    commands[args.command](args)


if __name__ == "__main__":
    main()
