from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SCHEMA_VERSION = "feature-plan.planner-state.v1"
DEFAULT_MAX_ACTIVE_BLOCKS = 3
ALLOWED_BLOCK_STATUS = {"pending", "active", "completed", "blocked"}
ALLOWED_RESULT_STATUS = {"planned", "blocked_missing_evidence"}
REQUIRED_RESULT_FIELDS = {
    "feature_point_id",
    "status",
    "project_evidence_summary",
    "pending_questions",
    "artifact_changes",
    "searched_keywords",
    "read_files_summary",
}


class PlannerStateError(ValueError):
    pass


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def feature_point_ids(output_dir: Path) -> set[str]:
    index_path = output_dir / "feature_point_index.json"
    if index_path.is_file():
        index = load_json(index_path)
        return {str(item.get("id")) for item in index.get("points", []) if item.get("id")}

    ids: set[str] = set()
    for point_path in sorted((output_dir / "feature_points").glob("*.json")):
        point = load_json(point_path)
        point_id = point.get("id")
        if point_id:
            ids.add(str(point_id))
    return ids


def build_state(output_dir: Path, max_active_blocks: int = DEFAULT_MAX_ACTIVE_BLOCKS) -> dict[str, Any]:
    blocks_data = load_json(output_dir / "feature_blocks.json")
    known_points = feature_point_ids(output_dir)
    blocks = []
    for block in blocks_data.get("blocks", []):
        block_id = str(block.get("id") or "")
        if not block_id:
            raise PlannerStateError("feature_blocks.json contains a block without id")
        points = [str(item) for item in block.get("feature_point_ids", [])]
        unknown = sorted(set(points) - known_points)
        if unknown:
            raise PlannerStateError(f"{block_id} references unknown feature points: {', '.join(unknown)}")
        blocks.append(
            {
                "block_id": block_id,
                "planning_status": "pending",
                "planner_agent_id": None,
                "feature_point_ids": points,
                "planned_feature_point_ids": [],
                "blocked_feature_point_ids": [],
                "active_feature_point_id": None,
                "cursor": 0,
            }
        )
    return {
        "schema_version": SCHEMA_VERSION,
        "created_at": now_iso(),
        "updated_at": now_iso(),
        "max_active_blocks": max_active_blocks,
        "active_block_ids": [],
        "blocks": blocks,
    }


def load_state(output_dir: Path) -> dict[str, Any]:
    path = output_dir / "planner_state.json"
    if not path.is_file():
        raise PlannerStateError("planner_state.json does not exist; run init first")
    state = load_json(path)
    if state.get("schema_version") != SCHEMA_VERSION:
        raise PlannerStateError(f"unsupported planner_state.json schema: {state.get('schema_version')}")
    return state


def save_state(output_dir: Path, state: dict[str, Any]) -> None:
    state["updated_at"] = now_iso()
    write_json(output_dir / "planner_state.json", state)


def block_by_id(state: dict[str, Any], block_id: str) -> dict[str, Any]:
    for block in state.get("blocks", []):
        if block.get("block_id") == block_id:
            return block
    raise PlannerStateError(f"unknown block id: {block_id}")


