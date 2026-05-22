from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any


CORE_FILES = [
    "feature_plan.meta.json",
    "source_fragments.json",
    "requirement_points.json",
    "artifact_registry.json",
    "feature_point_index.json",
    "feature_dependencies.json",
    "change_manifest.json",
    "feature_blocks.json",
]

FINAL_STATUSES = {"review-ready", "review-passed"}

GENERIC_DEPENDENCY_REASONS = {
    "需要先完成",
    "依赖前置功能",
    "依赖该功能点",
    "必须先完成",
    "需要先实现",
}

TEMPLATE_STEP_PATTERNS = [
    re.compile(r"打开文件确认职责"),
    re.compile(r"接入该需求"),
    re.compile(r"读取服务器状态.*刷新 UI.*失败提示"),
    re.compile(r"复用现有缓存、配置或等待协议字段确认"),
    re.compile(r"界面按钮、NPC 对话、服务端回包或状态推送"),
    re.compile(r"失败时提示并保持状态"),
]

OLD_ARTIFACTS = [
    "derived_blocks.json",
    "dependency_graph.json",
    "implementation_units.json",
    "implementation_flow.json",
]

ALLOWED_FEATURE_KINDS = {
    "ui",
    "data",
    "protocol",
    "config",
    "state_machine",
    "mixed",
    "unknown",
}

ALLOWED_DISPLAY_ASPECTS = {
    "manager_data_permission",
    "refresh_timing",
    "ui_region_rendering",
    "player_interaction",
    "request_response_sync",
    "data_structure",
    "data_update_mode",
    "state_flow",
    "dependency_contract",
    "failure_handling",
}

UI_REQUIRED_ASPECTS = {"manager_data_permission", "refresh_timing"}
NON_UI_DATA_ASPECTS = {"data_structure", "data_update_mode"}


@dataclass
class ValidationIssue:
    code: str
    message: str
    path: str | None = None

    def as_dict(self) -> dict[str, str]:
        data = {"code": self.code, "message": self.message}
        if self.path:
            data["path"] = self.path
        return data


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def feature_point_files(root: Path) -> list[Path]:
    index_path = root / "feature_point_index.json"
    if not index_path.is_file():
        return []
    index = load_json(index_path)
    files: list[Path] = []
    for item in index.get("points") or []:
        rel = item.get("file")
        if rel:
            files.append(root / rel)
    return files


def validate_required_files(root: Path) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    for rel in CORE_FILES:
        if not (root / rel).is_file():
            issues.append(ValidationIssue("missing-core-file", f"缺少核心产物 {rel}", rel))
    index_path = root / "feature_point_index.json"
    indexed_files = feature_point_files(root)
    if index_path.is_file():
        index = load_json(index_path)
        if not isinstance(index.get("points"), list) or not index.get("points"):
            issues.append(ValidationIssue("empty-feature-point-index", "feature_point_index.json 必须包含非空 points 列表", "feature_point_index.json"))
        for path in indexed_files:
            if not path.is_file():
                issues.append(ValidationIssue("missing-indexed-feature-point", f"功能点索引引用的文件不存在：{path.relative_to(root)}", "feature_point_index.json"))
    if not indexed_files:
        issues.append(ValidationIssue("missing-feature-points", "缺少 feature_points/*.json", "feature_points"))
    if not (root / "reviews" / "site" / "index.html").is_file():
        issues.append(ValidationIssue("missing-html-index", "缺少 reviews/site/index.html", "reviews/site/index.html"))
    return issues


def validate_current_contract(root: Path) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    meta_path = root / "feature_plan.meta.json"
    if meta_path.is_file():
        schema_version = str(load_json(meta_path).get("schema_version") or "")
        if schema_version and schema_version != "feature-plan.v3":
            issues.append(
                ValidationIssue(
                    "old-schema-version",
                    f"发现旧版或未知 schema_version：{schema_version}",
                    "feature_plan.meta.json",
                )
            )
    for rel in OLD_ARTIFACTS:
        if (root / rel).exists():
            issues.append(
                ValidationIssue(
                    "old-artifact",
                    f"发现旧版产物 {rel}，请删除后按当前数据契约重新生成",
                    rel,
                )
            )
    if (root / "reviews" / "site" / "blocks").exists():
        issues.append(
            ValidationIssue(
                "old-html-structure",
                "发现旧版 reviews/site/blocks 页面目录，请删除后按当前拆页结构重新生成",
                "reviews/site/blocks",
            )
        )
    return issues


