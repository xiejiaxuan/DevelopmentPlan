"""Command line interface for requirement-map."""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Any


SCHEMA_OVERVIEW = "requirement-map.overview.v1"
SCHEMA_BLOCK = "requirement-map.block.v1"
SCHEMA_DETAIL = "requirement-map.block-detail.v1"
SCHEMA_AGENT_BLOCKS = "requirement-map.agent-blocks.v1"


CATEGORY_KEYWORDS = {
    "ui": ("界面", "面板", "按钮", "弹窗", "入口", "显示", "红点", "图标", "UI"),
    "flow": ("流程", "阶段", "状态", "进入", "完成", "提交", "确认", "取消", "巡游", "婚宴"),
    "protocol": ("协议", "请求", "响应", "同步", "服务端", "客户端", "字段"),
    "config": ("配置", "表", "参数", "道具", "奖励", "消耗", "货币"),
    "npc": ("NPC", "对话", "伴郎", "伴娘", "宾客", "邀请"),
    "test": ("测试", "验收", "用例", "验证"),
}


FILE_ROLE_HINTS = {
    "ui": ["界面面板或控制器", "入口、页签或红点绑定"],
    "flow": ["功能状态流转", "客户端与服务端流程协同"],
    "protocol": ["协议字段定义", "请求与响应处理"],
    "config": ["配置表", "奖励或道具映射"],
    "npc": ["NPC 对话配置", "交互入口控制"],
    "test": ["测试用例", "流程验收"],
}


@dataclass
class SourceUnit:
    ref: str
    heading: str
    text: str
    kind: str = "paragraph"


@dataclass
class Section:
    title: str
    units: list[SourceUnit]
    category: str


def main() -> None:
    parser = argparse.ArgumentParser(description="requirement-map CLI")
    sub = parser.add_subparsers(dest="command")

    p = sub.add_parser("prepare-source", help="Extract requirement source for agent-authored overview analysis")
    p.add_argument("--objective", help="Requirement objective")
    p.add_argument("--objective-file", help="UTF-8 objective file")
    p.add_argument("--document-path", help="Requirement document path")
    p.add_argument("--raw-requirement-file", help="UTF-8 raw requirement text file")
    p.add_argument("--output-dir", required=True, help="Output directory")

    p = sub.add_parser("overview", help="Materialize agent-authored coarse feature blocks")
    p.add_argument("--objective", help="Requirement objective")
    p.add_argument("--objective-file", help="UTF-8 objective file")
    p.add_argument("--document-path", help="Requirement document path")
    p.add_argument("--raw-requirement-file", help="UTF-8 raw requirement text file")
    p.add_argument("--source-index", help="Existing source.index.json from prepare-source")
    p.add_argument("--blocks-json", required=True, help="Agent-authored blocks JSON; no script fallback is allowed")
    p.add_argument("--output-dir", required=True, help="Output directory")

    p = sub.add_parser("materialize", help="Materialize agent-authored blocks from an existing source index")
    p.add_argument("--objective", help="Requirement objective")
    p.add_argument("--objective-file", help="UTF-8 objective file")
    p.add_argument("--source-index", required=True, help="source.index.json from prepare-source")
    p.add_argument("--blocks-json", required=True, help="Agent-authored blocks JSON")
    p.add_argument("--output-dir", required=True, help="Output directory")

    p = sub.add_parser("detail", help="Generate a single-block detail skeleton")
    p.add_argument("--block-file", required=True, help="Block JSON file")
    p.add_argument("--output-dir", required=True, help="Output directory")

    p = sub.add_parser("render-html", help="Render user-facing HTML pages from existing requirement-map artifacts")
    p.add_argument("--output-dir", required=True, help="Output directory")

    p = sub.add_parser("integrate-detail", help="Merge detail-derived blocks back into overview and rerender pages")
    p.add_argument("--output-dir", required=True, help="Output directory")
    p.add_argument("--detail-file", help="Specific detail JSON to integrate; defaults to all details/*-detail.json")

    p = sub.add_parser("validate", help="Validate requirement-map artifacts")
    p.add_argument("output_dir", help="Output directory")

    args = parser.parse_args()
    if args.command == "prepare-source":
        _print_json(cmd_prepare_source(args))
    elif args.command == "overview":
        _print_json(cmd_overview(args))
    elif args.command == "materialize":
        _print_json(cmd_materialize(args))
    elif args.command == "detail":
        _print_json(cmd_detail(args))
    elif args.command == "render-html":
        _print_json(cmd_render_html(args))
    elif args.command == "integrate-detail":
        _print_json(cmd_integrate_detail(args))
    elif args.command == "validate":
        _print_json(cmd_validate(args))
    else:
        parser.print_help()


def cmd_prepare_source(args: argparse.Namespace) -> dict[str, Any]:
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    objective = _read_optional_text(args.objective, args.objective_file) or "Requirement analysis"
    source_name, source_text = _load_requirement_text(args.document_path, args.raw_requirement_file)
    units = _build_source_units(source_text)
    source_index = {
        "schema_version": "requirement-map.source-index.v1",
        "objective": objective,
        "source_name": source_name,
        "total_units": len(units),
        "units": [unit.__dict__ for unit in units],
        "agent_blocking_required": True,
        "note": "This file is source material only. Coarse feature blocks must be authored by an agent and passed to materialize/overview via --blocks-json.",
    }
    _write_json(output_dir / "source.index.json", source_index)
    _write_text(output_dir / "source.md", _render_source_md(source_index))
    return {
        "success": True,
        "output_dir": str(output_dir),
        "source_index": str(output_dir / "source.index.json"),
        "source_markdown": str(output_dir / "source.md"),
        "total_units": len(units),
        "next_action": "Have an agent read source.md/source.index.json and write agent-blocks.json, then run requirement-map materialize.",
    }


def cmd_overview(args: argparse.Namespace) -> dict[str, Any]:
    output_dir = Path(args.output_dir)
    if args.source_index:
        source_index_path = Path(args.source_index)
    else:
        prepared = cmd_prepare_source(args)
        source_index_path = Path(prepared["source_index"])
    return _materialize_agent_blocks(
        objective=_read_optional_text(args.objective, args.objective_file) or None,
        source_index_path=source_index_path,
        blocks_json_path=Path(args.blocks_json),
        output_dir=output_dir,
    )


def cmd_materialize(args: argparse.Namespace) -> dict[str, Any]:
    return _materialize_agent_blocks(
        objective=_read_optional_text(args.objective, args.objective_file) or None,
        source_index_path=Path(args.source_index),
        blocks_json_path=Path(args.blocks_json),
        output_dir=Path(args.output_dir),
    )


def _materialize_agent_blocks(
    *,
    objective: str | None,
    source_index_path: Path,
    blocks_json_path: Path,
    output_dir: Path,
) -> dict[str, Any]:
    blocks_dir = output_dir / "blocks"
    details_dir = output_dir / "details"
    tm_dir = output_dir / "task-manager"
    blocks_dir.mkdir(parents=True, exist_ok=True)
    details_dir.mkdir(parents=True, exist_ok=True)
    tm_dir.mkdir(parents=True, exist_ok=True)

    source_index = _read_json(source_index_path)
    agent_blocks = _read_json(blocks_json_path)
    block_specs = _validate_agent_blocks(agent_blocks)
    source_units = {unit["ref"]: unit for unit in source_index.get("units", [])}
    source_name = source_index.get("source_name", source_index_path.name)
    objective = objective or agent_blocks.get("objective") or source_index.get("objective") or "Requirement analysis"

    blocks = [
        _build_block_from_agent_spec(index + 1, spec, source_units, source_name, output_dir)
        for index, spec in enumerate(block_specs)
    ]
    overview = {
        "schema_version": SCHEMA_OVERVIEW,
        "objective": objective,
        "source_name": source_name,
        "analysis_mode": "agent-authored",
        "agent_blocks_path": str(blocks_json_path),
        "flow_summary": _build_flow_summary(blocks),
        "function_blocks": _sorted_block_entries([_block_index_entry(block) for block in blocks]),
        "open_questions": _collect_open_questions(blocks),
    }
    group_plan = _build_group_plan(blocks)

    if source_index_path.resolve() != (output_dir / "source.index.json").resolve():
        _write_json(output_dir / "source.index.json", source_index)
    _write_json(output_dir / "agent-blocks.json", agent_blocks)
    _write_json(output_dir / "overview.json", overview)
    _write_text(output_dir / "overview.md", _render_overview_md(overview))
    _write_json(tm_dir / "insert-groups.json", group_plan)
    for block in blocks:
        _write_json(blocks_dir / f"{block['block_id']}.json", block)
        _write_text(blocks_dir / f"{block['block_id']}.md", _render_block_md(block))
    _render_html_artifacts(output_dir)

    return {
        "success": True,
        "output_dir": str(output_dir),
        "block_count": len(blocks),
        "overview": str(output_dir / "overview.json"),
        "overview_html": str(output_dir / "overview.html"),
        "task_manager_plan": str(tm_dir / "insert-groups.json"),
        "analysis_mode": "agent-authored",
    }


