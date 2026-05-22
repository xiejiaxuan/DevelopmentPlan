"""Command line interface for task-plan."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

_current_dir = Path(__file__).resolve().parent
_project_root = _current_dir.parents[2]
sys.path.insert(0, str(_current_dir))
sys.path.insert(0, str(_project_root / "tools"))
sys.path.insert(0, str(_project_root / "skills" / "task-manager" / "src"))

from planner import Planner
from planning.llm_pipeline import AgentILRequiredError, delivery_template_catalog


def build_planner(args) -> Planner:
    return Planner(project_path=args.project_path, db_path=args.db_path)


def emit_json(payload: dict, output_path: str | None = None) -> None:
    rendered = json.dumps(payload, ensure_ascii=False, indent=2)
    if output_path:
        _write_utf8_no_bom(Path(output_path), rendered + "\n")
    if hasattr(sys.stdout, "buffer"):
        sys.stdout.buffer.write((rendered + "\n").encode("utf-8"))
        sys.stdout.buffer.flush()
    else:
        print(rendered)


def _write_json_file(payload: dict, output_path: Path) -> None:
    rendered = json.dumps(payload, ensure_ascii=False, indent=2)
    _write_utf8_no_bom(output_path, rendered + "\n")


def _write_utf8_no_bom(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = text.encode("utf-8")
    if data.startswith(b"\xef\xbb\xbf"):
        raise ValueError(f"{path} would be written with a UTF-8 BOM.")
    path.write_bytes(data)


def _check_json_file(path: Path) -> dict:
    result = {"path": str(path), "ok": True, "errors": []}
    data = path.read_bytes()
    if data.startswith(b"\xef\xbb\xbf"):
        result["ok"] = False
        result["errors"].append("utf8_bom")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        result["ok"] = False
        result["errors"].append(f"utf8_decode_error:{exc}")
        return result
    if "\ufffd" in text or "????" in text:
        result["ok"] = False
        result["errors"].append("encoding_pollution")
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        result["ok"] = False
        result["errors"].append(f"json_error:{exc.msg}@{exc.lineno}:{exc.colno}")
        return result
    _validate_il_payload(payload, result)
    return result


def _load_json_bytes(raw: bytes) -> dict:
    for encoding in ("utf-8-sig", "utf-16", "gb18030"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = raw.decode("utf-8", errors="replace")
    if "\ufffd" in text or "????" in text:
        raise ValueError("encoding pollution detected")
    payload = json.loads(text)
    if not isinstance(payload, dict):
        raise ValueError("top-level JSON value must be an object")
    return payload


def _add_check_error(result: dict, error: str) -> None:
    result["ok"] = False
    result["errors"].append(error)


def _validate_il_payload(payload, result: dict) -> None:
    if not isinstance(payload, dict):
        return
    if payload.get("schema_version") == "task-plan.agent-context.v4":
        _validate_agent_context_payload(payload, result)
    elif payload.get("schema_version") == "task-plan.il-input.v1":
        _validate_il_input_payload(payload, result)
    elif payload.get("schema_version") == "task-plan.il.facts.v1" or "selected_templates" in payload:
        _validate_facts_payload(payload, result)
    elif "cleanup" in payload or "insights" in payload:
        _validate_merged_il_payload(payload, result)
    elif "source_summary" in payload or "normalized_requirements" in payload:
        _validate_cleanup_payload(payload, result, "cleanup")
    elif "delivery_templates" in payload:
        _validate_insights_payload(payload, result, "insights")
    elif "block_plan" in payload:
        _validate_synthesized_payload(payload, result)


def _validate_agent_context_payload(payload: dict, result: dict) -> None:
    requirement_input = payload.get("requirement_input", {})
    if isinstance(requirement_input, dict) and requirement_input.get("raw_requirement"):
        _add_check_error(result, "schema_error:agent-context requirement_input.raw_requirement must be omitted")
    if "requirement_ir" in payload:
        _add_check_error(result, "schema_error:agent-context must not embed requirement_ir; use il-input.json")
    il_input = payload.get("il_input")
    if not isinstance(il_input, dict):
        _add_check_error(result, "schema_error:agent-context.il_input must be object")
    else:
        _validate_il_input_payload(il_input, result)


def _validate_il_input_payload(payload: dict, result: dict) -> None:
    if _contains_key(payload, "raw_requirement"):
        _add_check_error(result, "schema_error:il-input must not contain raw_requirement")
    structured = payload.get("structured_requirement")
    if not isinstance(structured, dict):
        _add_check_error(result, "schema_error:il-input.structured_requirement must be object")
        return
    if structured.get("raw_text"):
        _add_check_error(result, "schema_error:il-input structured_requirement.raw_text must be omitted")


def _contains_key(value, key: str) -> bool:
    if isinstance(value, dict):
        return key in value or any(_contains_key(item, key) for item in value.values())
    if isinstance(value, list):
        return any(_contains_key(item, key) for item in value)
    return False


def _contains_marker(value) -> bool:
    if isinstance(value, str):
        lowered = value.lower()
        return (
            "[AI推测]" in value
            or "AI推测" in value
            or "AI猜测" in value
            or "pending-review:" in lowered
        )
    if isinstance(value, list):
        return any(_contains_marker(item) for item in value)
    if isinstance(value, dict):
        return any(_contains_marker(item) for item in value.values())
    return False


def _validate_facts_payload(payload: dict, result: dict) -> None:
    for forbidden in ("cleanup", "noise_removed", "clean_sections", "normalized_requirements", "insights"):
        if forbidden in payload:
            _add_check_error(result, f"schema_error:{forbidden} is not allowed in facts IL")
    for removed in ("il_timing", "diagnostics"):
        if removed in payload:
            _add_check_error(result, f"schema_error:{removed} is not allowed in facts IL")
    if _contains_marker(payload):
        _add_check_error(result, "schema_error:facts IL must not contain AI/pending-review display markers")
    if not isinstance(payload.get("source_summary", {}), dict):
        _add_check_error(result, "schema_error:source_summary must be object")
    _validate_facts_fact_index_and_templates(payload, result)


def _validate_facts_fact_index_and_templates(payload: dict, result: dict) -> None:
    fact_index = payload.get("fact_index")
    if not isinstance(fact_index, dict):
        _add_check_error(result, "schema_error:fact_index must be object")
    else:
        requirements = fact_index.get("requirements", [])
        if not isinstance(requirements, list):
            _add_check_error(result, "schema_error:fact_index.requirements must be array")
        for index, item in enumerate(requirements or []):
            if not isinstance(item, dict):
                _add_check_error(result, f"schema_error:fact_index.requirements[{index}] must be object")
                continue
            if not str(item.get("req_id", "")).strip():
                _add_check_error(result, f"schema_error:fact_index.requirements[{index}].req_id missing")
            if not str(item.get("text", "")).strip():
                _add_check_error(result, f"schema_error:fact_index.requirements[{index}].text missing")
    templates = payload.get("selected_templates")
    if not isinstance(templates, list):
        _add_check_error(result, "schema_error:selected_templates must be array")
        return
    if not templates:
        _add_check_error(result, "schema_error:selected_templates must not be empty")
    allowed_types = {item["template_type"] for item in delivery_template_catalog()}
    for index, item in enumerate(templates):
        if not isinstance(item, dict):
            _add_check_error(result, f"schema_error:selected_templates[{index}] must be object")
            continue
        for required in ("template_id", "template_type", "name", "scope_refs", "required_file_roles"):
            if required not in item:
                _add_check_error(result, f"schema_error:selected_templates[{index}].{required} missing")
        template_type = str(item.get("template_type", "")).strip()
        if template_type and template_type not in allowed_types:
            _add_check_error(result, f"schema_error:selected_templates[{index}].template_type unknown")
        for field in (
            "scope_refs",
            "ui_refs",
            "state_refs",
            "variable_refs",
            "redpoint_refs",
            "legacy_refs",
            "protocol_refs",
            "config_refs",
            "required_file_roles",
            "file_name_hints",
            "risks",
            "questions",
            "acceptance_hints",
        ):
            if field in item and not isinstance(item.get(field), list):
                _add_check_error(result, f"schema_error:selected_templates[{index}].{field} must be array")


def _validate_merged_il_payload(payload: dict, result: dict) -> None:
    cleanup = payload.get("cleanup")
    insights = payload.get("insights")
    if not isinstance(cleanup, dict):
        _add_check_error(result, "schema_error:cleanup must be object")
    else:
        _validate_cleanup_payload(cleanup, result, "cleanup")
    if not isinstance(insights, dict):
        _add_check_error(result, "schema_error:insights must be object")
    else:
        _validate_insights_payload(insights, result, "insights")


def _validate_cleanup_payload(payload: dict, result: dict, prefix: str) -> None:
    for field in ("noise_removed", "clean_sections", "normalized_requirements", "open_reference_gaps"):
        if field in payload and not isinstance(payload.get(field), list):
            _add_check_error(result, f"schema_error:{prefix}.{field} must be array")
    for index, item in enumerate(payload.get("noise_removed", []) or []):
        if not isinstance(item, dict):
            _add_check_error(result, f"schema_error:{prefix}.noise_removed[{index}] must be object")
            continue
        for required in ("kind", "text", "reason"):
            if required not in item:
                _add_check_error(result, f"schema_error:{prefix}.noise_removed[{index}].{required} missing")
    for index, item in enumerate(payload.get("normalized_requirements", []) or []):
        if not isinstance(item, dict):
            _add_check_error(result, f"schema_error:{prefix}.normalized_requirements[{index}] must be object")
            continue
        if not str(item.get("req_id", "")).strip():
            _add_check_error(result, f"schema_error:{prefix}.normalized_requirements[{index}].req_id missing")
        if not str(item.get("raw_text", "")).strip():
            _add_check_error(result, f"schema_error:{prefix}.normalized_requirements[{index}].raw_text missing")


def _validate_insights_payload(payload: dict, result: dict, prefix: str) -> None:
    templates = payload.get("delivery_templates")
    if not isinstance(templates, list):
        _add_check_error(result, f"schema_error:{prefix}.delivery_templates must be array")
        return
    if not templates:
        _add_check_error(result, f"schema_error:{prefix}.delivery_templates must not be empty")
    for index, item in enumerate(templates):
        if not isinstance(item, dict):
            _add_check_error(result, f"schema_error:{prefix}.delivery_templates[{index}] must be object")
            continue
        for required in ("template_id", "name", "scope_refs", "required_file_roles"):
            if required not in item:
                _add_check_error(result, f"schema_error:{prefix}.delivery_templates[{index}].{required} missing")
        for field in ("scope_refs", "required_file_roles", "file_name_hints", "risk_hints", "question_hints", "acceptance_hints"):
            if field in item and not isinstance(item.get(field), list):
                _add_check_error(result, f"schema_error:{prefix}.delivery_templates[{index}].{field} must be array")


def _validate_synthesized_payload(payload: dict, result: dict) -> None:
    blocks = payload.get("block_plan")
    if not isinstance(blocks, list):
        _add_check_error(result, "schema_error:block_plan must be array")
        return
    if not blocks:
        _add_check_error(result, "schema_error:block_plan must not be empty")
    for block_index, block in enumerate(blocks):
        if not isinstance(block, dict):
            _add_check_error(result, f"schema_error:block_plan[{block_index}] must be object")
            continue
        file_changes = block.get("file_changes", [])
        if file_changes is None:
            file_changes = []
        if not isinstance(file_changes, list):
            _add_check_error(result, f"schema_error:block_plan[{block_index}].file_changes must be array")
            continue
        for file_index, item in enumerate(file_changes):
            if not isinstance(item, dict):
                _add_check_error(result, f"schema_error:block_plan[{block_index}].file_changes[{file_index}] must be object")
                continue
            if not str(item.get("path", "")).strip():
                _add_check_error(result, f"schema_error:block_plan[{block_index}].file_changes[{file_index}].path missing")


def _facts_to_cleanup_output(facts: dict) -> dict:
    fact_index = facts.get("fact_index", {}) if isinstance(facts.get("fact_index"), dict) else {}
    normalized_requirements = []
    for index, item in enumerate(fact_index.get("requirements", []) or []):
        if not isinstance(item, dict):
            continue
        req_id = str(item.get("req_id") or f"REQ-{index + 1:03d}").strip()
        text = str(item.get("text") or item.get("raw_text") or "").strip()
        if not text:
            continue
        normalized_requirements.append(
            {
                "req_id": req_id,
                "section_id": str(item.get("section_id", "")).strip(),
                "raw_text": text,
                "source_refs": list(item.get("source_refs", []) or item.get("requirement_refs", []) or []),
            }
        )
    return {
        "source_summary": dict(facts.get("source_summary", {}) or {}),
        "noise_removed": [],
        "referenced_documents": [],
        "clean_sections": [],
        "normalized_requirements": normalized_requirements,
        "open_reference_gaps": list(facts.get("open_reference_gaps", []) or []),
    }


def _facts_to_insights_output(facts: dict) -> dict:
    fact_index = facts.get("fact_index", {}) if isinstance(facts.get("fact_index"), dict) else {}

    def _copy_items(name: str) -> list:
        return [dict(item) for item in fact_index.get(name, []) or [] if isinstance(item, dict)]

    return {
        "state_candidates": _copy_items("states"),
        "variable_candidates": _copy_items("variables"),
        "redpoint_candidates": _copy_items("redpoints"),
        "legacy_impact_candidates": _copy_items("legacy_touchpoints"),
        "ui_unit_candidates": _copy_items("ui_units"),
        "feature_unit_candidates": _copy_items("feature_units"),
        "protocol_candidates": _copy_items("protocols"),
        "config_candidates": _copy_items("configs"),
        "delivery_templates": [dict(item) for item in facts.get("selected_templates", []) or [] if isinstance(item, dict)],
    }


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


def resolve_objective(args) -> str:
    file_path = getattr(args, "objective_file", None)
    from_stdin = getattr(args, "objective_stdin", False)
    objective = getattr(args, "objective", None)
    sources = [source for source in (objective is not None, file_path is not None, from_stdin) if source]
    if len(sources) > 1:
        raise SystemExit("objective can only be provided by one of argument, --objective-file, or --objective-stdin.")
    if file_path:
        return _read_text_file(file_path)
    if from_stdin:
        return _read_stdin_text()
    if objective is None:
        raise SystemExit("Missing objective. Provide it as an argument, --objective-file, or --objective-stdin.")
    return objective


def common_kwargs(args) -> dict:
    source_type = args.source_type
    if args.document_path:
        source_type = "document"
    raw_requirement = args.raw_requirement
    if getattr(args, "raw_requirement_file", None):
        if raw_requirement is not None:
            raise SystemExit("raw requirement can only be provided by one of --raw-requirement or --raw-requirement-file.")
        raw_requirement = _read_text_file(args.raw_requirement_file)
    return {
        "source_type": source_type,
        "title": args.title,
        "ticket": args.ticket,
        "reference": args.reference or args.document_path,
        "raw_requirement": raw_requirement,
        "business_goal": args.business_goal,
        "constraints": list(args.constraints or []),
        "acceptance_signals": list(args.acceptance_signals or []),
        "unknowns": list(args.unknowns or []),
    }


def cmd_analyze(args):
    result = build_planner(args).analyze(resolve_objective(args))
    emit_json(result.to_dict())


def cmd_scope(args):
    try:
        plan = build_planner(args).create_scope_plan(resolve_objective(args), **common_kwargs(args))
    except AgentILRequiredError as exc:
        emit_json({"success": False, "message": str(exc)})
        raise SystemExit(2)
    emit_json({"plan": plan.to_markdown()})


def cmd_scope_save(args):
    planner = build_planner(args)
    try:
        plan = planner.create_scope_plan(resolve_objective(args), **common_kwargs(args))
    except AgentILRequiredError as exc:
        emit_json({"success": False, "message": str(exc)})
        raise SystemExit(2)
    emit_json(planner.save_scope_plan(plan, output_dir=args.output_dir))


def cmd_extract(args):
    context = build_planner(args).build_agent_context(resolve_objective(args), **common_kwargs(args))
    if args.output:
        output_path = Path(args.output)
        il_input_path = Path(args.il_input_output) if args.il_input_output else output_path.with_name("il-input.json")
        ir_output_path = Path(args.ir_output) if args.ir_output else output_path.with_name("requirement.ir.json")
        _write_json_file(context["il_input"], il_input_path)
        _write_json_file(context["il_input"]["structured_requirement"], ir_output_path)
    emit_json(context, output_path=args.output)


def cmd_materialize(args):
    planner = build_planner(args)
    if args.facts_json:
        facts_output = json.loads(Path(args.facts_json).read_text(encoding="utf-8"))
        cleanup_output = _facts_to_cleanup_output(facts_output)
        insights_output = _facts_to_insights_output(facts_output)
    elif args.il_json:
        il_output = json.loads(Path(args.il_json).read_text(encoding="utf-8"))
        cleanup_output = dict(il_output.get("cleanup", {}))
        insights_output = dict(il_output.get("insights", {}))
    else:
        if not args.cleanup_json or not args.insights_json:
            raise SystemExit("Provide --facts-json, --il-json, or both --cleanup-json and --insights-json.")
        cleanup_output = json.loads(Path(args.cleanup_json).read_text(encoding="utf-8"))
        insights_output = json.loads(Path(args.insights_json).read_text(encoding="utf-8"))
    synthesized_output = json.loads(Path(args.synthesized_json).read_text(encoding="utf-8"))
    plan = planner.create_scope_plan_from_agent_outputs(
        resolve_objective(args),
        cleanup_output=cleanup_output,
        insights_output=insights_output,
        synthesized_output=synthesized_output,
        **common_kwargs(args),
    )
    emit_json(planner.save_scope_plan(plan, output_dir=args.output_dir))


def cmd_check_il(args):
    results = [_check_json_file(Path(path)) for path in args.files]
    ok = all(item["ok"] for item in results)
    emit_json({"ok": ok, "results": results})
    if not ok:
        raise SystemExit(2)


def cmd_write_json(args):
    try:
        if args.input_json:
            payload = _load_json_bytes(Path(args.input_json).read_bytes())
        else:
            payload = _load_json_bytes(sys.stdin.buffer.read())
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        emit_json({"ok": False, "error": str(exc)})
        raise SystemExit(2)
    rendered = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    try:
        _write_utf8_no_bom(Path(args.output), rendered)
    except ValueError as exc:
        emit_json({"ok": False, "error": str(exc)})
        raise SystemExit(2)
    check = _check_json_file(Path(args.output))
    emit_json({"ok": check["ok"], "output": str(Path(args.output)), "check": check})
    if not check["ok"]:
        raise SystemExit(2)


def cmd_render(args):
    planner = build_planner(args)
    plan = planner.load_scope_plan(args.plan_json)
    validation = planner.validate_scope_plan(plan)
    if args.strict and not validation["valid"]:
        emit_json({"validation": validation, "paths": {}})
        raise SystemExit(2)
    paths = planner.save_scope_plan(plan, output_dir=args.output_dir)
    emit_json({"validation": validation, "paths": paths})


def cmd_confirm(args):
    planner = build_planner(args)
    plan, paths = planner.confirm_scope_plan(args.plan_json, save=True)
    emit_json(
        {
            "objective": plan.objective,
            "stage": plan.stage,
            "confirmed": plan.confirmed,
            "subtask_count": len(plan.subtasks),
            "total_steps": plan.total_steps,
            "paths": paths,
        }
    )


def cmd_validate(args):
    planner = build_planner(args)
    plan = planner.load_scope_plan(args.plan_json)
    emit_json(planner.validate_scope_plan(plan))


def cmd_apply(args):
    try:
        result = build_planner(args).apply_plan(args.plan_json, project=args.project)
    except ValueError as exc:
        emit_json({"success": False, "message": str(exc)})
        raise SystemExit(2)
    emit_json(
        {
            "task_id": result["task_id"],
            "complexity": result["complexity"],
            "subtask_count": result["subtask_count"],
            "total_steps": result["total_steps"],
            "plan_state_path": result["plan_state_path"],
        }
    )


def cmd_plan(args):
    try:
        result = build_planner(args).plan(resolve_objective(args), project=args.project, **common_kwargs(args))
    except AgentILRequiredError as exc:
        emit_json({"success": False, "message": str(exc)})
        raise SystemExit(2)
    emit_json(result)


def cmd_plan_legacy(args):
    result = build_planner(args).legacy_plan(resolve_objective(args), project=args.project, **common_kwargs(args))
    emit_json(
        {
            "complexity": result["complexity"],
            "stage": result["plan"].stage,
            "confirmed": result["plan"].confirmed,
            "requires_review": result["requires_review"],
            "message": result["message"],
            "plan_paths": result["plan_paths"],
            "plan": result["plan"].to_markdown(),
            "legacy": True,
        }
    )


def add_common_plan_args(parser):
    parser.add_argument("--source-type", default="natural_language", help="Requirement source type")
    parser.add_argument("--title", help="Requirement title")
    parser.add_argument("--ticket", help="Ticket id")
    parser.add_argument("--reference", help="Reference link or file path")
    parser.add_argument("--document-path", help="Document path; same as --source-type document --reference <path>")
    parser.add_argument("--raw-requirement", help="Inline raw requirement text")
    parser.add_argument("--raw-requirement-file", help="Read raw requirement text from a UTF-8 file")
    parser.add_argument("--business-goal", help="Business goal")
    parser.add_argument("--constraints", action="append", help="Constraint item; repeatable")
    parser.add_argument("--acceptance-signals", action="append", help="Acceptance signal; repeatable")
    parser.add_argument("--unknowns", action="append", help="Open question; repeatable")


def add_objective_arg(parser):
    parser.add_argument("objective", nargs="?", help="Planning objective")
    parser.add_argument("--objective-file", help="Read objective from a UTF-8 file")
    parser.add_argument("--objective-stdin", action="store_true", help="Read objective bytes from stdin")


def main():
    parser = argparse.ArgumentParser(description="task-plan CLI")
    parser.add_argument("--project-path", default=os.getcwd(), help="Project path")
    parser.add_argument("--db-path", help="task-manager database path")
    sub = parser.add_subparsers(dest="command")

    p = sub.add_parser("analyze", help="Analyze requirement complexity")
    add_objective_arg(p)

    p = sub.add_parser("scope", help="Disabled in script mode; task-plan IL must be executed by the current agent")
    add_objective_arg(p)
    add_common_plan_args(p)

    p = sub.add_parser("scope-save", help="Disabled in script mode; use extract + materialize")
    add_objective_arg(p)
    p.add_argument("--output-dir", help="Output directory")
    add_common_plan_args(p)

    p = sub.add_parser("extract", help="Parse the input layer and emit requirement IR plus agent IL contract")
    add_objective_arg(p)
    p.add_argument("--output", help="Write the agent context JSON to this path")
    p.add_argument("--il-input-output", help="Write the IL-only structured input JSON to this path")
    p.add_argument("--ir-output", help="Write the sanitized requirement IR JSON to this path")
    add_common_plan_args(p)

    p = sub.add_parser("materialize", help="Write plan artifacts from agent-produced IL JSON outputs")
    add_objective_arg(p)
    p.add_argument("--facts-json", help="Facts IL JSON path")
    p.add_argument("--il-json", help="Legacy merged cleanup + insights JSON path")
    p.add_argument("--cleanup-json", help="cleanup_and_enrich JSON path")
    p.add_argument("--insights-json", help="extract_key_insights JSON path")
    p.add_argument("--synthesized-json", required=True, help="synthesize_plan JSON path")
    p.add_argument("--output-dir", help="Output directory")
    add_common_plan_args(p)

    p = sub.add_parser("check-il", help="Validate IL JSON files for UTF-8/no-BOM, JSON syntax, and encoding pollution")
    p.add_argument("files", nargs="+", help="IL JSON files to validate")

    p = sub.add_parser("write-json", help="Normalize JSON to UTF-8 without BOM and reject polluted input")
    p.add_argument("--input-json", help="Input JSON file. Omit to read stdin bytes.")
    p.add_argument("--output", required=True, help="Output JSON path")

    p = sub.add_parser("render", help="Render markdown/html from an existing plan index")
    p.add_argument("plan_json", help="plan.json or plan.index.json path")
    p.add_argument("--output-dir", help="Output directory")
    p.add_argument("--strict", action="store_true", help="Exit non-zero if validation fails")

    p = sub.add_parser("confirm", help="Confirm and decompose SubTasks")
    p.add_argument("plan_json", help="plan.json or plan.index.json path")

    p = sub.add_parser("validate", help="Validate whether a plan is ready for confirmation")
    p.add_argument("plan_json", help="plan.json or plan.index.json path")

    p = sub.add_parser("apply", help="Write a confirmed plan into task-manager")
    p.add_argument("plan_json", help="plan.json or plan.index.json path")
    p.add_argument("--project", "-p", help="Project name")

    p = sub.add_parser("plan", help="Disabled in script mode; use extract + agent IL + materialize")
    add_objective_arg(p)
    p.add_argument("--project", "-p", help="Project name")
    add_common_plan_args(p)

    p = sub.add_parser("plan-legacy", help="Use legacy planner to generate the old review plan")
    add_objective_arg(p)
    p.add_argument("--project", "-p", help="Project name")
    add_common_plan_args(p)

    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        return

    commands = {
        "analyze": cmd_analyze,
        "scope": cmd_scope,
        "scope-save": cmd_scope_save,
        "extract": cmd_extract,
        "materialize": cmd_materialize,
        "check-il": cmd_check_il,
        "write-json": cmd_write_json,
        "render": cmd_render,
        "confirm": cmd_confirm,
        "validate": cmd_validate,
        "apply": cmd_apply,
        "plan": cmd_plan,
        "plan-legacy": cmd_plan_legacy,
    }
    commands[args.command](args)


if __name__ == "__main__":
    main()
