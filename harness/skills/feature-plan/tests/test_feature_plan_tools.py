from __future__ import annotations

import json
from pathlib import Path

from feature_plan_tools.comments import accept_comments, install_assets
from feature_plan_tools.extract_requirements import write_outputs
from feature_plan_tools.planner_state import (
    accept_result,
    build_state,
    next_feature,
    validate_planner_result,
    validate_state_shape,
    write_json as write_planner_json,
)
from feature_plan_tools.split_site import write_site
from feature_plan_tools.validator import validate


def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def make_output(root: Path) -> None:
    write_json(root / "feature_plan.meta.json", {"status": "draft-generated"})
    write_json(
        root / "source_fragments.json",
        {
            "schema_version": "feature-plan.source-fragments.v1",
            "fragments": [
                {
                    "id": "sf-0001",
                    "source": "sample.md",
                    "source_path": ["sample", "1. main"],
                    "paragraph_range": [1, 1],
                    "text": "需求正文",
                    "structure_type": "direct_rule",
                }
            ],
        },
    )
    write_json(
        root / "requirement_points.json",
        {
            "points": [
                {
                    "id": "rp-001",
                    "source_fragment_ids": ["sf-0001"],
                    "text": "需求正文",
                    "structure_type": "direct_rule",
                }
            ],
            "ignored_fragments": [],
        },
    )
    write_json(
        root / "artifact_registry.json",
        {
            "entries": [
                {
                    "artifact_id": "art-shared",
                    "owner_feature_point_id": "fp-other",
                },
                {
                    "artifact_id": "art-own",
                    "owner_feature_point_id": "fp-main",
                },
            ]
        },
    )
    write_json(
        root / "feature_point_index.json",
        {
            "points": [
                {
                    "id": "fp-main",
                    "title": "主功能点",
                    "file": "feature_points/fp-main.json",
                    "block_id": "block-main",
                    "source_requirement_ids": ["rp-001"],
                }
            ]
        },
    )
    write_json(
        root / "feature_dependencies.json",
        {
            "artifacts": [{"artifact_id": "art-shared"}, {"artifact_id": "art-own"}],
            "dependencies": [
                {
                    "feature_point_id": "fp-main",
                    "depends_on_artifact_ids": ["art-shared"],
                }
            ],
        },
    )
    write_json(root / "change_manifest.json", {})
    write_json(
        root / "feature_blocks.json",
        {
            "blocks": [
                {
                    "id": "block-main",
                    "title": "涓诲姛鑳藉潡",
                    "purpose": "鐢ㄤ簬娴嬭瘯",
                    "feature_point_ids": ["fp-main"],
                    "review_summary": "娴嬭瘯",
                    "risk_notes": "",
                }
            ]
        },
    )
    write_json(
        root / "feature_points" / "fp-main.json",
        {
            "id": "fp-main",
            "source_requirement_ids": ["rp-001"],
            "implementation_draft": {
                "feature_kind": "ui",
                "selected_display_aspects": [
                    "manager_data_permission",
                    "refresh_timing",
                    "request_response_sync",
                ],
                "implementation_sections": [
                    {
                        "aspect": "manager_data_permission",
                        "title": "界面对管理器数据的操作权限",
                        "reason": "本功能点需要说明界面是否直接改写管理器缓存，避免本地状态和回包状态不一致。",
                        "content": "界面只读取 cache.orderId 和 cache.status，不直接写缓存；点击操作只发送请求，等待 Msg_OrderInfoRsp 回包后由管理器统一更新。",
                        "target_files": ["Assets/Game/LuaScripts/GUI/Sample/SampleView.lua"],
                        "target_symbols": ["cache.orderId", "cache.status"],
                        "done_when": "界面所有显示状态都来自管理器缓存，按钮点击不会绕过回包直接改状态。",
                        "detail_source": "agent",
                    },
                    {
                        "aspect": "refresh_timing",
                        "title": "界面刷新时机",
                        "reason": "本功能点包含回包驱动的界面刷新，需要让用户看懂哪些时机会刷新列表。",
                        "content": "OnOpen 首次读取缓存刷新；收到 Msg_OrderInfoRsp 后抛事件并刷新列表；状态缺失时保留旧显示并展示待刷新状态。",
                        "target_files": ["Assets/Game/LuaScripts/GUI/Sample/SampleView.lua"],
                        "target_symbols": ["OnOpen", "Refresh", "Msg_OrderInfoRsp"],
                        "done_when": "打开界面和回包到达两个时机都能稳定刷新，缺字段不会清空旧选择。",
                        "detail_source": "agent",
                    },
                    {
                        "aspect": "request_response_sync",
                        "title": "请求和回包同步",
                        "reason": "本功能点需要说明点击后如何等待回包更新缓存。",
                        "content": "按钮回调发送请求并保持当前显示；回包处理读取 orderId 和 status 后写入缓存，再派发事件通知界面刷新。",
                        "target_files": ["Assets/Game/LuaScripts/Logic/Sample/SampleMgr.lua"],
                        "target_symbols": ["Msg_OrderInfoRsp"],
                        "done_when": "请求期间界面不提前改最终状态，成功回包后所有读取方看到一致缓存。",
                        "detail_source": "agent",
                    },
                ],
                "created_artifacts": [
                    {"artifact_id": "art-own", "owner_feature_point_id": "fp-main"}
                ],
                "depends_on": {
                    "artifact_ids": ["art-shared"],
                    "feature_point_ids": ["fp-other"],
                    "reason": "需要读取 fp-other 先定义的 art-shared 协议字段 orderId 和 status 后才能刷新本功能点界面。",
                },
                "file_changes": [
                    {
                        "depends_on_artifacts": ["art-shared"],
                    }
                ],
                "implementation_steps": [
                    {
                        "step_id": "step-01",
                        "detail_source": "agent",
                        "implementation_logic": "读取 orderId 和 status，写入本地缓存，按状态分支触发列表刷新。",
                        "data_contract": "读 Msg.orderId、Msg.status；写 cache.orderId、cache.status。",
                        "callers": "由 Msg_OrderInfoRsp 回包处理函数调用，并被主界面刷新入口读取。",
                        "callees": "调用 EventDispatcher:DispatchClientEvent 和列表面板 Refresh。",
                        "failure_handling": "当 status 缺失或 orderId 为空时保留旧缓存并展示待刷新状态。",
                    }
                ],
            },
        },
    )
    site = root / "reviews" / "site"
    site.mkdir(parents=True)
    (site / "index.html").write_text("<!doctype html><html><head></head><body><main>首页</main></body></html>", encoding="utf-8")