def cmd_render_html(args: argparse.Namespace) -> dict[str, Any]:
    output_dir = Path(args.output_dir)
    return _render_html_artifacts(output_dir)


def cmd_integrate_detail(args: argparse.Namespace) -> dict[str, Any]:
    output_dir = Path(args.output_dir)
    details_dir = output_dir / "details"
    blocks_dir = output_dir / "blocks"
    tm_dir = output_dir / "task-manager"
    overview_path = output_dir / "overview.json"
    if not overview_path.exists():
        raise SystemExit("missing overview.json")
    if not blocks_dir.exists():
        raise SystemExit("missing blocks directory")
    tm_dir.mkdir(parents=True, exist_ok=True)

    overview = _read_json(overview_path)
    detail_paths = [Path(args.detail_file)] if args.detail_file else sorted(details_dir.glob("*-detail.json"))
    existing_entries = {entry["block_id"]: entry for entry in overview.get("function_blocks", [])}
    integrated: list[str] = []

    for detail_path in detail_paths:
        if not detail_path.exists():
            raise SystemExit(f"detail file not found: {detail_path}")
        detail = _read_json(detail_path)
        parent_id = detail.get("block_id")
        if not parent_id:
            continue
        parent_block_path = blocks_dir / f"{parent_id}.json"
        if not parent_block_path.exists():
            continue
        parent_block = _read_json(parent_block_path)
        for spec in detail.get("block_updates", []):
            target_id = spec.get("block_id") or parent_id
            target_path = blocks_dir / f"{target_id}.json"
            if not target_path.exists():
                raise SystemExit(f"block_update target not found: {target_id}")
            updated = _update_existing_block(_read_json(target_path), spec, output_dir)
            _write_json(target_path, updated)
            _write_text(blocks_dir / f"{target_id}.md", _render_block_md(updated))
            existing_entries[target_id] = _block_index_entry(updated)
            integrated.append(target_id)
        for index, spec in enumerate(detail.get("derived_blocks", []), start=1):
            derived = _build_derived_block(parent_block, spec, index, output_dir)
            block_id = derived["block_id"]
            if block_id == parent_id:
                raise SystemExit(f"derived block_id must not equal parent block_id: {block_id}")
            _write_json(blocks_dir / f"{block_id}.json", derived)
            _write_text(blocks_dir / f"{block_id}.md", _render_block_md(derived))
            existing_entries[block_id] = _block_index_entry(derived)
            integrated.append(block_id)

    overview["function_blocks"] = _sorted_block_entries(list(existing_entries.values()))
    overview["flow_summary"] = _build_flow_summary(overview["function_blocks"])
    overview["open_questions"] = _collect_open_questions(overview["function_blocks"])
    _write_json(overview_path, overview)
    _write_text(output_dir / "overview.md", _render_overview_md(overview))
    _write_json(tm_dir / "insert-groups.json", _build_group_plan([_read_json(blocks_dir / f"{entry['block_id']}.json") for entry in overview["function_blocks"]]))
    _render_html_artifacts(output_dir)
    return {
        "success": True,
        "integrated_blocks": integrated,
        "block_count": len(overview["function_blocks"]),
        "overview_html": str(output_dir / "overview.html"),
    }


def _render_html_artifacts(output_dir: Path) -> dict[str, Any]:
    overview = _read_json(output_dir / "overview.json")
    details_dir = output_dir / "details"
    details_dir.mkdir(parents=True, exist_ok=True)
    _write_text(output_dir / "overview.html", _render_overview_html(overview))
    rendered_details = 0
    for entry in overview.get("function_blocks", []):
        block_id = entry.get("block_id")
        if not block_id:
            continue
        block_path = output_dir / "blocks" / f"{block_id}.json"
        if not block_path.exists():
            continue
        block = _read_json(block_path)
        detail_json = details_dir / f"{block_id}-detail.json"
        if detail_json.exists():
            detail = _read_json(detail_json)
            _write_text(details_dir / f"{block_id}-detail.html", _render_detail_html(detail, block))
        else:
            _write_text(details_dir / f"{block_id}-detail.html", _render_detail_placeholder_html(block))
        rendered_details += 1
    return {
        "success": True,
        "overview_html": str(output_dir / "overview.html"),
        "detail_pages": rendered_details,
    }


def cmd_detail(args: argparse.Namespace) -> dict[str, Any]:
    block_path = Path(args.block_file)
    output_dir = Path(args.output_dir)
    details_dir = output_dir / "details"
    details_dir.mkdir(parents=True, exist_ok=True)
    block = _read_json(block_path)
    block_id = block["block_id"]
    category = block.get("category", "flow")
    likely_roles = FILE_ROLE_HINTS.get(category, ["feature implementation files"])
    detail = {
        "schema_version": SCHEMA_DETAIL,
        "block_id": block_id,
        "title": block.get("title"),
        "confirmed_responsibility": block.get("responsibility"),
        "source_refs": [item["ref"] for item in block.get("source_excerpt", {}).get("items", [])],
        "analysis_contract": {
            "format": "target_then_progress_gap_actions",
            "task_manager_write": "forbidden_until_user_confirms",
            "implementation_evidence": "real_project_code_only",
            "requirement_source": "target_block_file",
        },
        "analysis_sections": [
            {
                "title": block.get("title"),
                "status": "pending-agent-analysis",
                "target_implementation": [
                    "先根据该 block 的需求原文推导目标实现方式，不要直接照搬当前代码。"
                ],
                "current_progress": [
                    "读取真实项目代码后，填写当前已经具备的代码路径、数据来源和用户可见行为。"
                ],
                "gap_checks": [
                    "对照目标实现方式列出缺口、边界条件、协议/配置/资源风险和待确认点。"
                ],
                "suggested_actions": [
                    "按缺口给出下一步实现或确认动作；用户确认前不要写入 task-manager。"
                ],
                "evidence_files": block.get("impact_files", {}).get("likely", []),
                "source_refs": [item["ref"] for item in block.get("source_excerpt", {}).get("items", [])],
            }
        ],
        "derived_blocks": [],
        "execution_order": [],
        "open_questions": block.get("open_questions", []),
        "implementation_slices": [
            {
                "title": f"实现：{block.get('title')}",
                "unit_type": "code-develop",
                "files": {
                    "inspect_first": block.get("impact_files", {}).get("likely", []),
                    "likely_modify": [],
                    "roles": likely_roles,
                },
                "steps": [
                    {"order": 1, "action": "inspect", "description": "确认现有负责模块、数据来源和功能流转。"},
                    {"order": 2, "action": "implement", "description": "按确认后的需求范围实现该模块功能。"},
                ],
                "acceptance": "该模块行为符合需求原文和细化讨论后的实现口径。",
                "risk": "; ".join(block.get("risk_notes", [])),
            }
        ],
        "test_slices": [
            {
                "title": f"验证：{block.get('title')}",
                "unit_type": "testing",
                "acceptance": "覆盖该模块的关键路径、状态变化和用户可见结果。",
            }
        ],
        "questions_for_user": block.get("open_questions", []),
        "candidate_subtasks_advisory": [],
    }
    detail_path = details_dir / f"{block_id}-detail.json"
    _write_json(detail_path, detail)
    _write_text(details_dir / f"{block_id}-detail.md", _render_detail_md(detail))
    _write_text(details_dir / f"{block_id}-detail.html", _render_detail_html(detail, block))
    return {
        "success": True,
        "detail": str(detail_path),
        "detail_html": str(details_dir / f"{block_id}-detail.html"),
        "block_id": block_id,
    }


def cmd_validate(args: argparse.Namespace) -> dict[str, Any]:
    output_dir = Path(args.output_dir)
    errors: list[str] = []
    overview_path = output_dir / "overview.json"
    if not overview_path.exists():
        errors.append("missing overview.json")
    else:
        if not (output_dir / "overview.html").exists():
            errors.append("missing overview.html")
        overview = _read_json(overview_path)
        if overview.get("schema_version") != SCHEMA_OVERVIEW:
            errors.append("overview schema mismatch")
        for entry in overview.get("function_blocks", []):
            detail_html = output_dir / "details" / f"{entry.get('block_id')}-detail.html"
            if not detail_html.exists():
                errors.append(f"missing detail html: {entry.get('block_id')}")
            block_path = output_dir / "blocks" / f"{entry.get('block_id')}.json"
            if not block_path.exists():
                errors.append(f"missing block file: {entry.get('block_id')}")
                continue
            block = _read_json(block_path)
            if block.get("schema_version") != SCHEMA_BLOCK:
                errors.append(f"block schema mismatch: {entry.get('block_id')}")
            excerpt_items = block.get("source_excerpt", {}).get("items", [])
            if not excerpt_items or not any(item.get("text") for item in excerpt_items):
                errors.append(f"block has no source excerpt text: {entry.get('block_id')}")
    return {"success": not errors, "errors": errors}