def validate_state_shape(state: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if state.get("schema_version") != SCHEMA_VERSION:
        errors.append("planner_state.json schema_version is invalid")
    max_active = state.get("max_active_blocks")
    if not isinstance(max_active, int) or max_active < 1:
        errors.append("max_active_blocks must be a positive integer")
    active = state.get("active_block_ids")
    if not isinstance(active, list):
        errors.append("active_block_ids must be a list")
        active = []
    elif len(active) > max_active:
        errors.append("active_block_ids exceeds max_active_blocks")
    seen_blocks = set()
    for block in state.get("blocks", []):
        block_id = block.get("block_id")
        if not block_id:
            errors.append("block entry missing block_id")
            continue
        if block_id in seen_blocks:
            errors.append(f"duplicate block_id: {block_id}")
        seen_blocks.add(block_id)
        status = block.get("planning_status")
        if status not in ALLOWED_BLOCK_STATUS:
            errors.append(f"{block_id} has invalid planning_status: {status}")
        points = block.get("feature_point_ids")
        if not isinstance(points, list):
            errors.append(f"{block_id}.feature_point_ids must be a list")
            points = []
        planned = set(block.get("planned_feature_point_ids") or [])
        blocked = set(block.get("blocked_feature_point_ids") or [])
        unknown_done = sorted((planned | blocked) - set(points))
        if unknown_done:
            errors.append(f"{block_id} records unknown completed feature points: {', '.join(unknown_done)}")
        active_point = block.get("active_feature_point_id")
        if active_point and active_point not in points:
            errors.append(f"{block_id}.active_feature_point_id is not in feature_point_ids")
    unknown_active = sorted(set(active) - seen_blocks)
    if unknown_active:
        errors.append(f"active_block_ids contains unknown blocks: {', '.join(unknown_active)}")
    return errors


def activate_block(output_dir: Path, block_id: str, planner_agent_id: str) -> dict[str, Any]:
    state = load_state(output_dir)
    block = block_by_id(state, block_id)
    active = state.setdefault("active_block_ids", [])
    max_active = int(state.get("max_active_blocks") or DEFAULT_MAX_ACTIVE_BLOCKS)
    if block_id not in active and len(active) >= max_active:
        raise PlannerStateError("active block limit reached")
    if block_id not in active:
        active.append(block_id)
    block["planning_status"] = "active"
    block["planner_agent_id"] = planner_agent_id
    save_state(output_dir, state)
    return block


def next_feature(output_dir: Path, block_id: str) -> dict[str, Any]:
    state = load_state(output_dir)
    block = block_by_id(state, block_id)
    completed = set(block.get("planned_feature_point_ids") or []) | set(block.get("blocked_feature_point_ids") or [])
    for fp_id in block.get("feature_point_ids", []):
        if fp_id not in completed:
            block["active_feature_point_id"] = fp_id
            block["planning_status"] = "active"
            save_state(output_dir, state)
            return {"block_id": block_id, "feature_point_id": fp_id}
    block["active_feature_point_id"] = None
    block["planning_status"] = "completed"
    active = state.setdefault("active_block_ids", [])
    if block_id in active:
        active.remove(block_id)
    save_state(output_dir, state)
    return {"block_id": block_id, "feature_point_id": None}


def validate_planner_result(result: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    missing = sorted(REQUIRED_RESULT_FIELDS - set(result))
    if missing:
        errors.append(f"planner result missing fields: {', '.join(missing)}")
    status = result.get("status")
    if status not in ALLOWED_RESULT_STATUS:
        errors.append(f"planner result status is invalid: {status}")
    if status == "planned" and not isinstance(result.get("implementation_draft"), dict):
        errors.append("planned result must include implementation_draft object")
    for field in (
        "project_evidence_summary",
        "pending_questions",
        "artifact_changes",
        "searched_keywords",
        "read_files_summary",
    ):
        if field in result and not isinstance(result.get(field), list):
            errors.append(f"{field} must be a list")
    return errors


def accept_result(output_dir: Path, result_path: Path) -> dict[str, Any]:
    result = load_json(result_path)
    errors = validate_planner_result(result)
    if errors:
        raise PlannerStateError("; ".join(errors))
    fp_id = str(result["feature_point_id"])
    state = load_state(output_dir)
    owner_block = None
    for block in state.get("blocks", []):
        if fp_id in block.get("feature_point_ids", []):
            owner_block = block
            break
    if owner_block is None:
        raise PlannerStateError(f"planner result references unknown feature point: {fp_id}")
    if result["status"] == "planned":
        target = owner_block.setdefault("planned_feature_point_ids", [])
    else:
        target = owner_block.setdefault("blocked_feature_point_ids", [])
    if fp_id not in target:
        target.append(fp_id)
    owner_block["active_feature_point_id"] = None
    save_state(output_dir, state)
    return {"block_id": owner_block["block_id"], "feature_point_id": fp_id, "status": result["status"]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Manage feature-plan block planner state.")
    sub = parser.add_subparsers(dest="command", required=True)

    init = sub.add_parser("init")
    init.add_argument("output_dir", type=Path)
    init.add_argument("--max-active-blocks", type=int, default=DEFAULT_MAX_ACTIVE_BLOCKS)

    validate_cmd = sub.add_parser("validate")
    validate_cmd.add_argument("output_dir", type=Path)

    activate = sub.add_parser("activate-block")
    activate.add_argument("output_dir", type=Path)
    activate.add_argument("block_id")
    activate.add_argument("planner_agent_id")

    next_cmd = sub.add_parser("next-feature")
    next_cmd.add_argument("output_dir", type=Path)
    next_cmd.add_argument("block_id")

    accept = sub.add_parser("accept-result")
    accept.add_argument("output_dir", type=Path)
    accept.add_argument("result_json", type=Path)

    args = parser.parse_args(argv)
    try:
        if args.command == "init":
            state = build_state(args.output_dir, args.max_active_blocks)
            save_state(args.output_dir, state)
            print(args.output_dir / "planner_state.json")
        elif args.command == "validate":
            state = load_state(args.output_dir)
            errors = validate_state_shape(state)
            if errors:
                for error in errors:
                    print(error)
                return 1
            print("planner-state validation passed")
        elif args.command == "activate-block":
            block = activate_block(args.output_dir, args.block_id, args.planner_agent_id)
            print(json.dumps(block, ensure_ascii=False, indent=2))
        elif args.command == "next-feature":
            print(json.dumps(next_feature(args.output_dir, args.block_id), ensure_ascii=False, indent=2))
        elif args.command == "accept-result":
            print(json.dumps(accept_result(args.output_dir, args.result_json), ensure_ascii=False, indent=2))
    except PlannerStateError as exc:
        print(f"planner_state failed: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