def test_validator_passes_minimal_valid_output(tmp_path: Path) -> None:
    make_output(tmp_path)
    assert validate(tmp_path) == []


def test_validator_requires_subagent_review_for_final_status(tmp_path: Path) -> None:
    make_output(tmp_path)
    write_json(tmp_path / "feature_plan.meta.json", {"status": "review-ready", "review_rounds": 0})
    notes = tmp_path / "reviews" / "review-notes.md"
    notes.parent.mkdir(parents=True, exist_ok=True)
    notes.write_text("当前会话未启动 sub-agent 审查。", encoding="utf-8")

    codes = {issue.code for issue in validate(tmp_path)}
    assert "missing-subagent-review" in codes
    assert "subagent-review-not-run" in codes


def test_validator_catches_self_dependency_without_judging_requirement_mapping(tmp_path: Path) -> None:
    make_output(tmp_path)
    fp_path = tmp_path / "feature_points" / "fp-main.json"
    data = json.loads(fp_path.read_text(encoding="utf-8"))
    data["source_requirement_ids"] = []
    data["implementation_draft"]["depends_on"]["artifact_ids"] = ["art-own"]
    fp_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    codes = {issue.code for issue in validate(tmp_path)}
    assert "uncovered-requirement" not in codes
    assert "self-artifact-dependency" in codes