def _validate_agent_blocks(payload: dict[str, Any]) -> list[dict[str, Any]]:
    if payload.get("schema_version") != SCHEMA_AGENT_BLOCKS:
        raise SystemExit(f"blocks JSON schema_version must be {SCHEMA_AGENT_BLOCKS}")
    blocks = payload.get("blocks")
    if not isinstance(blocks, list) or not blocks:
        raise SystemExit("blocks JSON must contain a non-empty blocks array")
    required = {"title", "responsibility", "source_refs"}
    for index, block in enumerate(blocks, start=1):
        missing = [key for key in required if not block.get(key)]
        if missing:
            raise SystemExit(f"agent block {index} missing required fields: {', '.join(missing)}")
        if not isinstance(block.get("source_refs"), list) or not block["source_refs"]:
            raise SystemExit(f"agent block {index} source_refs must be a non-empty array")
    return blocks


def _build_block_from_agent_spec(
    index: int,
    spec: dict[str, Any],
    source_units: dict[str, dict[str, Any]],
    source_name: str,
    output_dir: Path,
) -> dict[str, Any]:
    block_id = spec.get("block_id") or f"block-{index:03d}"
    refs = list(dict.fromkeys(_expand_source_refs(spec["source_refs"])))
    missing_refs = [ref for ref in refs if ref not in source_units]
    if missing_refs:
        raise SystemExit(f"{block_id} references missing source refs: {', '.join(missing_refs[:8])}")
    units = [source_units[ref] for ref in refs]
    excerpt_items = [
        {
            "ref": unit["ref"],
            "heading": unit.get("heading", ""),
            "text": unit.get("text", ""),
            "reason": spec.get("source_reason", "selected by agent for this block"),
        }
        for unit in units
    ]
    category = spec.get("category") or spec.get("primary_concern") or "mixed"
    text = "\n".join(item["text"] for item in excerpt_items)
    display_order = spec.get("display_order", spec.get("group_order", index * 10))
    sort_id = str(spec.get("sort_id", f"{index:02d}"))
    return {
        "schema_version": SCHEMA_BLOCK,
        "block_id": block_id,
        "sort_id": sort_id,
        "display_order": display_order,
        "parent_block_id": spec.get("parent_block_id"),
        "title": spec["title"],
        "category": category,
        "primary_concern": spec.get("primary_concern", category),
        "secondary_concerns": spec.get("secondary_concerns", []),
        "responsibility": spec["responsibility"],
        "requirement_refs": refs,
        "source_excerpt": {
            "source_type": Path(source_name).suffix.lower().lstrip(".") or "text",
            "source_name": source_name,
            "range_refs": [refs[0], refs[-1]],
            "items": excerpt_items,
            "total_chars": len(text),
            "omitted": False,
            "notes": spec.get("source_notes", []),
        },
        "coarse_design": spec.get("coarse_design", spec.get("design_analysis", {})),
        "source_summary": spec.get("source_summary", []),
        "impact_files": spec.get("impact_files", {"likely": [], "possible": [], "unknown_roles": []}),
        "risk_notes": spec.get("risk_notes", []),
        "open_questions": spec.get("open_questions", []),
        "detail_hints": spec.get(
            "detail_hints",
            {
                "source_unit_count": len(refs),
                "needs_subdivide": len(refs) > 40,
                "reason": "large agent-authored block" if len(refs) > 40 else "",
            },
        ),
        "detail_status": "pending",
        "task_manager": {
            "group_id": block_id,
            "group_title": _block_display_label({"title": spec["title"], "block_id": block_id}),
            "group_order": spec.get("group_order", display_order),
            "block_artifact": str(output_dir / "blocks" / f"{block_id}.json"),
        },
        "agent_notes": spec.get("agent_notes", []),
    }


def _update_existing_block(block: dict[str, Any], spec: dict[str, Any], output_dir: Path) -> dict[str, Any]:
    updated = dict(block)
    for key in [
        "sort_id",
        "display_order",
        "title",
        "category",
        "primary_concern",
        "secondary_concerns",
        "responsibility",
        "impact_files",
        "risk_notes",
        "open_questions",
        "detail_hints",
        "detail_status",
        "coarse_design",
        "source_summary",
        "agent_notes",
    ]:
        if key in spec:
            updated[key] = spec[key]
    if "source_refs" in spec:
        refs = list(dict.fromkeys(_expand_source_refs(spec.get("source_refs") or [])))
        updated["requirement_refs"] = refs
        excerpt_items = _source_excerpt_items_for_refs(output_dir, refs, updated.get("source_excerpt", {}).get("items", []), spec)
        text = "\n".join(item.get("text", "") for item in excerpt_items)
        source_excerpt = dict(updated.get("source_excerpt", {}))
        source_excerpt.update(
            {
                "range_refs": [refs[0], refs[-1]] if refs else [],
                "items": excerpt_items,
                "total_chars": len(text),
                "omitted": False,
                "notes": spec.get("source_notes", source_excerpt.get("notes", [])),
            }
        )
        updated["source_excerpt"] = source_excerpt
    task_manager = dict(updated.get("task_manager", {}))
    task_manager["group_title"] = _block_display_label(updated)
    task_manager["group_order"] = updated.get("display_order", task_manager.get("group_order", 0))
    task_manager["block_artifact"] = str(output_dir / "blocks" / f"{updated['block_id']}.json")
    updated["task_manager"] = task_manager
    return updated


def _source_excerpt_items_for_refs(output_dir: Path, refs: list[str], fallback_items: list[dict[str, Any]], spec: dict[str, Any]) -> list[dict[str, Any]]:
    if not refs:
        return []
    source_index_path = output_dir / "source.index.json"
    if source_index_path.exists():
        source_index = _read_json(source_index_path)
        units = {unit["ref"]: unit for unit in source_index.get("units", [])}
        missing_refs = [ref for ref in refs if ref not in units]
        if missing_refs:
            raise SystemExit(f"block_update references missing source refs: {', '.join(missing_refs[:8])}")
        return [
            {
                "ref": units[ref]["ref"],
                "heading": units[ref].get("heading", ""),
                "text": units[ref].get("text", ""),
                "reason": spec.get("source_reason", "selected by block update"),
            }
            for ref in refs
        ]
    fallback_by_ref = {item.get("ref"): item for item in fallback_items}
    return [fallback_by_ref[ref] for ref in refs if ref in fallback_by_ref]


def _build_derived_block(parent: dict[str, Any], spec: dict[str, Any], index: int, output_dir: Path) -> dict[str, Any]:
    block_id = spec.get("block_id")
    if not block_id:
        suffix = spec.get("suffix") or f"part-{index:02d}"
        block_id = f"{parent['block_id']}-{suffix}"
    parent_order = _order_value(parent.get("display_order", parent.get("task_manager", {}).get("group_order", 0)))
    display_order = spec.get("display_order", parent_order + index / 10)
    sort_id = str(spec.get("sort_id", f"{parent.get('sort_id', parent['block_id'])}.{index}"))
    source_refs = spec.get("source_refs") or parent.get("requirement_refs", [])
    parent_items = parent.get("source_excerpt", {}).get("items", [])
    excerpt_items = [item for item in parent_items if item.get("ref") in set(source_refs)] if source_refs else []
    if not excerpt_items:
        excerpt_items = parent_items
    text = "\n".join(item.get("text", "") for item in excerpt_items)
    category = spec.get("category") or parent.get("category", "mixed")
    return {
        "schema_version": SCHEMA_BLOCK,
        "block_id": block_id,
        "sort_id": sort_id,
        "display_order": display_order,
        "parent_block_id": spec.get("parent_block_id", parent["block_id"]),
        "title": spec["title"],
        "category": category,
        "primary_concern": spec.get("primary_concern", category),
        "secondary_concerns": spec.get("secondary_concerns", []),
        "responsibility": spec["responsibility"],
        "requirement_refs": source_refs,
        "source_excerpt": {
            "source_type": parent.get("source_excerpt", {}).get("source_type", "text"),
            "source_name": parent.get("source_excerpt", {}).get("source_name", ""),
            "range_refs": [source_refs[0], source_refs[-1]] if source_refs else parent.get("source_excerpt", {}).get("range_refs", []),
            "items": excerpt_items,
            "total_chars": len(text),
            "omitted": False,
            "notes": spec.get("source_notes", ["derived from detail analysis"]),
        },
        "coarse_design": spec.get("coarse_design", spec.get("design_analysis", parent.get("coarse_design", {}))),
        "source_summary": spec.get("source_summary", []),
        "impact_files": spec.get("impact_files", {"likely": [], "possible": [], "unknown_roles": []}),
        "risk_notes": spec.get("risk_notes", []),
        "open_questions": spec.get("open_questions", []),
        "detail_hints": spec.get(
            "detail_hints",
            {
                "source_unit_count": len(source_refs),
                "needs_subdivide": False,
                "reason": "derived during detail analysis",
            },
        ),
        "detail_status": spec.get("detail_status", "pending"),
        "task_manager": {
            "group_id": block_id,
            "group_title": _block_display_label({"title": spec["title"], "block_id": block_id}),
            "group_order": spec.get("group_order", display_order),
            "block_artifact": str(output_dir / "blocks" / f"{block_id}.json"),
        },
        "agent_notes": spec.get("agent_notes", []),
        "derived_from": {
            "block_id": parent["block_id"],
            "reason": spec.get("derive_reason", "split during detail analysis"),
        },
    }


