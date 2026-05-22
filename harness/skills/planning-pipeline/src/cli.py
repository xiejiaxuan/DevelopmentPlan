"""CLI for planning-pipeline."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from pipeline import PlanningPipeline


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")


def emit_json(payload: dict) -> None:
    rendered = json.dumps(payload, ensure_ascii=False, indent=2)
    if hasattr(sys.stdout, "buffer"):
        sys.stdout.buffer.write((rendered + "\n").encode("utf-8"))
        sys.stdout.buffer.flush()
    else:
        print(rendered)


def build_pipeline(args) -> PlanningPipeline:
    return PlanningPipeline(project_path=args.project_path, db_path=args.db_path)


def cmd_compose(args) -> None:
    result = build_pipeline(args).compose(
        args.plan_json,
        test_plan_json=args.test_plan_json,
        output_dir=args.output_dir,
        confirmed=not args.no_confirm,
        save=True,
    )
    emit_json(
        {
            "summary": result["summary"],
            "quality_gate": result["quality_gate"],
            "paths": result.get("paths", {}),
            "blockers": result.get("blockers", []),
        }
    )


def cmd_apply(args) -> None:
    try:
        result = build_pipeline(args).apply(
            args.delivery_plan_json,
            project=args.project,
            allow_blockers=args.allow_blockers,
        )
    except ValueError as exc:
        emit_json({"success": False, "message": str(exc)})
        raise SystemExit(2)
    emit_json({"success": True, **result})


def cmd_apply_change(args) -> None:
    try:
        result = build_pipeline(args).apply_change(
            args.task_id,
            args.delivery_plan_json,
            allow_blockers=args.allow_blockers,
        )
    except ValueError as exc:
        emit_json({"success": False, "message": str(exc)})
        raise SystemExit(2)
    emit_json(result)


def read_text(path: str | None, fallback: str | None = None) -> str:
    if path:
        return Path(path).read_text(encoding="utf-8-sig").strip()
    return (fallback or "").strip()


def cmd_bugfix(args) -> None:
    root_cause = read_text(args.root_cause_file, args.root_cause)
    if not root_cause:
        emit_json({"success": False, "message": "Missing root cause. Provide --root-cause or --root-cause-file."})
        raise SystemExit(2)
    try:
        result = build_pipeline(args).apply_bugfix(
            args.task_id,
            root_cause=root_cause,
            test_plan_json=args.test_plan_json,
            title=args.title,
            objective=args.objective,
            allow_blockers=args.allow_blockers,
        )
    except ValueError as exc:
        emit_json({"success": False, "message": str(exc)})
        raise SystemExit(2)
    emit_json(result)


def main() -> None:
    parser = argparse.ArgumentParser(description="planning-pipeline CLI")
    parser.add_argument("--project-path", default=".", help="目标项目路径")
    parser.add_argument("--db-path", help="task-manager 数据库路径")
    sub = parser.add_subparsers(dest="command")

    p = sub.add_parser("compose", help="合并 plan.json 与 test-plan.json 生成 delivery-plan")
    p.add_argument("plan_json", help="task-plan 生成的 plan.json")
    p.add_argument("--test-plan-json", help="test-plan 生成的 test-plan.json")
    p.add_argument("--output-dir", help="输出目录，默认使用 plan.json 所在目录")
    p.add_argument("--no-confirm", action="store_true", help="不执行任务拆分，仅保留已有 subtasks")

    p = sub.add_parser("apply", help="将 delivery-plan 写入 task-manager")
    p.add_argument("delivery_plan_json", help="delivery-plan.json 路径")
    p.add_argument("--project", "-p", help="项目名")
    p.add_argument("--allow-blockers", action="store_true", help="允许带阻塞项写入")

    p = sub.add_parser("apply-change", help="将已确认的变更 delivery-plan 插入现有 task-manager 任务")
    p.add_argument("task_id", help="task-manager 任务 ID")
    p.add_argument("delivery_plan_json", help="delivery-plan.json 路径")
    p.add_argument("--allow-blockers", action="store_true", help="允许带阻塞项写入")

    p = sub.add_parser("bugfix", help="根据 bug 根因和 test-plan 生成修复 subTask")
    p.add_argument("task_id", help="task-manager 任务 ID")
    p.add_argument("--root-cause", help="search-bug 得出的根因摘要")
    p.add_argument("--root-cause-file", help="UTF-8 根因报告文件")
    p.add_argument("--test-plan-json", required=True, help="test-plan 为该 bug 生成的测试计划")
    p.add_argument("--title", default="修复已定位 bug", help="修复 subTask 标题")
    p.add_argument("--objective", help="修复 subTask 目标；缺省时由根因摘要生成")
    p.add_argument("--allow-blockers", action="store_true", help="允许带阻塞项写入")

    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        return
    if args.command == "compose":
        cmd_compose(args)
    elif args.command == "apply":
        cmd_apply(args)
    elif args.command == "apply-change":
        cmd_apply_change(args)
    elif args.command == "bugfix":
        cmd_bugfix(args)


if __name__ == "__main__":
    main()