def test_validator_requires_requirement_source_fragments(tmp_path: Path) -> None:
    make_output(tmp_path)
    data = json.loads((tmp_path / "requirement_points.json").read_text(encoding="utf-8"))
    data["points"][0].pop("source_fragment_ids")
    (tmp_path / "requirement_points.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    codes = {issue.code for issue in validate(tmp_path)}
    assert "missing-source-fragment-reference" in codes
    assert "unresolved-source-fragments" in codes


def test_validator_rejects_old_artifacts(tmp_path: Path) -> None:
    make_output(tmp_path)
    write_json(tmp_path / "feature_plan.meta.json", {"schema_version": "feature-plan.v2"})
    write_json(tmp_path / "derived_blocks.json", {})
    (tmp_path / "reviews" / "site" / "blocks").mkdir(parents=True)

    codes = {issue.code for issue in validate(tmp_path)}
    assert "old-schema-version" in codes
    assert "old-artifact" in codes
    assert "old-html-structure" in codes


def test_comment_assets_and_accept_manifest(tmp_path: Path) -> None:
    make_output(tmp_path)
    fp_html = tmp_path / "reviews" / "site" / "feature-points" / "fp-main.html"
    fp_html.parent.mkdir(parents=True)
    fp_html.write_text("<!doctype html><html><head></head><body><main>详情</main></body></html>", encoding="utf-8")

    install_assets(tmp_path)
    text = fp_html.read_text(encoding="utf-8")
    assert "review-comments.js" in text
    assert 'data-feature-point-id="fp-main"' in text

    comments_file = tmp_path / "review-comments.json"
    write_json(
        comments_file,
        {
            "comments": [
                {
                    "feature_point_id": "fp-main",
                    "target_text": "详情",
                    "comment": "这里需要补失败分支",
                }
            ]
        },
    )
    accepted = accept_comments(tmp_path, comments_file)
    assert accepted.is_file()
    manifest = json.loads((tmp_path / "requested_change_manifest.json").read_text(encoding="utf-8"))
    assert manifest["affected_feature_point_ids"] == ["fp-main"]


def test_split_site_renders_index_and_feature_pages(tmp_path: Path) -> None:
    make_output(tmp_path)

    write_site(tmp_path)

    index_html = (tmp_path / "reviews" / "site" / "index.html").read_text(encoding="utf-8")
    feature_html = (tmp_path / "reviews" / "site" / "feature-points" / "fp-main.html").read_text(encoding="utf-8")
    assert "<aside>" in index_html
    assert "feature-points/fp-main.html" in index_html
    assert "实现关注点" in feature_html
    assert "界面对管理器数据的操作权限" in feature_html
    assert 'class="step-card"' in feature_html
    assert 'class="step-rail"' in feature_html
    assert 'data-feature-point-id="fp-main"' in feature_html


def test_split_site_rejects_missing_index_entries(tmp_path: Path) -> None:
    make_output(tmp_path)
    write_json(tmp_path / "feature_point_index.json", {"points": []})

    codes = {issue.code for issue in validate(tmp_path)}
    assert "empty-feature-point-index" in codes
    assert "missing-feature-points" in codes

    try:
        write_site(tmp_path)
    except ValueError as exc:
        assert "feature_point_index.json" in str(exc)
    else:
        raise AssertionError("split_site should reject empty feature_point_index.json")


def test_split_site_rejects_old_artifacts(tmp_path: Path) -> None:
    make_output(tmp_path)
    write_json(tmp_path / "feature_plan.meta.json", {"schema_version": "feature-plan.v2"})

    try:
        write_site(tmp_path)
    except ValueError as exc:
        assert "schema_version" in str(exc)
    else:
        raise AssertionError("split_site should reject old schema versions")


def test_planner_state_tracks_block_queue_and_results(tmp_path: Path) -> None:
    make_output(tmp_path)
    state = build_state(tmp_path, max_active_blocks=2)
    errors = validate_state_shape(state)
    assert errors == []
    write_planner_json(tmp_path / "planner_state.json", state)

    first = next_feature(tmp_path, "block-main")
    assert first["feature_point_id"] == "fp-main"

    result_path = tmp_path / "planner-result.json"
    write_json(
        result_path,
        {
            "feature_point_id": "fp-main",
            "status": "planned",
            "implementation_draft": {"implementation_steps": []},
            "project_evidence_summary": [],
            "pending_questions": [],
            "artifact_changes": [],
            "searched_keywords": [],
            "read_files_summary": [],
        },
    )
    accepted = accept_result(tmp_path, result_path)
    assert accepted["status"] == "planned"

    state = json.loads((tmp_path / "planner_state.json").read_text(encoding="utf-8"))
    block = state["blocks"][0]
    assert block["planned_feature_point_ids"] == ["fp-main"]
    assert next_feature(tmp_path, "block-main")["feature_point_id"] is None


def test_planner_state_can_initialize_before_index_is_generated(tmp_path: Path) -> None:
    make_output(tmp_path)
    (tmp_path / "feature_point_index.json").unlink()

    state = build_state(tmp_path, max_active_blocks=2)

    assert validate_state_shape(state) == []
    assert state["blocks"][0]["feature_point_ids"] == ["fp-main"]


def test_planner_result_shape_rejects_missing_contract() -> None:
    errors = validate_planner_result({"feature_point_id": "fp-main", "status": "planned"})
    assert any("missing fields" in item for item in errors)
    assert "planned result must include implementation_draft object" in errors


def test_extract_requirements_preserves_table_branches(tmp_path: Path) -> None:
    source = tmp_path / "sample.md"
    source.write_text(
        "\n".join(
            [
                "J-结婚",
                "5. 界面UI逻辑",
                "5.1 结婚前界面",
                "编号",
                "名称",
                "具体逻辑",
                "0",
                "基础规则",
                "页签显示：页签的显示与功能开启等级挂钩，角色到达功能开启等级后才显示该页签",
                "开启等级读取配置表FunctionOpen（功能开启）",
                "1",
                "操作按钮",
                "未结婚时",
                "按钮显示为“前往订婚”",
                "点击后会寻路到太阳城“民政官麦瑞”的位置，并发起对话",
            ]
        ),
        encoding="utf-8",
    )

    write_outputs(source, tmp_path)

    fragments = json.loads((tmp_path / "source_fragments.json").read_text(encoding="utf-8"))
    requirements = json.loads((tmp_path / "requirement_points.json").read_text(encoding="utf-8"))
    texts = [item["text"] for item in requirements["points"]]
    assert "页签的显示与功能开启等级挂钩，角色到达功能开启等级后才显示该页签" in texts
    assert "开启等级读取配置表FunctionOpen（功能开启）" in texts
    assert any(
        item["structure_type"] == "branch" and item["text"] == "未结婚时"
        for item in fragments["fragments"]
    )
    assert any(
        "未结婚时" in item["source_path"] and item["text"] == "点击后会寻路到太阳城“民政官麦瑞”的位置，并发起对话"
        for item in requirements["points"]
    )
