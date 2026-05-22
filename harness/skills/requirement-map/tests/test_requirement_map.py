from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
CLI = ROOT / "skills" / "requirement-map" / "src" / "requirement_map" / "cli.py"


def _write_agent_blocks(path: Path, refs: list[str] | None = None) -> Path:
    payload = {
        "schema_version": "requirement-map.agent-blocks.v1",
        "blocks": [
            {
                "block_id": "block-001",
                "title": "入口与状态展示",
                "category": "ui",
                "responsibility": "负责结婚入口、面板状态展示和红点反馈的粗粒度影响判断。",
                "source_refs": refs or ["P0001", "P0002"],
                "impact_files": {"likely": ["UI owner"], "possible": [], "unknown_roles": []},
                "risk_notes": ["状态来源需要详细分析确认"],
                "open_questions": [],
            }
        ],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def test_prepare_source_does_not_generate_blocks(tmp_path):
    raw = tmp_path / "requirement.md"
    raw.write_text(
        "# 入口界面\n玩家可以从社交入口进入结婚面板，显示状态和红点。\n"
        "# 婚宴流程\n玩家完成筹备后可以进入婚宴阶段，服务端同步状态。\n",
        encoding="utf-8",
    )
    out = tmp_path / "out"

    result = subprocess.run(
        [
            sys.executable,
            str(CLI),
            "prepare-source",
            "--objective",
            "结婚功能",
            "--raw-requirement-file",
            str(raw),
            "--output-dir",
            str(out),
        ],
        capture_output=True,
        check=True,
    )
    payload = json.loads(result.stdout.decode("utf-8"))
    assert payload["success"] is True
    assert (out / "source.index.json").exists()
    assert (out / "source.md").exists()
    assert not (out / "overview.json").exists()
    assert not (out / "blocks").exists()


def test_overview_requires_agent_blocks_json(tmp_path):
    raw = tmp_path / "requirement.md"
    raw.write_text("# 入口界面\n玩家可以从社交入口进入结婚面板。\n", encoding="utf-8")
    out = tmp_path / "out"

    result = subprocess.run(
        [
            sys.executable,
            str(CLI),
            "overview",
            "--objective",
            "结婚功能",
            "--raw-requirement-file",
            str(raw),
            "--output-dir",
            str(out),
        ],
        capture_output=True,
    )
    assert result.returncode != 0


def test_materialize_writes_agent_authored_blocks_with_source_excerpts(tmp_path):
    raw = tmp_path / "requirement.md"
    raw.write_text(
        "# 入口界面\n玩家可以从社交入口进入结婚面板，显示状态和红点。\n"
        "# 婚宴流程\n玩家完成筹备后可以进入婚宴阶段，服务端同步状态。\n",
        encoding="utf-8",
    )
    out = tmp_path / "out"

    subprocess.run(
        [
            sys.executable,
            str(CLI),
            "prepare-source",
            "--objective",
            "结婚功能",
            "--raw-requirement-file",
            str(raw),
            "--output-dir",
            str(out),
        ],
        capture_output=True,
        check=True,
    )
    blocks_json = _write_agent_blocks(tmp_path / "agent-blocks.json")
    result = subprocess.run(
        [
            sys.executable,
            str(CLI),
            "materialize",
            "--source-index",
            str(out / "source.index.json"),
            "--blocks-json",
            str(blocks_json),
            "--output-dir",
            str(out),
        ],
        capture_output=True,
        check=True,
    )
    payload = json.loads(result.stdout.decode("utf-8"))
    assert payload["success"] is True
    assert payload["analysis_mode"] == "agent-authored"
    assert (out / "overview.html").exists()

    overview = json.loads((out / "overview.json").read_text(encoding="utf-8"))
    assert overview["schema_version"] == "requirement-map.overview.v1"
    assert overview["analysis_mode"] == "agent-authored"
    assert overview["function_blocks"]

    block_path = out / "blocks" / f"{overview['function_blocks'][0]['block_id']}.json"
    block = json.loads(block_path.read_text(encoding="utf-8"))
    assert block["schema_version"] == "requirement-map.block.v1"
    assert block["source_excerpt"]["items"][0]["text"]
    detail_html = out / "details" / f"{block['block_id']}-detail.html"
    assert detail_html.exists()
    rendered = detail_html.read_text(encoding="utf-8")
    assert "当前为概要分析" in rendered
    assert "功能块-入口与状态展示" in rendered
    assert "内部编号：block-001" in rendered
    assert "Category" not in rendered
    assert "Risks" not in rendered
    assert "source-group" in rendered
    assert "<p>入口界面</p>" not in rendered


def test_detail_reads_single_block(tmp_path):
    raw = tmp_path / "requirement.md"
    raw.write_text("# 入口界面\n玩家可以从社交入口进入结婚面板。\n", encoding="utf-8")
    out = tmp_path / "out"
    subprocess.run(
        [
            sys.executable,
            str(CLI),
            "prepare-source",
            "--objective",
            "结婚功能",
            "--raw-requirement-file",
            str(raw),
            "--output-dir",
            str(out),
        ],
        capture_output=True,
        check=True,
    )
    blocks_json = _write_agent_blocks(tmp_path / "agent-blocks.json")
    subprocess.run(
        [
            sys.executable,
            str(CLI),
            "materialize",
            "--source-index",
            str(out / "source.index.json"),
            "--blocks-json",
            str(blocks_json),
            "--output-dir",
            str(out),
        ],
        capture_output=True,
        check=True,
    )
    overview = json.loads((out / "overview.json").read_text(encoding="utf-8"))
    block_file = out / "blocks" / f"{overview['function_blocks'][0]['block_id']}.json"
    detail = subprocess.run(
        [sys.executable, str(CLI), "detail", "--block-file", str(block_file), "--output-dir", str(out)],
        capture_output=True,
        check=True,
    )
    payload = json.loads(detail.stdout.decode("utf-8"))
    assert payload["success"] is True
    assert (out / "details" / f"{payload['block_id']}-detail.json").exists()
    detail_html = out / "details" / f"{payload['block_id']}-detail.html"
    assert detail_html.exists()
    rendered = detail_html.read_text(encoding="utf-8")
    assert "实施拆解" in rendered
    assert "功能块-入口与状态展示" in rendered


def test_integrate_detail_merges_derived_blocks_into_overview(tmp_path):
    raw = tmp_path / "requirement.md"
    raw.write_text("# Flow\nParent requirement text for derived block testing.\n", encoding="utf-8")
    out = tmp_path / "out"
    subprocess.run(
        [
            sys.executable,
            str(CLI),
            "prepare-source",
            "--objective",
            "Derived block test",
            "--raw-requirement-file",
            str(raw),
            "--output-dir",
            str(out),
        ],
        capture_output=True,
        check=True,
    )
    blocks_json = _write_agent_blocks(tmp_path / "agent-blocks.json")
    subprocess.run(
        [
            sys.executable,
            str(CLI),
            "materialize",
            "--source-index",
            str(out / "source.index.json"),
            "--blocks-json",
            str(blocks_json),
            "--output-dir",
            str(out),
        ],
        capture_output=True,
        check=True,
    )
    block_file = out / "blocks" / "block-001.json"
    subprocess.run(
        [sys.executable, str(CLI), "detail", "--block-file", str(block_file), "--output-dir", str(out)],
        capture_output=True,
        check=True,
    )
    detail_file = out / "details" / "block-001-detail.json"
    detail_payload = json.loads(detail_file.read_text(encoding="utf-8"))
    assert "task_manager_patch" not in detail_payload
    assert detail_payload["candidate_subtasks_advisory"] == []
    assert detail_payload["analysis_sections"][0]["source_refs"]
    detail_payload["derived_blocks"] = [
        {
            "block_id": "block-001-animation",
            "sort_id": "01.1",
            "display_order": 10.1,
            "title": "Derived animation flow",
            "category": "flow",
            "responsibility": "Split animation flow discovered during detail analysis.",
            "source_refs": ["P0001"],
            "impact_files": {"likely": ["Animation owner"], "possible": [], "unknown_roles": []},
        }
    ]
    detail_file.write_text(json.dumps(detail_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    result = subprocess.run(
        [
            sys.executable,
            str(CLI),
            "integrate-detail",
            "--output-dir",
            str(out),
            "--detail-file",
            str(detail_file),
        ],
        capture_output=True,
        check=True,
    )
    payload = json.loads(result.stdout.decode("utf-8"))
    assert payload["success"] is True
    assert "block-001-animation" in payload["integrated_blocks"]
    assert (out / "blocks" / "block-001-animation.json").exists()
    overview = json.loads((out / "overview.json").read_text(encoding="utf-8"))
    derived = [block for block in overview["function_blocks"] if block["block_id"] == "block-001-animation"][0]
    assert derived["sort_id"] == "01.1"
    assert derived["parent_block_id"] == "block-001"
    assert "Derived animation flow" in (out / "overview.html").read_text(encoding="utf-8")


def test_validate_detects_valid_output(tmp_path):
    raw = tmp_path / "requirement.md"
    raw.write_text("# 配置奖励\n完成后发放奖励道具。\n", encoding="utf-8")
    out = tmp_path / "out"
    subprocess.run(
        [
            sys.executable,
            str(CLI),
            "prepare-source",
            "--objective",
            "奖励功能",
            "--raw-requirement-file",
            str(raw),
            "--output-dir",
            str(out),
        ],
        capture_output=True,
        check=True,
    )
    blocks_json = _write_agent_blocks(tmp_path / "agent-blocks.json")
    subprocess.run(
        [
            sys.executable,
            str(CLI),
            "materialize",
            "--source-index",
            str(out / "source.index.json"),
            "--blocks-json",
            str(blocks_json),
            "--output-dir",
            str(out),
        ],
        capture_output=True,
        check=True,
    )
    validate = subprocess.run([sys.executable, str(CLI), "validate", str(out)], capture_output=True, check=True)
    assert json.loads(validate.stdout.decode("utf-8"))["success"] is True
