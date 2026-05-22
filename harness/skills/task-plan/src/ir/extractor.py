"""Requirement IR extraction."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

from ir.cloud_parser import infer_cloud_document_format
from plan_models import (
    AtomicRequirement,
    DocumentInfoItem,
    Entity,
    OutlineNode,
    RequirementIR,
    RequirementInput,
    StageConcept,
    VariableLifecycle,
)


class RequirementIRExtractor:
    """Normalize source documents into a stable requirement IR."""

    KEYWORD_TAGS = {
        "条件": "condition",
        "入口": "entry",
        "奖励": "reward",
        "结果": "result",
        "确认": "confirm",
        "配置": "config",
        "协议": "protocol",
        "界面": "ui",
        "按钮": "ui",
        "流程": "flow",
        "规则": "rule",
        "阶段": "stage",
        "红点": "redpoint",
    }

    INFO_LABELS = {
        "岗位",
        "名称",
        "完工日期",
        "撰写策划",
        "前端负责人",
        "后端负责人",
        "修改者",
        "修改日期",
        "修改内容",
        "备注",
        "文档作者",
        "作者",
    }

    NON_REQUIREMENT_TITLES = {
        "功能脑图",
        "修改记录",
        "修订记录",
        "文档信息",
    }

    GENERIC_SECTION_TITLES = {
        "设计目的",
        "设计目标",
        "功能简介",
        "功能概述",
        "功能逻辑",
        "界面UI逻辑",
        "关联影响",
        "核心需求",
        "核心功能",
        "测试",
        "验收",
    }

    SECTION_CATEGORY_HINTS = (
        ("design-goal", ("设计目的", "设计目标", "目标", "背景")),
        ("overview", ("功能简介", "功能概述", "核心需求", "核心功能")),
        ("impact", ("关联影响", "影响面", "影响范围", "联动影响")),
        ("ui", ("界面", "UI", "弹窗", "页签", "按钮", "展示")),
        ("flow", ("流程", "阶段", "状态", "巡游", "婚宴", "对话", "规则")),
        ("config", ("配置", "参数", "表格", "道具样式", "协议")),
        ("reward", ("奖励", "等级", "称号", "收益")),
        ("qa", ("测试", "验收")),
    )

    VARIABLE_HINTS = (
        "状态",
        "等级",
        "值",
        "次数",
        "时间",
        "日期",
        "配置",
        "入口",
        "红点",
        "按钮",
        "婚戒",
        "时装",
        "巡游",
        "婚宴",
        "家园",
        "称号",
        "情缘",
        "传送",
        "宾客",
        "伴郎",
        "伴娘",
        "冷却",
    )

    COMMON_VARIABLES = (
        "同心传送",
        "情缘值",
        "情缘等级",
        "结婚状态",
        "订婚状态",
        "婚礼日期",
        "婚戒",
        "婚服",
        "巡游方案",
        "宾客人数",
        "伴郎人数",
        "伴娘人数",
        "共同家园",
        "结婚等级",
        "称号等级",
        "红点状态",
    )

    VARIABLE_STOP_WORDS = {
        "可以",
        "通过",
        "点击",
        "显示",
        "提示",
        "查看",
        "进入",
        "退出",
        "进行",
        "完成",
        "如果",
        "是否",
        "需要",
        "当前",
        "对应",
        "玩家",
        "双方",
        "对方",
        "功能",
        "界面",
        "逻辑",
        "规则",
        "内容",
        "按钮",
    }

    STAGE_HINTS = (
        "未结婚",
        "未婚",
        "订婚",
        "筹备",
        "邀请",
        "待举办",
        "等待结婚",
        "巡游",
        "婚宴",
        "入场",
        "动画",
        "小游戏",
        "退场",
        "已结婚",
        "离婚",
    )

    INITIAL_KEYWORDS = ("默认", "初始", "进入", "打开", "读取", "记录", "生成", "创建", "开启")
    ACQUIRE_KEYWORDS = ("获得", "发放", "发起", "解锁", "预约", "邀请", "增加")
    UPDATE_KEYWORDS = ("更新", "提升", "修改", "切换", "同步", "完成", "选择", "提交", "扣除", "消耗")
    USE_KEYWORDS = ("判断", "校验", "使用", "点击", "触发", "申请", "前往", "检查")
    DISPLAY_KEYWORDS = ("显示", "查看", "弹出", "提示", "展示", "图标", "按钮", "界面")
    RESET_KEYWORDS = ("重置", "清零", "恢复", "取消", "结束", "离婚", "过期", "关闭")

    def extract(self, requirement: RequirementInput) -> RequirementIR:
        raw_text = requirement.raw_requirement or requirement.objective
        info_items = self._build_document_info(raw_text)
        outline_nodes = self._build_outline_nodes(requirement, raw_text)
        atomic_requirements = self._build_atomic_requirements(outline_nodes)
        sections = self._build_sections(outline_nodes, atomic_requirements)
        stage_concepts = self._build_stage_concepts(sections, outline_nodes, atomic_requirements)
        variable_lifecycles = self._build_variable_lifecycles(atomic_requirements)
        glossary = self._build_glossary(raw_text)
        entities = self._build_entities(glossary)
        return RequirementIR(
            metadata={
                "title": requirement.title or requirement.objective,
                "ticket": requirement.ticket,
                "source_type": requirement.source_type,
                "reference": requirement.reference,
                "document_format": self._document_format(requirement.reference),
            },
            raw_text=raw_text,
            outline_nodes=outline_nodes,
            atomic_requirements=atomic_requirements,
            sections=sections,
            info_items=info_items,
            stage_concepts=stage_concepts,
            variable_lifecycles=variable_lifecycles,
            entities=entities,
            glossary=glossary,
            open_questions=list(requirement.unknowns),
        )

    def _build_document_info(self, raw_text: str) -> list[DocumentInfoItem]:
        lines = [line.strip() for line in raw_text.splitlines()]
        items: list[DocumentInfoItem] = []
        before_heading = True
        pending_label = ""
        seen: set[tuple[str, str]] = set()
        for line in lines:
            normalized = self._normalize_line(line)
            if not normalized:
                continue
            if line.lstrip().startswith("#"):
                before_heading = False
                pending_label = ""
                continue
            if not before_heading:
                continue
            if normalized in self.INFO_LABELS:
                key = ("文档信息", normalized)
                if key not in seen:
                    items.append(DocumentInfoItem(label="文档信息", value=normalized))
                    seen.add(key)
                pending_label = normalized
                continue
            if self._looks_like_info_value(normalized):
                label = pending_label or "文档信息"
                key = (label, normalized)
                if key not in seen:
                    items.append(DocumentInfoItem(label=label, value=normalized))
                    seen.add(key)
                pending_label = ""
        return items[:12]

    def _build_outline_nodes(self, requirement: RequirementInput, raw_text: str) -> list[OutlineNode]:
        reference = requirement.reference
        if reference:
            path = Path(reference)
            if path.exists() and path.suffix.lower() == ".xmind":
                return self._read_xmind_nodes(path)
        return self._build_text_nodes(raw_text)

    def _build_text_nodes(self, raw_text: str) -> list[OutlineNode]:
        normalized_text = (
            raw_text.replace("\r\n", "\n")
            .replace("\n#", "\n#")
            .replace("## ", "\n## ")
            .replace("# ", "\n# ")
        )
        normalized_text = normalized_text.replace("\n- ", "\n- ").replace(" - ", "\n- ")
        lines = [line.rstrip() for line in normalized_text.splitlines() if line.strip()]
        nodes: list[OutlineNode] = []
        last_at_level: dict[int, str] = {}
        before_heading = True
        for line in lines:
            clean = self._normalize_line(line)
            if not clean or self._should_skip_line(clean):
                continue
            source_kind = self._infer_line_kind(line)
            if source_kind == "heading":
                before_heading = False
            if before_heading and source_kind != "heading" and self._looks_like_info_value(clean):
                continue
            level = self._infer_line_level(line)
            parent_id = ""
            for parent_level in range(level - 1, -1, -1):
                if parent_level in last_at_level:
                    parent_id = last_at_level[parent_level]
                    break
            node_id = f"n{len(nodes) + 1}"
            nodes.append(
                OutlineNode(
                    node_id=node_id,
                    parent_id=parent_id,
                    level=level,
                    text=clean,
                    source_kind=source_kind,
                )
            )
            last_at_level[level] = node_id
            for stale_level in [item for item in list(last_at_level) if item > level]:
                last_at_level.pop(stale_level, None)
        if not nodes:
            nodes.append(OutlineNode(node_id="n1", text=self._normalize_line(raw_text.strip()) or "未命名需求"))
        return nodes

    def _build_atomic_requirements(self, nodes: list[OutlineNode]) -> list[AtomicRequirement]:
        items: list[AtomicRequirement] = []
        seen: set[str] = set()
        for node in nodes:
            candidates = self._split_requirement_candidates(node.text)
            for text in candidates:
                if not text or text in seen or self._should_skip_line(text):
                    continue
                if node.source_kind in {"heading", "xmind-sheet"} and len(text) <= 24 and text in self.GENERIC_SECTION_TITLES:
                    continue
                seen.add(text)
                tags = [tag for keyword, tag in self.KEYWORD_TAGS.items() if keyword in text]
                items.append(
                    AtomicRequirement(
                        req_id=f"REQ-{len(items) + 1:03d}",
                        text=text,
                        source_node_ids=[node.node_id],
                        tags=tags,
                    )
                )
        return items

    def _build_sections(self, nodes: list[OutlineNode], atomic_requirements: list[AtomicRequirement]) -> list[dict[str, Any]]:
        req_by_node_id = {
            source_node_id: requirement.req_id
            for requirement in atomic_requirements
            for source_node_id in requirement.source_node_ids
        }
        sections: list[dict[str, Any]] = []
        current: dict[str, Any] | None = None
        for node in nodes:
            if self._is_section_heading(node):
                if current and current["requirement_refs"]:
                    sections.append(current)
                current = {
                    "title": node.text,
                    "level": node.level,
                    "node_ids": [node.node_id],
                    "requirement_refs": [],
                    "summary": "",
                    "category": self._classify_section(node.text),
                }
                continue
            if current is None:
                current = {
                    "title": "核心需求",
                    "level": 0,
                    "node_ids": [],
                    "requirement_refs": [],
                    "summary": "",
                    "category": "core",
                }
            current["node_ids"].append(node.node_id)
            requirement_ref = req_by_node_id.get(node.node_id)
            if requirement_ref and requirement_ref not in current["requirement_refs"]:
                current["requirement_refs"].append(requirement_ref)
            if not current["summary"] and len(node.text) >= 6:
                current["summary"] = node.text
        if current and current["requirement_refs"]:
            sections.append(current)
        return sections

    def _build_stage_concepts(
        self,
        sections: list[dict[str, Any]],
        nodes: list[OutlineNode],
        atomic_requirements: list[AtomicRequirement],
    ) -> list[StageConcept]:
        values: list[StageConcept] = []
        seen: set[str] = set()
        req_map = {item.req_id: item for item in atomic_requirements}

        for section in sections:
            title = (section.get("title") or "").strip()
            stage_name = self._raw_stage_name(title)
            if stage_name and stage_name not in seen:
                description = section.get("summary") or title
                values.append(
                    StageConcept(
                        name=stage_name,
                        stage_type="state",
                        description=description,
                        source_node_ids=list(section.get("node_ids", [])),
                    )
                )
                seen.add(stage_name)

        for requirement in atomic_requirements:
            stage_name = self._raw_stage_name(requirement.text)
            if stage_name and stage_name not in seen:
                values.append(
                    StageConcept(
                        name=stage_name,
                        stage_type="state",
                        description=requirement.text,
                        source_node_ids=requirement.source_node_ids,
                    )
                )
                seen.add(stage_name)

        return values[:16]

    def _build_variable_lifecycles(self, atomic_requirements: list[AtomicRequirement]) -> list[VariableLifecycle]:
        lifecycles: dict[str, VariableLifecycle] = {}
        for requirement in atomic_requirements:
            for name in self._extract_variable_names(requirement.text):
                lifecycle = lifecycles.setdefault(name, VariableLifecycle(name=name, source_node_ids=[]))
                for node_id in requirement.source_node_ids:
                    if node_id not in lifecycle.source_node_ids:
                        lifecycle.source_node_ids.append(node_id)
                self._append_lifecycle_context(lifecycle, requirement.text)
        values = [item for item in lifecycles.values() if self._is_meaningful_lifecycle(item)]
        return values[:32]

    def _build_glossary(self, raw_text: str) -> list[str]:
        values: list[str] = []
        for candidate in re.findall(r"[\u4e00-\u9fffA-Za-z0-9_]{2,16}", raw_text):
            if candidate in values:
                continue
            if candidate.isdigit() or self._should_skip_line(candidate) or candidate in self.NON_REQUIREMENT_TITLES:
                continue
            values.append(candidate)
            if len(values) >= 20:
                break
        return values

    def _build_entities(self, glossary: list[str]) -> list[Entity]:
        result: list[Entity] = []
        for value in glossary[:10]:
            entity_type = "concept"
            if any(keyword in value for keyword in ("界面", "按钮", "入口", "弹窗", "页签")):
                entity_type = "ui"
            elif any(keyword in value for keyword in ("配置", "表", "参数")):
                entity_type = "config"
            elif any(keyword in value for keyword in ("协议", "请求", "响应")):
                entity_type = "protocol"
            result.append(Entity(name=value, entity_type=entity_type))
        return result

    def _document_format(self, reference: str) -> str:
        if not reference:
            return "plain-text"
        cloud_format = infer_cloud_document_format(reference)
        if cloud_format:
            return cloud_format
        suffix = Path(reference).suffix.lower()
        if suffix == ".xmind":
            return "xmind-tree"
        if suffix == ".docx":
            return "docx-paragraphs"
        if suffix in {".md", ".markdown"}:
            return "markdown"
        return suffix.lstrip(".") or "plain-text"

    def _normalize_line(self, line: str) -> str:
        clean = line.strip()
        clean = clean.lstrip("#").strip()
        clean = re.sub(r"^\*+", "", clean)
        clean = re.sub(r"^[-*]\s*", "", clean)
        clean = re.sub(r"^\d+\.\s*", "", clean)
        clean = clean.replace("**", "").strip()
        clean = re.sub(r"\s+", " ", clean)
        return clean

    def _should_skip_line(self, line: str) -> bool:
        if not line:
            return True
        if line in self.INFO_LABELS or line in self.NON_REQUIREMENT_TITLES:
            return True
        if re.match(r"^https?://", line, re.IGNORECASE):
            return True
        if re.match(r"^\d+$", line):
            return True
        if line.startswith("mention-doc token="):
            return True
        return False

    def _infer_line_level(self, original_line: str) -> int:
        stripped = original_line.lstrip()
        if stripped.startswith("###"):
            return 2
        if stripped.startswith("##"):
            return 1
        if stripped.startswith("#"):
            return 0
        if stripped.startswith(("- ", "* ")):
            return 2
        if re.match(r"^\d+\.", stripped):
            return 1
        return 1

    def _infer_line_kind(self, original_line: str) -> str:
        stripped = original_line.lstrip()
        if stripped.startswith("#"):
            return "heading"
        if stripped.startswith(("- ", "* ")):
            return "bullet"
        if re.match(r"^\d+\.", stripped):
            return "numbered"
        return "text"

    def _is_section_heading(self, node: OutlineNode) -> bool:
        if self._should_skip_line(node.text):
            return False
        if node.source_kind == "heading":
            return node.level <= 2
        if node.source_kind in {"xmind", "xmind-sheet"}:
            return node.level <= 2 and len(node.text) <= 36
        return False

    def _classify_section(self, title: str) -> str:
        for category, keywords in self.SECTION_CATEGORY_HINTS:
            if any(keyword in title for keyword in keywords):
                return category
        return "core"

    def _looks_like_info_value(self, text: str) -> bool:
        if text in self.INFO_LABELS:
            return False
        if "/" in text:
            return True
        if re.search(r"\d{4}-\d{1,2}-\d{1,2}", text):
            return True
        if len(text) <= 24 and re.fullmatch(r"[\u4e00-\u9fffA-Za-z]{2,12}", text):
            return True
        return False

    def _raw_stage_name(self, text: str) -> str:
        value = text.strip()
        if not value or any(keyword in value for keyword in ("界面", "按钮", "弹窗", "规则", "逻辑", "信息")):
            return ""
        for hint in self.STAGE_HINTS:
            if hint in value:
                return value
        return ""

    def _extract_variable_names(self, text: str) -> list[str]:
        values: list[str] = []
        for candidate in self.COMMON_VARIABLES:
            if candidate in text and candidate not in values:
                values.append(candidate)
        for candidate in re.findall(r"[\u4e00-\u9fffA-Za-z0-9_]{2,20}", text):
            if candidate in values:
                continue
            if self._is_variable_candidate(candidate):
                values.append(candidate)
        return values[:8]

    def _is_variable_candidate(self, candidate: str) -> bool:
        if len(candidate) < 2 or len(candidate) > 20:
            return False
        if candidate.isdigit():
            return False
        if candidate in self.VARIABLE_STOP_WORDS:
            return False
        if any(stop in candidate for stop in self.VARIABLE_STOP_WORDS):
            return False
        return any(keyword in candidate for keyword in self.VARIABLE_HINTS)

    def _append_lifecycle_context(self, lifecycle: VariableLifecycle, text: str) -> None:
        if any(keyword in text for keyword in self.INITIAL_KEYWORDS):
            self._append_once(lifecycle.initial_sources, text)
        if any(keyword in text for keyword in self.ACQUIRE_KEYWORDS):
            self._append_once(lifecycle.acquisition_points, text)
        if any(keyword in text for keyword in self.UPDATE_KEYWORDS):
            self._append_once(lifecycle.update_points, text)
        if any(keyword in text for keyword in self.USE_KEYWORDS):
            self._append_once(lifecycle.use_points, text)
        if any(keyword in text for keyword in self.DISPLAY_KEYWORDS):
            self._append_once(lifecycle.display_points, text)
        if any(keyword in text for keyword in self.RESET_KEYWORDS):
            self._append_once(lifecycle.reset_points, text)
        if "风险" in text or "异常" in text:
            self._append_once(lifecycle.risks, text)

    def _is_meaningful_lifecycle(self, lifecycle: VariableLifecycle) -> bool:
        return bool(
            lifecycle.initial_sources
            or lifecycle.acquisition_points
            or lifecycle.update_points
            or lifecycle.use_points
            or lifecycle.display_points
            or lifecycle.reset_points
        )

    def _append_once(self, values: list[str], candidate: str) -> None:
        candidate = candidate.strip()
        if candidate and candidate not in values:
            values.append(candidate)

    def _split_requirement_candidates(self, text: str) -> list[str]:
        source = text.strip()
        if not source:
            return []
        pieces = re.split(r"[。；]\s*", source)
        values = [piece.strip(" -") for piece in pieces if piece.strip(" -")]
        return values or [source]

    def _read_xmind_nodes(self, path: Path) -> list[OutlineNode]:
        with zipfile.ZipFile(path) as archive:
            content_json = archive.read("content.json").decode("utf-8")
        import json

        sheets = json.loads(content_json)
        nodes: list[OutlineNode] = []
        for sheet in sheets:
            title = sheet.get("title") or "sheet"
            sheet_id = f"n{len(nodes) + 1}"
            nodes.append(OutlineNode(node_id=sheet_id, text=title, source_kind="xmind-sheet", level=0))
            root_topic = sheet.get("rootTopic") or {}
            self._append_xmind_topic(nodes, root_topic, parent_id=sheet_id, level=1)
        return nodes

    def _append_xmind_topic(self, nodes: list[OutlineNode], topic: dict[str, Any], parent_id: str, level: int) -> None:
        title = self._normalize_line(str(topic.get("title") or ""))
        if title:
            node_id = f"n{len(nodes) + 1}"
            nodes.append(OutlineNode(node_id=node_id, parent_id=parent_id, level=level, text=title, source_kind="xmind"))
            parent_id = node_id
        children = topic.get("children") or {}
        for child in children.get("attached", []):
            self._append_xmind_topic(nodes, child, parent_id=parent_id, level=level + 1)