def validate_review_gate(root: Path) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    meta_path = root / "feature_plan.meta.json"
    if not meta_path.is_file():
        return issues
    meta = load_json(meta_path)
    status = str(meta.get("status") or "")
    if status not in FINAL_STATUSES:
        return issues
    rounds = meta.get("review_rounds")
    if not isinstance(rounds, int) or rounds < 1:
        issues.append(
            ValidationIssue(
                "missing-subagent-review",
                f"{status} 状态必须记录至少 1 轮 sub-agent 审查",
                "feature_plan.meta.json",
            )
        )
    review_notes = root / "reviews" / "review-notes.md"
    if not review_notes.is_file():
        issues.append(
            ValidationIssue(
                "missing-review-notes",
                f"{status} 状态必须包含 reviews/review-notes.md",
                "reviews/review-notes.md",
            )
        )
    else:
        text = review_notes.read_text(encoding="utf-8")
        if "未启动 sub-agent" in text or "未启动sub-agent" in text:
            issues.append(
                ValidationIssue(
                    "subagent-review-not-run",
                    "review-notes.md 记录了未启动 sub-agent，不能作为最终可交付状态",
                    "reviews/review-notes.md",
                )
            )
    return issues


def artifact_owner_map(root: Path) -> dict[str, str]:
    registry_path = root / "artifact_registry.json"
    if not registry_path.is_file():
        return {}
    registry = load_json(registry_path)
    owners: dict[str, str] = {}
    for entry in registry.get("entries", []):
        artifact_id = entry.get("artifact_id")
        owner = entry.get("owner_feature_point_id")
        if artifact_id and owner:
            owners[artifact_id] = owner
    return owners


def dependency_artifacts(root: Path) -> set[str]:
    dep_path = root / "feature_dependencies.json"
    if not dep_path.is_file():
        return set()
    deps = load_json(dep_path)
    ids = {item.get("artifact_id") for item in deps.get("artifacts", []) if item.get("artifact_id")}
    for dep in deps.get("dependencies", []):
        ids.update(dep.get("depends_on_artifact_ids") or [])
    return ids


def validate_artifact_dependencies(root: Path, feature_points: list[dict[str, Any]]) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    owners = artifact_owner_map(root)
    dep_artifacts = dependency_artifacts(root)

    for fp in feature_points:
        fp_id = fp.get("id")
        fp_file = f"feature_points/{fp_id}.json"
        draft = fp.get("implementation_draft") or {}
        own_created = {
            item.get("artifact_id")
            for item in draft.get("created_artifacts", [])
            if item.get("artifact_id")
        }

        referenced: list[str] = []
        referenced.extend((draft.get("depends_on") or {}).get("artifact_ids") or [])
        for change in draft.get("file_changes", []):
            referenced.extend(change.get("depends_on_artifacts") or [])

        for artifact_id in referenced:
            if artifact_id in own_created:
                issues.append(
                    ValidationIssue(
                        "self-artifact-dependency",
                        f"{fp_id} 引用了自己创建的 artifact {artifact_id} 作为前置依赖",
                        fp_file,
                    )
                )
            if artifact_id not in owners:
                issues.append(
                    ValidationIssue(
                        "unknown-artifact-dependency",
                        f"{fp_id} 引用了未注册的 artifact {artifact_id}",
                        fp_file,
                    )
                )
            if artifact_id not in dep_artifacts:
                issues.append(
                    ValidationIssue(
                        "artifact-missing-from-dependency-graph",
                        f"{artifact_id} 没有出现在 feature_dependencies.json 的 artifacts 或依赖项中",
                        fp_file,
                    )
                )

    return issues


def validate_dependency_reasons(feature_points: list[dict[str, Any]]) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    for fp in feature_points:
        fp_id = fp.get("id")
        depends_on = (fp.get("implementation_draft") or {}).get("depends_on") or {}
        has_dependency = bool(depends_on.get("feature_point_ids") or depends_on.get("artifact_ids"))
        reason = str(depends_on.get("reason") or "").strip()
        if not has_dependency:
            continue
        if len(reason) < 18 or reason in GENERIC_DEPENDENCY_REASONS:
            issues.append(
                ValidationIssue(
                    "weak-dependency-reason",
                    f"{fp_id} 的依赖原因过短或过泛，需要写清依赖的字段、状态、ID、配置或产物",
                    f"feature_points/{fp_id}.json",
                )
            )
    return issues