def _order_value(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _sorted_block_entries(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(entries, key=lambda entry: (_order_value(entry.get("display_order")), str(entry.get("sort_id", "")), str(entry.get("block_id", ""))))


def _expand_source_refs(source_refs: list[str]) -> list[str]:
    refs: list[str] = []
    for value in source_refs:
        if not isinstance(value, str):
            raise SystemExit("source_refs values must be strings")
        match = re.fullmatch(r"P(\d{4})-P(\d{4})", value)
        if match:
            start = int(match.group(1))
            end = int(match.group(2))
            if end < start:
                raise SystemExit(f"invalid descending source ref range: {value}")
            refs.extend(f"P{number:04d}" for number in range(start, end + 1))
        else:
            refs.append(value)
    return refs


def _load_requirement_text(document_path: str | None, raw_requirement_file: str | None) -> tuple[str, str]:
    if raw_requirement_file:
        path = Path(raw_requirement_file)
        return path.name, path.read_text(encoding="utf-8-sig")
    if not document_path:
        raise SystemExit("Provide --document-path or --raw-requirement-file.")
    path = Path(document_path)
    suffix = path.suffix.lower()
    if suffix == ".docx":
        return path.name, _read_docx_text(path)
    if suffix in {".txt", ".md", ".markdown"}:
        return path.name, path.read_text(encoding="utf-8-sig")
    raise SystemExit(f"Unsupported document type: {suffix}")


def _read_docx_text(path: Path) -> str:
    with zipfile.ZipFile(path) as archive:
        xml_bytes = archive.read("word/document.xml")
    root = ET.fromstring(xml_bytes)
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    lines: list[str] = []
    for para in root.findall(".//w:p", ns):
        texts = [node.text or "" for node in para.findall(".//w:t", ns)]
        text = "".join(texts).strip()
        if text:
            pstyle = para.find("./w:pPr/w:pStyle", ns)
            style = pstyle.attrib.get(f"{{{ns['w']}}}val", "") if pstyle is not None else ""
            if style in {"1", "Heading1"}:
                text = f"# {text}"
            elif style in {"2", "Heading2"}:
                text = f"## {text}"
            elif style in {"3", "Heading3"}:
                text = f"### {text}"
            lines.append(text)
    return "\n".join(lines)


def _build_source_units(text: str) -> list[SourceUnit]:
    values: list[SourceUnit] = []
    current_heading = ""
    for raw in text.replace("\r\n", "\n").splitlines():
        line = re.sub(r"\s+", " ", raw.strip())
        if not line:
            continue
        if _looks_like_heading(line):
            display_text = line.lstrip("#").strip()
            current_heading = display_text
            kind = "heading"
        else:
            display_text = line
            kind = "paragraph"
        values.append(SourceUnit(ref=f"P{len(values) + 1:04d}", heading=current_heading, text=display_text, kind=kind))
    if not values:
        values.append(SourceUnit(ref="P0001", heading="", text="Requirement source is empty."))
    first_heading = next((index for index, unit in enumerate(values) if unit.kind == "heading"), None)
    if first_heading and first_heading > 0:
        values = values[first_heading:]
    return values


def _build_sections(units: list[SourceUnit]) -> list[Section]:
    sections: list[Section] = []
    current_title = "Core Requirement"
    current_units: list[SourceUnit] = []
    for unit in units:
        if unit.kind == "heading" and current_units:
            sections.append(_make_section(current_title, current_units))
            current_title = unit.text
            current_units = [unit]
        else:
            if unit.kind == "heading":
                current_title = unit.text
            current_units.append(unit)
    if current_units:
        sections.append(_make_section(current_title, current_units))
    return [section for section in sections if _section_text(section).strip() and len(section.units) > 1]

def _split_large_sections(sections: list[Section], *, max_units: int = 50) -> list[Section]:
    result: list[Section] = []
    section_count = len(sections)
    for section_index, section in enumerate(sections):
        if len(section.units) <= max_units:
            if not _is_low_signal_section(section):
                result.append(section)
            continue
        split = _split_section_by_numbered_rows(section)
        if len(split) == 1:
            split = _split_section_by_size(section, max_units=max_units)
        result.extend(item for item in split if not _is_low_signal_section(item))
    return result


def _is_low_signal_section(section: Section) -> bool:
    content = [unit.text.strip() for unit in section.units if unit.text.strip()]
    low_signal = {"编号", "名称", "具体逻辑"}
    non_heading = [text for text in content if text != section.title]
    return bool(non_heading) and all(text in low_signal for text in non_heading)


def _split_section_by_numbered_rows(section: Section) -> list[Section]:
    units = section.units
    starts: list[int] = []
    for index, unit in enumerate(units):
        if re.fullmatch(r"\d{1,2}", unit.text) and index + 1 < len(units):
            next_text = units[index + 1].text.strip()
            if 2 <= len(next_text) <= 40 and not re.fullmatch(r"\d+", next_text):
                starts.append(index)
    if len(starts) < 2:
        return [section]
    if starts[0] > 0:
        starts = [0] + starts
    pieces: list[Section] = []
    for pos, start in enumerate(starts):
        end = starts[pos + 1] if pos + 1 < len(starts) else len(units)
        chunk = units[start:end]
        if not chunk:
            continue
        row_title = ""
        if re.fullmatch(r"\d{1,2}", chunk[0].text) and len(chunk) > 1:
            row_title = chunk[1].text
        title = f"{section.title} / {row_title}" if row_title else section.title
        pieces.append(_make_section(title, chunk))
    return pieces or [section]


def _split_section_by_size(section: Section, *, max_units: int) -> list[Section]:
    pieces: list[Section] = []
    for offset in range(0, len(section.units), max_units):
        chunk = section.units[offset : offset + max_units]
        title = section.title if offset == 0 else f"{section.title} / part {offset // max_units + 1}"
        pieces.append(_make_section(title, chunk))
    return pieces


def _make_section(title: str, units: list[SourceUnit]) -> Section:
    text = "\n".join(unit.text for unit in units)
    return Section(title=title[:80], units=units, category=_classify(text))


def _build_block(index: int, section: Section, source_name: str, output_dir: Path) -> dict[str, Any]:
    block_id = f"block-{index:03d}"
    excerpt_items = [
        {
            "ref": unit.ref,
            "heading": unit.heading,
            "text": unit.text,
            "reason": _classify(unit.text),
        }
        for unit in section.units
    ]
    category = section.category
    text = _section_text(section)
    concerns = _concerns(text)
    title = _clean_title(section.title, category, index)
    return {
        "schema_version": SCHEMA_BLOCK,
        "block_id": block_id,
        "title": title,
        "category": category,
        "primary_concern": category,
        "secondary_concerns": [item for item in concerns if item != category],
        "responsibility": _responsibility(title, category, text),
        "requirement_refs": [unit.ref for unit in section.units],
        "source_excerpt": {
            "source_type": Path(source_name).suffix.lower().lstrip(".") or "text",
            "source_name": source_name,
            "range_refs": [section.units[0].ref, section.units[-1].ref],
            "items": excerpt_items,
            "total_chars": len(text),
            "omitted": False,
            "notes": [],
        },
        "impact_files": _impact_files(category, text),
        "risk_notes": _risk_notes(text),
        "open_questions": _open_questions(text),
        "detail_hints": _detail_hints(section),
        "detail_status": "pending",
        "task_manager": {
            "group_id": block_id,
            "group_title": _block_display_label({"title": title, "block_id": block_id}),
            "group_order": index * 10,
            "block_artifact": str(output_dir / "blocks" / f"{block_id}.json"),
        },
    }


def _block_index_entry(block: dict[str, Any]) -> dict[str, Any]:
    return {
        "block_id": block["block_id"],
        "sort_id": block.get("sort_id", block["block_id"]),
        "display_order": block.get("display_order", block.get("task_manager", {}).get("group_order", 0)),
        "parent_block_id": block.get("parent_block_id"),
        "title": block["title"],
        "category": block["category"],
        "primary_concern": block["primary_concern"],
        "secondary_concerns": block["secondary_concerns"],
        "responsibility": block["responsibility"],
        "requirement_refs": block["requirement_refs"],
        "impact_files": block["impact_files"],
        "risk_notes": block["risk_notes"],
        "open_questions": block["open_questions"],
        "detail_hints": block["detail_hints"],
        "detail_status": block["detail_status"],
        "block_artifact": block["task_manager"]["block_artifact"],
    }


def _build_group_plan(blocks: list[dict[str, Any]]) -> dict[str, Any]:
    groups = []
    subtasks = []
    for block in blocks:
        tm = block["task_manager"]
        display_label = _block_display_label(block)
        groups.append(
            {
                "group_id": tm["group_id"],
                "title": tm.get("group_title") or display_label,
                "order": tm["group_order"],
                "group_kind": "requirement-block",
                "source_artifact": tm["block_artifact"],
                "status": "pending_detail",
            }
        )
        subtasks.append(
            {
                "title": f"细粒度分析：{display_label}",
                "objective": f"使用 requirement-map 细化分析 {display_label}，并在 HTML 报告中生成候选开发任务。",
                "acceptance": "A readable block detail artifact and task-manager subtask plan are produced for user confirmation.",
                "unit_type": "requirement-detail",
                "metadata": {
                    "recommended_skill": "requirement-map",
                    "entry_mode": "detail",
                    "block_id": block["block_id"],
                    "block_artifact": tm["block_artifact"],
                    "source_excerpt_available": True,
                },
                "group_id": tm["group_id"],
                "group_title": tm.get("group_title") or display_label,
                "group_order": tm["group_order"],
                "group_kind": "requirement-block",
                "order": 0,
                "is_group_entry": True,
                "priority": 50,
            }
        )
    return {"schema_version": "requirement-map.task-manager-groups.v1", "groups": groups, "subtasks": subtasks}


def _build_detail_subtasks(block: dict[str, Any]) -> dict[str, Any]:
    tm = block.get("task_manager", {})
    group_id = tm.get("group_id", block["block_id"])
    display_label = _block_display_label(block)
    return {
        "group_id": group_id,
        "subtasks": [
            {
                "title": f"实现：{display_label}",
                "objective": f"实现 {display_label} 已确认的需求行为。",
                "unit_type": "code-develop",
                "group_id": group_id,
                "group_title": tm.get("group_title") or display_label,
                "group_order": tm.get("group_order", 0),
                "order": 10,
                "files": block.get("impact_files", {}),
                "requirement_refs": block.get("requirement_refs", []),
            },
            {
                "title": f"验证：{display_label}",
                "objective": f"验证 {display_label} 的关键行为。",
                "unit_type": "testing",
                "group_id": group_id,
                "group_title": tm.get("group_title") or display_label,
                "group_order": tm.get("group_order", 0),
                "order": 20,
                "requirement_refs": block.get("requirement_refs", []),
            },
        ],
    }


def _looks_like_heading(line: str) -> bool:
    if line.startswith("#"):
        return True
    if re.match(r"^(\d+\.\d+|\d+\.)\s", line):
        return True
    if re.match(r"^[一二三四五六七八九十]+[、.]\s*", line):
        return True
    return False


def _classify(text: str) -> str:
    scores = {
        category: sum(1 for keyword in keywords if keyword in text)
        for category, keywords in CATEGORY_KEYWORDS.items()
    }
    category, score = max(scores.items(), key=lambda item: item[1])
    return category if score else "flow"


def _impact_files(category: str, text: str) -> dict[str, Any]:
    roles = FILE_ROLE_HINTS.get(category, ["feature owner files"])
    likely = []
    possible = []
    if category in {"ui", "flow"}:
        likely.extend(["client UI/controller owner", "feature state owner"])
    if category in {"protocol", "flow"}:
        possible.append("client-server protocol or sync owner")
    if category == "config":
        likely.append("configuration table owner")
    return {"likely": likely, "possible": possible, "unknown_roles": roles}


def _risk_notes(text: str) -> list[str]:
    values = []
    if any(word in text for word in ("服务端", "协议", "同步")):
        values.append("Data ownership or protocol fields may need confirmation.")
    if any(word in text for word in ("红点", "状态", "阶段")):
        values.append("State transitions and notification refresh timing need confirmation.")
    if any(word in text for word in ("奖励", "消耗", "道具", "配置")):
        values.append("Config, item, and reward mappings need validation.")
    return values[:3]


def _open_questions(text: str) -> list[str]:
    questions = []
    if "待定" in text or "？" in text or "?" in text:
        questions.append("Source contains unresolved or question-marked content.")
    if any(word in text for word in ("是否", "如果", "条件")):
        questions.append("Confirm branch conditions and edge cases during detail analysis.")
    return questions[:3]


def _responsibility(title: str, category: str, text: str) -> str:
    topics = _topic_summary(text, title)
    if topics:
        return f"Own {title}: {topics}."
    labels = {
        "ui": "Own user-facing entry, display, actions, and feedback for this requirement area.",
        "flow": "Own the feature flow, states, transitions, and completion conditions for this requirement area.",
        "protocol": "Own data exchange, synchronization, and protocol impact for this requirement area.",
        "config": "Own configuration, item, reward, and numeric rule impact for this requirement area.",
        "npc": "Own NPC, dialogue, invitation, and interaction content for this requirement area.",
        "test": "Own acceptance and verification concerns for this requirement area.",
    }
    return labels.get(category, f"Own {title}.")


def _concerns(text: str) -> list[str]:
    scores = {
        category: sum(1 for keyword in keywords if keyword in text)
        for category, keywords in CATEGORY_KEYWORDS.items()
    }
    return [category for category, score in sorted(scores.items(), key=lambda item: item[1], reverse=True) if score > 0]


def _topic_summary(text: str, title: str) -> str:
    candidates: list[str] = []
    low_signal = {"编号", "名称", "具体逻辑"}
    for line in text.splitlines():
        clean = line.strip()
        if (
            not clean
            or clean == title
            or clean in low_signal
            or clean.startswith("#")
            or re.fullmatch(r"\d{1,2}", clean)
        ):
            continue
        if len(clean) > 48:
            clean = clean[:48]
        if clean not in candidates:
            candidates.append(clean)
        if len(candidates) >= 4:
            break
    return " / ".join(candidates)


def _detail_hints(section: Section) -> dict[str, Any]:
    unit_count = len(section.units)
    return {
        "source_unit_count": unit_count,
        "needs_subdivide": unit_count > 40,
        "reason": "large multi-action block" if unit_count > 40 else "",
    }


def _clean_title(title: str, category: str, index: int) -> str:
    cleaned = title.strip(" #\t")
    if not cleaned or cleaned == "Core Requirement":
        return f"{category.title()} Block {index:03d}"
    return cleaned[:60]


def _section_text(section: Section) -> str:
    return "\n".join(unit.text for unit in section.units)


def _build_flow_summary(blocks: list[dict[str, Any]]) -> list[str]:
    return [
        f"{_block_display_label(block)}（内部编号 {block['block_id']}，{block['category']}）"
        for block in blocks
    ]


def _format_ref_range(refs: list[str]) -> str:
    if not refs:
        return "none"
    if len(refs) == 1:
        return refs[0]
    return f"{refs[0]}-{refs[-1]} ({len(refs)} refs)"


def _collect_open_questions(blocks: list[dict[str, Any]]) -> list[str]:
    values: list[str] = []
    for block in blocks:
        for question in block.get("open_questions", []):
            if question not in values:
                values.append(question)
    return values


def _render_overview_html(overview: dict[str, Any]) -> str:
    block_cards = []
    for index, block in enumerate(_sorted_block_entries(overview["function_blocks"]), start=1):
        block_id = block["block_id"]
        detail_href = f"details/{_attr(block_id)}-detail.html"
        sort_label = block.get("sort_id") or f"{index:02d}"
        display_label = _block_display_label(block)
        block_cards.append(
            f"""
            <article class="block-card">
              <p class="module-index">排序 {_h(sort_label)} · 内部编号 {_h(block_id)}</p>
              <h2><a href="{detail_href}">{_h(display_label)}</a></h2>
              <p class="responsibility">{_h(block["responsibility"])}</p>
              {_render_impact_html(block.get("impact_files", {}))}
              <a class="detail-link" href="{detail_href}">查看模块详情</a>
            </article>
            """
        )
    return _html_page(
        title=str(overview["objective"]),
        body=f"""
        <header class="hero">
          <p class="eyebrow">需求影响概览</p>
          <h1>{_h(overview["objective"])}</h1>
          <p>来源文档：{_h(overview.get("source_name", ""))}</p>
          <p>以下内容基于需求文档整理，用于快速了解功能范围、模块职责和可能涉及的系统。</p>
        </header>
        <main>
          <section class="summary">
            <h2>功能模块</h2>
            <p>当前共整理出 {len(overview["function_blocks"])} 个功能模块。点击模块详情可查看该模块的概要说明和对应需求原文；完成细粒度分析后，同一页面会更新为详细拆解结果。</p>
          </section>
          <section class="block-grid">
            {''.join(block_cards)}
          </section>
        </main>
        """,
    )


def _render_detail_placeholder_html(block: dict[str, Any]) -> str:
    return _html_page(
        title=f"{_block_display_label(block)} - 模块详情",
        body=_render_block_body_html(block, show_detail_notice=True, nav_prefix="../"),
    )


def _render_detail_html(detail: dict[str, Any], block: dict[str, Any]) -> str:
    analysis_sections, unused_slices = _render_analysis_sections_html(
        detail.get("analysis_sections", []),
        detail.get("implementation_slices", []),
        block,
    )
    extra_slices = ""
    if unused_slices:
        extra_slices = f"""
        <section>
          <h2>其他实施拆解</h2>
          {''.join(_render_implementation_slice_html(item) for item in unused_slices)}
        </section>
        """
    tests = [item.get("title", "") for item in detail.get("test_slices", [])]
    display_label = _block_display_label(block)
    return _html_page(
        title=f"{display_label} - 详细拆解",
        body=f"""
        <nav class="top-nav"><a href="../overview.html">返回需求概览</a></nav>
        <header class="detail-header">
          <p class="eyebrow">模块详细拆解</p>
          <h1>{_h(display_label)}</h1>
          <p class="technical-id">内部编号：{_h(detail.get("block_id") or block.get("block_id", ""))}</p>
          <p>{_h(detail.get("confirmed_responsibility", ""))}</p>
        </header>
        <main>
          <section>
            <h2>可能涉及范围</h2>
            {_render_impact_html(block.get("impact_files", {}))}
          </section>
          {analysis_sections}
          {extra_slices}
          {_render_confirmation_questions_html(detail.get("open_questions", []))}
          {_render_notes_html("验证重点", tests, section=True)}
        </main>
        """,
    )


def _render_analysis_sections_html(
    sections: list[dict[str, Any]],
    implementation_slices: list[dict[str, Any]],
    block: dict[str, Any],
) -> tuple[str, list[dict[str, Any]]]:
    if not sections:
        return "", implementation_slices
    slices_by_title = {str(item.get("title", "")).strip(): item for item in implementation_slices}
    used_titles: set[str] = set()
    rendered = []
    section_count = len(sections)
    for section_index, section in enumerate(sections):
        title = str(section.get("title", "")).strip()
        implementation = slices_by_title.get(title)
        if implementation:
            used_titles.add(title)
        rendered.append(
            f"""
            <article class="analysis-section">
              <p class="status">{_h(section.get("status", ""))}</p>
              <h3>{_h(section.get("title", ""))}</h3>
              <div class="analysis-grid">
                {_render_analysis_panel_html("目标实现方式", section.get("target_implementation", []))}
                {_render_analysis_panel_html("当前进展", section.get("current_progress", []))}
                {_render_analysis_panel_html("差距检查", section.get("gap_checks", []))}
              </div>
              {_render_implementation_panel_html(implementation)}
              <div class="analysis-meta-grid">
                {_render_notes_html("建议动作", section.get("suggested_actions", []))}
                {_render_notes_html("证据文件", section.get("evidence_files", []))}
              </div>
              {_render_section_source_details_html(section, block, section_index, section_count)}
            </article>
            """
        )
    unused_slices = [item for item in implementation_slices if str(item.get("title", "")).strip() not in used_titles]
    return f"""
    <section>
      <h2>需求实现方式、进展检查与实施拆解</h2>
      {''.join(rendered)}
    </section>
    """, unused_slices


def _render_analysis_panel_html(title: str, items: list[Any]) -> str:
    cleaned = _clean_items(items)
    if not cleaned:
        content = "<p class=\"muted\">待补充。</p>"
    else:
        content = "<ul>" + "".join(f"<li>{_h(_display_text(item))}</li>" for item in cleaned) + "</ul>"
    return f"""
    <div class="analysis-panel">
      <h4>{_h(title)}</h4>
      {content}
    </div>
    """


def _render_implementation_panel_html(item: dict[str, Any] | None) -> str:
    if not item:
        return _render_analysis_panel_html("实施拆解", [])
    files = item.get("files", {})
    return f"""
    <div class="analysis-panel implementation-panel">
      <h4>实施拆解</h4>
      <p>{_h(item.get("acceptance", ""))}</p>
      {_render_notes_html("优先确认", files.get("inspect_first", []))}
      {_render_notes_html("涉及职责", files.get("roles", []))}
      {_render_steps_html(item.get("steps", []))}
    </div>
    """


def _render_implementation_slice_html(item: dict[str, Any]) -> str:
    files = item.get("files", {})
    return f"""
    <article class="slice">
      <h3>{_h(item.get("title", ""))}</h3>
      <p>{_h(item.get("acceptance", ""))}</p>
      {_render_notes_html("优先确认", files.get("inspect_first", []))}
      {_render_notes_html("涉及职责", files.get("roles", []))}
      {_render_steps_html(item.get("steps", []))}
    </article>
    """


def _render_confirmation_questions_html(items: list[Any]) -> str:
    cleaned = [item for item in items if item or (isinstance(item, str) and item.strip())]
    if not cleaned:
        return ""
    cards = []
    for index, item in enumerate(cleaned, start=1):
        cards.append(_render_confirmation_question_card_html(index, item))
    return f"""
    <section>
      <h2>待确认点</h2>
      <p class="muted">这些问题会影响需求口径、数据结构或流程走向。细粒度报告确认前应按顺序询问用户；用户跳过时按推荐方案继续。</p>
      <div class="question-list">
        {''.join(cards)}
      </div>
    </section>
    """


def _render_confirmation_question_card_html(index: int, item: Any) -> str:
    if isinstance(item, dict):
        question = item.get("question") or item.get("title") or item.get("text") or ""
        impact = item.get("impact") or item.get("reason") or item.get("why") or ""
        recommendation = item.get("recommendation") or item.get("recommended_answer") or item.get("default_answer") or ""
        if not recommendation:
            recommendation = "未填写推荐方案；询问用户时需要先补充推荐口径。"
        options = _clean_items(item.get("options", []))
        confirmation_type = _confirmation_type_label(item.get("type") or item.get("category") or "")
        confirmed_answer = item.get("confirmed_answer") or item.get("decision") or ""
    else:
        question = _display_text(item)
        impact = ""
        recommendation = "沿用当前细粒度报告中的保守实现口径；如会影响范围，先按最小可闭环方案处理。"
        options = []
        confirmation_type = ""
        confirmed_answer = ""
    options_html = _render_notes_html("可选方案", options) if options else ""
    type_html = f"<p class=\"question-type\">{_h(confirmation_type)}</p>" if confirmation_type else ""
    impact_html = f"<p><strong>影响：</strong>{_h(impact)}</p>" if impact else ""
    confirmed_html = f"<p class=\"confirmed-answer\"><strong>确认结论：</strong>{_h(confirmed_answer)}</p>" if confirmed_answer else ""
    return f"""
    <article class="question-card">
      <div class="question-head">
        <span>{index}</span>
        {type_html}
      </div>
      <h3>{_h(question)}</h3>
      {impact_html}
      <p><strong>推荐方案：</strong>{_h(recommendation)}</p>
      <p><strong>跳过处理：</strong>按推荐方案继续，并在报告中记录为默认确认口径。</p>
      {confirmed_html}
      {options_html}
    </article>
    """


def _confirmation_type_label(value: Any) -> str:
    labels = {
        "requirement-ambiguity": "需求歧义",
        "data-contract": "数据结构",
        "flow-transition": "流程流转",
        "scope-decision": "范围决策",
        "resource-risk": "资源风险",
    }
    key = str(value or "").strip()
    return labels.get(key, key)


def _render_section_source_details_html(
    section: dict[str, Any],
    block: dict[str, Any],
    section_index: int,
    section_count: int,
) -> str:
    source_items = block.get("source_excerpt", {}).get("items", [])
    refs = _safe_expand_source_refs(section.get("source_refs", []))
    if refs:
        ref_set = set(refs)
        source_items = [item for item in source_items if item.get("ref") in ref_set]
    elif source_items and section_count > 1:
        chunk_size = max(1, (len(source_items) + section_count - 1) // section_count)
        start = section_index * chunk_size
        source_items = source_items[start : start + chunk_size]
    return f"""
    <details class="source-fold">
      <summary>需求原文摘录</summary>
      {_render_source_excerpt_html(source_items)}
    </details>
    """


def _safe_expand_source_refs(source_refs: list[Any]) -> list[str]:
    values = [value for value in source_refs if isinstance(value, str)]
    if not values:
        return []
    try:
        return _expand_source_refs(values)
    except SystemExit:
        return values


def _render_block_body_html(
    block: dict[str, Any],
    *,
    show_detail_notice: bool,
    nav_prefix: str,
    include_nav: bool = True,
) -> str:
    source_excerpt = _render_source_excerpt_html(block.get("source_excerpt", {}).get("items", []))
    source_summary = _render_source_summary_html(block)
    coarse_design = _render_coarse_design_html(block)
    notice = ""
    if show_detail_notice:
        notice = "<p class=\"notice\">当前为概要分析，详细拆解将在后续分析完成后补充到本页面。</p>"
    nav = f"<nav class=\"top-nav\"><a href=\"{_attr(nav_prefix)}overview.html\">返回需求概览</a></nav>" if include_nav else ""
    return f"""
    {nav}
    <header class="detail-header">
      <p class="eyebrow">模块详情</p>
      <h1>{_h(_block_display_label(block))}</h1>
      <p class="technical-id">内部编号：{_h(block.get("block_id", ""))}</p>
      <p>{_h(block.get("responsibility", ""))}</p>
      {notice}
    </header>
    <main>
      <section>
        <h2>可能涉及范围</h2>
        {_render_impact_html(block.get("impact_files", {}))}
      </section>
      <section>
        <h2>粗略需求设计分析</h2>
        {coarse_design}
      </section>
      <section>
        <h2>需求摘要</h2>
        {source_summary}
      </section>
      <section>
        <h2>需求原文摘录</h2>
        {source_excerpt}
      </section>
    </main>
    """


def _render_coarse_design_html(block: dict[str, Any]) -> str:
    design = block.get("coarse_design") or {}
    if isinstance(design, dict) and any(_clean_items(design.get(key, [])) for key in ["main_flow", "key_states", "data_dependencies", "implementation_notes"]):
        return f"""
        <div class="analysis-grid">
          {_render_analysis_panel_html("功能流程", design.get("main_flow", []))}
          {_render_analysis_panel_html("关键状态", design.get("key_states", []))}
          {_render_analysis_panel_html("数据依赖", design.get("data_dependencies", []))}
          {_render_analysis_panel_html("实现关注", design.get("implementation_notes", []))}
        </div>
        """
    fallback = [
        block.get("responsibility", ""),
        *(block.get("risk_notes", []) or []),
        *(block.get("open_questions", []) or []),
    ]
    cleaned = _clean_items(fallback)
    if not cleaned:
        return "<p class=\"muted\">暂无粗略设计分析。细粒度分析前应先补充该模块的功能流程、关键状态和数据依赖理解。</p>"
    return _render_analysis_panel_html("概要理解", cleaned)


def _render_source_summary_html(block: dict[str, Any]) -> str:
    summary = _clean_items(block.get("source_summary", []))
    if summary:
        return "<ul>" + "".join(f"<li>{_h(_display_text(item))}</li>" for item in summary) + "</ul>"
    items = []
    for item in block.get("source_excerpt", {}).get("items", []):
        text = _clean_source_text(item.get("text", ""))
        if not text or _same_source_text(text, item.get("heading", "")) or _is_low_signal_source_text(text):
            continue
        items.append(text)
    if not items:
        return "<p class=\"muted\">暂无可展示的需求摘要。</p>"
    grouped = _combine_source_summary_items(items)
    return "<ul>" + "".join(f"<li>{_h(text)}</li>" for text in grouped[:12]) + "</ul>"


def _combine_source_summary_items(items: list[str]) -> list[str]:
    result: list[str] = []
    index = 0
    short_labels = {"未结婚时", "确定“未婚妻”后", "完成婚礼筹划后", "达到预约的婚礼时间", "未完成婚礼筹划时", "恢复条件", "模型", "名称", "称号"}
    while index < len(items):
        text = items[index]
        if (text in short_labels or len(text) <= 12) and index + 1 < len(items):
            next_text = items[index + 1]
            if len(next_text) <= 80:
                result.append(f"{text}：{next_text}")
                index += 2
                continue
        result.append(text)
        index += 1
    return result


def _render_source_excerpt_html(items: list[dict[str, Any]]) -> str:
    groups: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    seen_by_heading: dict[str, set[str]] = {}
    for item in items:
        heading = _clean_source_text(item.get("heading", "")) or "需求内容"
        text = _clean_source_text(item.get("text", ""))
        if not text or _same_source_text(text, heading) or _is_low_signal_source_text(text):
            continue
        if current is None or current["heading"] != heading:
            current = {"heading": heading, "paragraphs": []}
            groups.append(current)
        seen = seen_by_heading.setdefault(heading, set())
        if text in seen:
            continue
        current["paragraphs"].append(text)
        seen.add(text)
    if not groups:
        return "<p class=\"muted\">暂无可展示的原文内容。</p>"
    rendered = []
    for group in groups:
        paragraphs = "".join(f"<p>{_h(text)}</p>" for text in group["paragraphs"])
        rendered.append(
            f"""
            <article class="source-group">
              <h3>{_h(group["heading"])}</h3>
              <div class="source-body">{paragraphs}</div>
            </article>
            """
        )
    return "".join(rendered)


def _clean_source_text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip())


def _same_source_text(left: str, right: str) -> bool:
    return left.strip(" #\t") == right.strip(" #\t")


def _is_low_signal_source_text(text: str) -> bool:
    value = text.strip(" #\t")
    if re.fullmatch(r"\d{1,3}", value):
        return True
    return value in {"编号", "名称", "具体逻辑", "基础规则"}


def _render_impact_html(impact: dict[str, Any]) -> str:
    groups = [
        ("主要涉及", impact.get("likely", [])),
        ("可能关联", impact.get("possible", [])),
        ("待确认归属", impact.get("unknown_roles", [])),
    ]
    rendered = [_render_notes_html(title, items) for title, items in groups if _clean_items(items)]
    if not rendered:
        return "<p class=\"muted\">暂无明确涉及范围。</p>"
    return f"""
    <div class="impact">
      {''.join(rendered)}
    </div>
    """


def _render_notes_html(title: str, items: list[Any], *, section: bool = False) -> str:
    cleaned = _clean_items(items)
    if not cleaned:
        return ""
    else:
        content = "<ul>" + "".join(f"<li>{_h(_display_text(item))}</li>" for item in cleaned) + "</ul>"
    body = f"<h2>{_h(title)}</h2>{content}" if section else f"<h3>{_h(title)}</h3>{content}"
    return f"<section>{body}</section>" if section else f"<div>{body}</div>"


def _clean_items(items: list[Any]) -> list[str]:
    return [str(item) for item in items if str(item or "").strip()]


def _block_display_label(block: dict[str, Any]) -> str:
    title = str(block.get("title") or "").strip()
    if not title:
        return f"功能块-{block.get('block_id', '未命名')}"
    if title.startswith("功能块-"):
        return title
    return f"功能块-{title}"


def _display_text(value: str) -> str:
    return value.replace("owner", "负责人").replace("Owner", "负责人")


def _render_steps_html(steps: list[dict[str, Any]]) -> str:
    if not steps:
        return ""
    items = "".join(
        f"<li>{_h(step.get('description', ''))}</li>"
        for step in steps
    )
    return f"<div><h3>执行步骤</h3><ol>{items}</ol></div>"


def _detail_hint_label(block: dict[str, Any]) -> str:
    hints = block.get("detail_hints", {})
    return "subdivide first" if hints.get("needs_subdivide") else "single detail pass ok"


def _html_page(title: str, body: str) -> str:
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{_h(title)}</title>
  <style>
    :root {{ color-scheme: light; --text: #20242a; --muted: #626b76; --line: #d8dee6; --fill: #f6f8fb; --accent: #235ea7; }}
    * {{ box-sizing: border-box; min-width: 0; }}
    body {{ margin: 0; font-family: "Segoe UI", Arial, sans-serif; color: var(--text); background: #fff; line-height: 1.55; }}
    a {{ color: var(--accent); text-decoration: none; }}
    a:hover {{ text-decoration: underline; }}
    .hero, .detail-header {{ padding: 32px 40px 24px; border-bottom: 1px solid var(--line); background: var(--fill); }}
    main {{ padding: 28px 40px 48px; max-width: 1280px; }}
    h1 {{ margin: 0 0 12px; font-size: 30px; line-height: 1.25; }}
    h2 {{ margin: 0 0 12px; font-size: 20px; }}
    h3 {{ margin: 0 0 8px; font-size: 15px; }}
    p {{ margin: 0 0 12px; }}
    p, li, h1, h2, h3, h4, dd, summary {{ overflow-wrap: anywhere; word-break: break-word; }}
    ul, ol {{ margin: 0 0 12px 20px; padding: 0; }}
    .eyebrow, .muted {{ color: var(--muted); }}
    .eyebrow {{ margin-bottom: 8px; text-transform: uppercase; font-size: 12px; letter-spacing: .08em; }}
    .technical-id {{ color: var(--muted); font-size: 13px; margin-top: -4px; }}
    .summary {{ margin-bottom: 20px; }}
    .block-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 320px), 1fr)); gap: 16px; }}
    .block-card, .slice, .source-group, .meta-grid > div, .analysis-section, .analysis-panel {{ border: 1px solid var(--line); border-radius: 8px; padding: 16px; background: #fff; }}
    .block-head {{ display: flex; justify-content: space-between; gap: 12px; color: var(--muted); font-size: 13px; }}
    .block-card h2 {{ margin-top: 8px; }}
    .responsibility {{ min-height: 48px; }}
    dl {{ margin: 0 0 12px; }}
    dl div {{ display: grid; grid-template-columns: 110px 1fr; gap: 8px; padding: 3px 0; }}
    dt {{ color: var(--muted); }}
    dd {{ margin: 0; }}
    .impact {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 180px), 1fr)); gap: 12px; padding: 12px; background: var(--fill); border-radius: 8px; margin-bottom: 12px; }}
    .analysis-section {{ margin-bottom: 14px; }}
    .analysis-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 260px), 1fr)); gap: 12px; margin: 10px 0 12px; align-items: start; }}
    .analysis-meta-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 260px), 1fr)); gap: 12px; margin-top: 12px; }}
    .analysis-panel {{ background: #fbfcfe; }}
    .analysis-panel h4 {{ margin: 0 0 8px; font-size: 14px; color: var(--accent); }}
    .implementation-panel {{ margin: 12px 0; }}
    .implementation-panel section, .implementation-panel div {{ margin-bottom: 12px; }}
    .question-list {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 300px), 1fr)); gap: 12px; }}
    .question-card {{ border: 1px solid #e2c36a; border-radius: 8px; padding: 16px; background: #fffdf4; }}
    .question-head {{ display: flex; align-items: center; gap: 8px; margin-bottom: 8px; }}
    .question-head span {{ display: inline-flex; align-items: center; justify-content: center; width: 24px; height: 24px; border-radius: 999px; background: #f2d36b; color: #342500; font-weight: 700; }}
    .question-type {{ margin: 0; color: var(--muted); font-size: 12px; }}
    .confirmed-answer {{ padding: 10px 12px; border: 1px solid #9ac18c; border-radius: 8px; background: #f3fbf0; }}
    .status {{ display: inline-block; margin: 0 0 8px; padding: 2px 8px; border: 1px solid var(--line); border-radius: 999px; color: var(--muted); background: var(--fill); font-size: 12px; }}
    .detail-link {{ display: inline-block; margin-top: 4px; font-weight: 600; }}
    .top-nav {{ padding: 16px 40px; border-bottom: 1px solid var(--line); }}
    .notice {{ padding: 12px 14px; border: 1px solid #e2c36a; border-radius: 8px; background: #fff9df; color: #5c4700; }}
    .meta-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; margin-bottom: 24px; }}
    section {{ margin-bottom: 24px; }}
    .source-fold {{ margin-top: 12px; border-top: 1px solid var(--line); padding-top: 12px; }}
    .source-fold summary {{ cursor: pointer; color: var(--accent); font-weight: 600; }}
    .source-fold .source-group {{ margin-top: 12px; }}
    .source-group {{ margin-bottom: 12px; }}
    .source-body p:last-child {{ margin-bottom: 0; }}
    @media (max-width: 720px) {{ .hero, .detail-header, main, .top-nav {{ padding-left: 18px; padding-right: 18px; }} h1 {{ font-size: 24px; }} }}
  </style>
</head>
<body>
{body}
</body>
</html>
"""


def _h(value: Any) -> str:
    return html.escape(str(value or ""), quote=False)


def _attr(value: Any) -> str:
    return html.escape(str(value or ""), quote=True)


def _render_overview_md(overview: dict[str, Any]) -> str:
    lines = [f"# {overview['objective']}", "", "## Function Blocks"]
    for block in overview["function_blocks"]:
        lines.extend(
            [
                "",
                f"### {_block_display_label(block)}",
                f"- Internal block id: {block['block_id']}",
                f"- Category: {block['category']}",
                f"- Secondary concerns: {', '.join(block.get('secondary_concerns', [])) or 'none'}",
                f"- Responsibility: {block['responsibility']}",
                f"- Source refs: {_format_ref_range(block['requirement_refs'])}",
                f"- Detail hint: {'subdivide first' if block.get('detail_hints', {}).get('needs_subdivide') else 'single detail pass ok'}",
                f"- Detail status: {block['detail_status']}",
            ]
        )
        if block["risk_notes"]:
            lines.append(f"- Risks: {'; '.join(block['risk_notes'])}")
    return "\n".join(lines) + "\n"


def _render_block_md(block: dict[str, Any]) -> str:
    lines = [f"# {_block_display_label(block)}", "", f"Internal block id: {block['block_id']}", "", block["responsibility"], "", "## Source Excerpt"]
    for item in block["source_excerpt"]["items"]:
        lines.extend(["", f"### {item['ref']}", item["text"]])
    return "\n".join(lines) + "\n"


def _render_detail_md(detail: dict[str, Any]) -> str:
    detail_label = str(detail.get("title") or "").strip()
    if not detail_label.startswith("功能块-"):
        detail_label = f"功能块-{detail_label or detail['block_id']}"
    lines = [f"# {detail_label}", "", f"Internal block id: {detail['block_id']}", "", detail.get("confirmed_responsibility") or ""]
    if detail.get("analysis_sections"):
        lines.extend(["", "## 需求实现方式与进展检查"])
        for section in detail["analysis_sections"]:
            lines.extend(["", f"### {section.get('title', '')}"])
            for title, key in [
                ("目标实现方式", "target_implementation"),
                ("当前进展", "current_progress"),
                ("差距检查", "gap_checks"),
                ("建议动作", "suggested_actions"),
            ]:
                lines.extend(["", f"#### {title}"])
                items = _clean_items(section.get(key, []))
                if items:
                    lines.extend(f"- {_display_text(item)}" for item in items)
                else:
                    lines.append("- 待补充。")
    if detail.get("open_questions"):
        lines.extend(["", "## 待确认点"])
        for index, item in enumerate(_clean_items(detail.get("open_questions", [])), start=1):
            if isinstance(item, dict):
                question = item.get("question") or item.get("title") or item.get("text") or ""
                impact = item.get("impact") or item.get("reason") or item.get("why") or ""
                recommendation = item.get("recommendation") or item.get("recommended_answer") or item.get("default_answer") or ""
            else:
                question = _display_text(item)
                impact = ""
                recommendation = "沿用当前细粒度报告中的保守实现口径；如会影响范围，先按最小可闭环方案处理。"
            lines.extend(["", f"### {index}. {question}"])
            if impact:
                lines.append(f"- 影响：{impact}")
            lines.append(f"- 推荐方案：{recommendation or '询问用户时需要先补充推荐口径。'}")
            lines.append("- 跳过处理：按推荐方案继续，并在报告中记录为默认确认口径。")
    lines.append("")
    lines.append("## Implementation Slices")
    for item in detail["implementation_slices"]:
        lines.extend(["", f"### {item['title']}", f"- Acceptance: {item['acceptance']}"])
    return "\n".join(lines) + "\n"


def _render_source_md(source_index: dict[str, Any]) -> str:
    lines = [
        f"# {source_index.get('objective') or 'Requirement Source'}",
        "",
        f"- Source: {source_index.get('source_name')}",
        f"- Units: {source_index.get('total_units')}",
        "",
        "## Source Units",
    ]
    current_heading = None
    for unit in source_index.get("units", []):
        heading = unit.get("heading") or ""
        if heading and heading != current_heading:
            lines.extend(["", f"### {heading}"])
            current_heading = heading
        lines.extend(["", f"#### {unit.get('ref')}", unit.get("text", "")])
    return "\n".join(lines) + "\n"


def _read_optional_text(value: str | None, file_path: str | None) -> str:
    if value and file_path:
        raise SystemExit("Provide objective by argument or file, not both.")
    if file_path:
        return Path(file_path).read_text(encoding="utf-8-sig").strip()
    return (value or "").strip()


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _print_json(payload: dict[str, Any]) -> None:
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if hasattr(sys.stdout, "buffer"):
        sys.stdout.buffer.write(text.encode("utf-8"))
        sys.stdout.buffer.flush()
    else:
        print(text, end="")


if __name__ == "__main__":
    main()