def validate_requirement_sources(root: Path) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    fragments_path = root / "source_fragments.json"
    requirements_path = root / "requirement_points.json"
    if not fragments_path.is_file() or not requirements_path.is_file():
        return issues
    fragments = load_json(fragments_path)
    requirements = load_json(requirements_path)
    fragment_ids = {
        item.get("id")
        for item in fragments.get("fragments", [])
        if item.get("id")
    }
    ignored_ids = {
        item.get("source_fragment_id")
        for item in requirements.get("ignored_fragments", [])
        if item.get("source_fragment_id")
    }
    referenced_ids: set[str] = set()
    for point in requirements.get("points", []):
        rp_id = point.get("id", "<missing-requirement-id>")
        source_ids = point.get("source_fragment_ids")
        if not isinstance(source_ids, list) or not source_ids:
            issues.append(
                ValidationIssue(
                    "missing-source-fragment-reference",
                    f"{rp_id} 缺少 source_fragment_ids，无法追溯到脚本抽取片段",
                    "requirement_points.json",
                )
            )
            continue
        for source_id in source_ids:
            referenced_ids.add(source_id)
            if source_id not in fragment_ids:
                issues.append(
                    ValidationIssue(
                        "unknown-source-fragment-reference",
                        f"{rp_id} 引用了不存在的 source_fragment_id：{source_id}",
                        "requirement_points.json",
                    )
                )
            if source_id in ignored_ids:
                issues.append(
                    ValidationIssue(
                        "ignored-fragment-used",
                        f"{rp_id} 引用了已标记忽略的片段：{source_id}",
                        "requirement_points.json",
                    )
                )
    unresolved = fragment_ids - referenced_ids - ignored_ids
    if unresolved:
        sample = "、".join(sorted(unresolved)[:8])
        issues.append(
            ValidationIssue(
                "unresolved-source-fragments",
                f"存在未转成需求点且未说明忽略原因的源片段：{sample}",
                "requirement_points.json",
            )
        )
    return issues


def validate_step_detail(feature_points: list[dict[str, Any]]) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    fields = ["implementation_logic", "data_contract", "callers", "callees", "failure_handling"]
    for fp in feature_points:
        fp_id = fp.get("id")
        steps = ((fp.get("implementation_draft") or {}).get("implementation_steps") or [])
        for step in steps:
            step_id = step.get("step_id", "<missing-step-id>")
            if step.get("detail_source") != "agent":
                issues.append(
                    ValidationIssue(
                        "non-agent-step-detail",
                        f"{fp_id}/{step_id} 的 detail_source 不是 agent",
                        f"feature_points/{fp_id}.json",
                    )
                )
            for field in fields:
                value = str(step.get(field) or "").strip()
                if len(value) < 18:
                    issues.append(
                        ValidationIssue(
                            "thin-step-detail",
                            f"{fp_id}/{step_id}.{field} 内容过少，无法重建",
                            f"feature_points/{fp_id}.json",
                        )
                    )
                if any(pattern.search(value) for pattern in TEMPLATE_STEP_PATTERNS):
                    issues.append(
                        ValidationIssue(
                            "template-step-detail",
                            f"{fp_id}/{step_id}.{field} 疑似模板话术",
                            f"feature_points/{fp_id}.json",
                        )
                    )
            if (step.get("path") == "pending" or step.get("target_symbol") == "pending") and not step.get("pending_resolution"):
                issues.append(
                    ValidationIssue(
                        "missing-pending-resolution",
                        f"{fp_id}/{step_id} 是待定位步骤，但缺少 pending_resolution",
                        f"feature_points/{fp_id}.json",
                    )
                )
    return issues


def validate_dynamic_display_sections(feature_points: list[dict[str, Any]]) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    for fp in feature_points:
        fp_id = fp.get("id")
        fp_file = f"feature_points/{fp_id}.json"
        draft = fp.get("implementation_draft") or {}
        feature_kind = str(draft.get("feature_kind") or "").strip()
        selected = draft.get("selected_display_aspects")
        sections = draft.get("implementation_sections")

        if not feature_kind:
            issues.append(ValidationIssue("missing-feature-kind", f"{fp_id} 缺少 implementation_draft.feature_kind", fp_file))
            continue
        if feature_kind not in ALLOWED_FEATURE_KINDS:
            issues.append(ValidationIssue("unknown-feature-kind", f"{fp_id} 的 feature_kind 不在允许范围：{feature_kind}", fp_file))

        if not isinstance(selected, list) or len(selected) < 2:
            issues.append(ValidationIssue("insufficient-display-aspects", f"{fp_id} 至少需要选择 2 个实现展示方向", fp_file))
            selected_set: set[str] = set()
        else:
            selected_set = {str(item) for item in selected}
            unknown = sorted(selected_set - ALLOWED_DISPLAY_ASPECTS)
            if unknown:
                issues.append(ValidationIssue("unknown-display-aspect", f"{fp_id} 包含未知展示方向：{', '.join(unknown)}", fp_file))

        if not isinstance(sections, list) or not sections:
            issues.append(ValidationIssue("missing-implementation-sections", f"{fp_id} 缺少 implementation_draft.implementation_sections", fp_file))
            continue

        section_aspects: set[str] = set()
        for section in sections:
            aspect = str(section.get("aspect") or "")
            section_aspects.add(aspect)
            if aspect not in selected_set:
                issues.append(ValidationIssue("unselected-implementation-section", f"{fp_id} 的 implementation_sections 包含未选择方向：{aspect}", fp_file))
            if section.get("detail_source") != "agent":
                issues.append(ValidationIssue("non-agent-implementation-section", f"{fp_id}/{aspect} 的 detail_source 不是 agent", fp_file))
            title = str(section.get("title") or "").strip()
            if not title:
                issues.append(ValidationIssue("thin-implementation-section", f"{fp_id}/{aspect}.title 内容过少", fp_file))
            for field in ("reason", "content", "done_when"):
                value = str(section.get(field) or "").strip()
                if len(value) < 10:
                    issues.append(ValidationIssue("thin-implementation-section", f"{fp_id}/{aspect}.{field} 内容过少", fp_file))

        missing_sections = sorted(selected_set - section_aspects)
        if missing_sections:
            issues.append(ValidationIssue("missing-selected-aspect-section", f"{fp_id} 已选择但未展开展示方向：{', '.join(missing_sections)}", fp_file))

        if feature_kind == "ui" and not UI_REQUIRED_ASPECTS.issubset(selected_set):
            issues.append(ValidationIssue("missing-ui-required-aspects", f"{fp_id} 是界面功能，必须展示管理器数据权限和刷新时机", fp_file))
        if feature_kind in {"data", "protocol", "config", "state_machine"} and not (selected_set & NON_UI_DATA_ASPECTS):
            issues.append(ValidationIssue("missing-data-required-aspect", f"{fp_id} 是非界面功能，必须展示数据结构或数据更新方式", fp_file))

    return issues


def validate_public_html(root: Path) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    forbidden = ["内部流程", "第一轮审查", "第二轮审查", "不再发起第三轮", "修正生成器"]
    html_files = sorted((root / "reviews" / "site").glob("**/*.html"))
    for html_file in html_files:
        text = html_file.read_text(encoding="utf-8")
        if "\ufffd" in text:
            issues.append(ValidationIssue("html-replacement-character", "HTML 存在替换字符，疑似编码错误", str(html_file.relative_to(root))))
        for word in forbidden:
            if word in text:
                issues.append(ValidationIssue("html-internal-process-leak", f"公开 HTML 包含内部过程字样：{word}", str(html_file.relative_to(root))))
    return issues


def validate(root: Path) -> list[ValidationIssue]:
    issues = validate_required_files(root)
    issues.extend(validate_current_contract(root))
    issues.extend(validate_review_gate(root))
    issues.extend(validate_requirement_sources(root))
    fps = [load_json(path) for path in feature_point_files(root) if path.is_file()]
    issues.extend(validate_artifact_dependencies(root, fps))
    issues.extend(validate_dependency_reasons(fps))
    issues.extend(validate_dynamic_display_sections(fps))
    issues.extend(validate_step_detail(fps))
    issues.extend(validate_public_html(root))
    return issues


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate feature-plan output.")
    parser.add_argument("output_dir", type=Path)
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON.")
    args = parser.parse_args(argv)

    issues = validate(args.output_dir)
    if args.json:
        print(json.dumps({"pass": not issues, "issues": [item.as_dict() for item in issues]}, ensure_ascii=False, indent=2))
    else:
        if not issues:
            print("feature-plan validation passed")
        for issue in issues:
            location = f" [{issue.path}]" if issue.path else ""
            print(f"{issue.code}{location}: {issue.message}")
    return 1 if issues else 0


if __name__ == "__main__":
    raise SystemExit(main())
